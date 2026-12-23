"""Răspunsurile în lucru.

Fiecare răspuns se scrie într-un fir al serverului, independent de pagina din browser. Pagina doar îl urmărește: dacă se
închide sau pică rețeaua, răspunsul merge mai departe, se salvează în conversație și poate fi urmărit din nou din orice
punct. Se oprește doar la cerere, la ștergerea conversației sau a contului și la limitele de mai jos.
"""
import asyncio
import json
import threading
import time

from . import chats, ollama

MAX_PER_USER = 5
MAX_SECONDS = 3600
KEEP = 300                # cât rămâne în memorie un răspuns terminat, pentru paginile care tocmai se reconectează
PING = 15                 # semn de viață când modelul tace; pagina își dă seama astfel că legătura a căzut

_jobs: dict = {}
_lock = threading.Lock()


class Busy(ValueError):
    pass


def _line(obj) -> str:
    return json.dumps(obj, ensure_ascii=False) + "\n"


class Job:
    def __init__(self, user: str, cid: str):
        self.user, self.cid = user, cid
        self.lines: list[str] = []
        self.done = self.gone = False
        self.watchers = 0
        self.t0, self.ended = time.time(), 0.0
        self.link = ollama.Link()
        self.answer: dict = {"role": "assistant", "content": "", "thinking": ""}
        self.note, self.unread = "", False
        self._mutex = threading.Lock()

    # ------------------------------------------------ scrierea
    def run(self, gen, model: str):
        self.answer["model"] = model
        threading.Thread(target=self._work, args=(gen,), daemon=True, name=f"raspuns-{self.cid}").start()

    def _work(self, gen):
        error = ""
        try:
            for raw in gen:
                if self.done:
                    break
                ev = json.loads(raw)
                self._collect(ev)
                self.lines.append(raw)
                if time.time() - self.t0 > MAX_SECONDS:
                    error = "Răspunsul a fost oprit: a durat peste o oră."
                elif len(self.answer["content"]) + len(self.answer["thinking"]) > chats.MAX_CONTENT:
                    error = "Răspunsul a fost oprit: a devenit prea lung."
                if error:
                    break
        except Exception as e:  # noqa: BLE001 — răspunsul trebuie încheiat și salvat orice s-ar întâmpla
            import traceback
            traceback.print_exc()
            error = f"Răspunsul s-a oprit: {str(e)[:200]}"
        finally:
            self.link.close()
            gen.close()
            self.finish(error)

    def _collect(self, ev: dict):
        a, t = self.answer, ev.get("type")
        if t == "delta":
            a["content"] += ev["content"]
        elif t == "thinking":
            a["thinking"] += ev["content"]
        elif t == "error":
            a["error"] = ev["message"]
        elif t == "meta":
            if ev.get("sources"):
                a["sources"] = ev["sources"]
            n = ev.get("trimmed")
            self.note = " · ".join(x for x in (ev.get("note"), f"{n} mesaje vechi nu au mai încăput în memoria modelului" if n else "") if x)
        elif t == "done":
            a["stats"] = " · ".join(x for x in (f"{ev['tokens']} tokeni în {ev['seconds']} s" if ev.get("seconds") else "",
                                                "răspuns tăiat (limita de lungime)" if ev.get("reason") == "length" else "") if x)

    def finish(self, error: str = ""):
        """Salvează răspunsul și îl încheie; al doilea apel (oprire urmată de sfârșitul firului) nu mai face nimic."""
        with self._mutex:
            if self.done:
                return
            a = self.answer
            if error:
                a["error"] = error
            elif not a["content"].strip() and not a.get("error"):
                a["error"] = "Modelul nu a trimis niciun răspuns."
            a["stats"] = " · ".join(x for x in (a.get("stats"), self.note) if x)
            if self.cid and not self.gone:
                try:
                    self.unread = not self.watchers
                    chats.add_answer(self.user, self.cid, dict(a), self.unread)
                except Exception as e:  # noqa: BLE001
                    a["error"] = f"Răspunsul nu a putut fi salvat: {str(e)[:200]}"
            if self.cid:
                self.lines.append(_line({"type": "end", "stats": a["stats"], "error": a.get("error", "")}))
            self.ended = time.time()
            self.done = True

    def stop(self, gone: bool = False):
        self.gone = self.gone or gone
        self.finish("Oprit.")
        self.link.close()                  # Ollama încetează să mai calculeze când se închide legătura

    # ------------------------------------------------ urmărirea
    async def follow(self, start: int = 0, only: bool = False):
        """Liniile de la „start” încolo, apoi cele noi. only=True: răspunsul fără conversație moare odată cu pagina."""
        i, last = max(0, start), time.time()
        self.watchers += 1
        try:
            while True:
                done, n = self.done, len(self.lines)
                if i < n:
                    yield "".join(self.lines[i:n])
                    i, last = n, time.time()
                elif done:
                    if self.unread:                    # terminat fără martori, dar pagina s-a întors și l-a primit
                        self.unread = False
                        chats.seen(self.user, self.cid)
                    return
                elif time.time() - last > PING:
                    yield _line({"type": "ping"})
                    last = time.time()
                else:
                    await asyncio.sleep(0.04)
        finally:
            self.watchers -= 1
            if only and not self.done:
                threading.Thread(target=self.stop, daemon=True).start()


def reserve(user: str, cid: str) -> Job:
    """Locul pentru un răspuns nou; o conversație are cel mult unul în lucru."""
    now = time.time()
    with _lock:
        for k in [k for k, j in _jobs.items() if j.done and now - j.ended > KEEP]:
            del _jobs[k]
        old = _jobs.get((user, cid))
        if old and not old.done:
            raise Busy("În conversație se scrie deja un răspuns. Așteaptă-l sau oprește-l.")
        if sum(1 for (u, _), j in _jobs.items() if u == user and not j.done) >= MAX_PER_USER:
            raise Busy(f"Ai deja {MAX_PER_USER} răspunsuri în lucru. Așteaptă să se termine unul.")
        j = _jobs[(user, cid)] = Job(user, cid)
        return j


def release(j: Job):
    """Cererea nu a mai pornit (mesaj invalid, fișier lipsă)."""
    with _lock:
        if _jobs.get((j.user, j.cid)) is j:
            del _jobs[(j.user, j.cid)]


def get(user: str, cid: str) -> Job | None:
    with _lock:
        return _jobs.get((user, cid))


def live(user: str) -> set:
    with _lock:
        return {c for (u, c), j in _jobs.items() if u == user and not j.done}


def drop(user: str, cid: str = ""):
    """La ștergerea conversației sau a contului: oprește fără să mai salveze."""
    with _lock:
        mine = [(k, j) for k, j in _jobs.items() if k[0] == user and (not cid or k[1] == cid)]
        for k, _ in mine:
            del _jobs[k]
    for _, j in mine:
        j.stop(gone=True)


def drop_all():
    """Înainte de restaurarea unei copii: conversațiile de acum sunt înlocuite, deci răspunsurile nu mai au unde fi salvate."""
    for u in {k[0] for k in list(_jobs)}:
        drop(u)
