"""Ce folosesc toate rutele: citirea corpului, erorile afișabile și rândul la citirea fișierelor."""
import asyncio
import json
from contextlib import asynccontextmanager
from urllib.parse import unquote

from fastapi import HTTPException, Request
from starlette.requests import ClientDisconnect

from .config import CONFIG

_MB = 1024 * 1024
BODY_LIMIT = 16 * _MB
LOGIN_LIMIT = 64 * 1024                     # singura rută cu corp care răspunde fără autentificare


def _err(e: Exception, status: int = 400):
    raise HTTPException(status_code=status, detail=str(e))


async def read_body(request: Request, limit: int = BODY_LIMIT) -> bytes:
    """Corpul cererii, numărat pe măsură ce sosește."""
    out = bytearray()
    try:
        async for part in request.stream():
            if len(out) + len(part) > limit:
                _err(ValueError("Cererea e prea mare."), 413)
            out += part
    except ClientDisconnect:
        _err(ValueError("Cererea a fost întreruptă."))
    return bytes(out)


async def _body(request: Request, limit: int = BODY_LIMIT) -> dict:
    raw = await read_body(request, limit)
    try:
        d = json.loads(raw)
    except (ValueError, RecursionError):
        _err(ValueError("Date invalide (se aștepta JSON)."))
    if not isinstance(d, dict):
        _err(ValueError("Date invalide (se aștepta un obiect JSON)."))
    return d


def sent_name(request: Request, query: str, header: str = "x-fisier") -> str:
    """Numele fișierului vine în antet, nu în adresă, unde ar ajunge în istorice și jurnale; adresa rămâne pentru paginile deschise dinainte."""
    return unquote(request.headers.get(header) or "") or query


class Line:
    """Rândul la o treabă grea: `key` din config.json spune câte merg deodată; restul așteaptă, în ordinea sosirii."""
    MINE = 6                                # câte poate avea un om, cu tot cu cele care așteaptă (de ex. mai multe file deschise)

    def __init__(self, key: str):
        self.key, self.queue = key, []

    @asynccontextmanager
    async def turn(self, user: str):
        if sum(u == user for u, _ in self.queue) >= self.MINE:
            _err(ValueError("Se citesc deja mai multe fișiere pentru contul tău. Așteaptă să se termine și încearcă din nou."), 429)
        me = (user, object())
        self.queue.append(me)
        try:
            while me not in self.queue[:max(1, int(CONFIG.get(self.key) or 1))]:
                await asyncio.sleep(0.1)
            yield
        finally:
            self.queue.remove(me)


READ, SCAN = Line("read_parallel"), Line("scan_parallel")
