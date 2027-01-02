"""Pagina „Actualizare” într-un browser adevărat, cu serverul simulat și răspunsuri întârziate. Toate datele sunt inventate."""
import json
import os
from pathlib import Path
from urllib.parse import urlparse

import pytest

from app import acte, buletin

STATIC = Path(__file__).parent.parent / "static"
try:
    from playwright.sync_api import Error, sync_playwright
except ImportError:
    if os.environ.get("CI"):
        raise
    pytest.skip("playwright nu e instalat", allow_module_level=True)


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as pw:
        try:
            b = pw.chromium.launch(channel="chrome", args=["--no-sandbox"])
        except Error:
            if os.environ.get("CI"):
                raise
            pytest.skip("Chrome nu e instalat")
        yield b
        b.close()


def person(fam="", pre="", **k):
    return {**dict.fromkeys((*buletin.FIELDS, "tel", "email"), ""), "familie": fam, "prenume": pre, "nume": f"{fam} {pre}".strip().upper(), "fizica": True, "sursa": "extras", **k}


def card(fam, pre, **k):
    return {"tip": "ci", "nume": f"CI {fam} {pre}.pdf", "persoana": f"{fam} {pre}", "stare": "citit", **dict.fromkeys(buletin.FIELDS, ""), "semne": [], "familie": fam, "prenume": pre, **k}


def proposal(people, rows=""):
    sq = [{"n": str(i + 1), "x": x, "y": y} for i, (x, y) in enumerate(((0, 0), (0, 9), (9, 9), (9, 0)))]
    return {"fisiere": {}, "contururi": [{"strat": "Imobil", "eticheta": "", "puncte": sq, "mp": 81, "rol": "teren"}], "constructii": [], "vechi": [], "vecini": {"N": "", "E": "", "S": "", "V": ""}, "persoane": people, "gen_cp": True, "gen_dxf": True,
            "acte": rows, "op": [], "decl": [], "ie": "100001", "adresa": "Loc. Test"}


class Site:
    """Serverul simulat: fiecare rută răspunde imediat sau rămâne în așteptare până la `release`."""
    def __init__(self, page):
        self.page, self.held, self.hold, self.proposals, self.sent, self.silent = page, [], set(), [], [], set()
        self.cut, self.fail = set(), {}                            # pagini citite pe jumătate; pagina → codul erorii
        page.route("**/*", self.handle)
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.errors = []
        page.goto("http://hub.test/")
        page.evaluate("showView('calc')")
        page.click("#cadBtn")
        page.click("[data-tool=act]")

    def answer(self, path, body):
        if path.endswith("/persoane"):
            return buletin.fill(body["persoane"], body["buletine"])
        if path.endswith("/acte"):
            return {"randuri": acte.fill(body["randuri"], body["acte"], body.get("unif") is True), "impozit": ""}
        if path.endswith(("/act", "/buletin")):                    # „pagina” spune ce iese din ea: „-” = modelul nu a scos text
            text = "" if body["pagina"] in (*self.silent, "GOALĂ") else body["pagina"]
            why = "Modelul „x” nu a scos niciun text din pagină." if body["pagina"] in self.silent else ""
            pages = list(body["texte"])
            pages[body.get("poz", len(pages)):body.get("poz", len(pages)) + 1] = [None if why else text]
            part_of = lambda l: {"indoiala": acte.doubt(acte.recognise(l)["fel"], "\n".join(p for p in l if p))}  # noqa: E731
            part = {"text": text, "necitit": why, "partial": body["pagina"] in self.cut}
            if path.endswith("/act") and body.get("baza"):         # imaginea dintr-o pagină cu text
                text, odd = acte._with_picture(body["baza"], text)
                pages[body["poz"]] = text
                return {**acte.recognise(pages), **part, "text": text, "partial": part["partial"] or bool(odd), "motiv": odd, **part_of(pages)}
            if path.endswith("/act"):
                return {**acte.recognise(pages), **part, **part_of(pages)}
            return {**buletin.recognise(pages, body["persoana"]), **part, "gata": False}
        if path.endswith("/propune"):
            return self.proposals.pop(0)
        if path.endswith("/verifica"):
            return {"rezultate": [], "oprite": {}, "scop": f"verificat {body['date']['nr_cp']}", "bife": []}
        return [] if path.endswith(("/chats", "/templates")) else {}

    def handle(self, route):
        u = urlparse(route.request.url)
        if not u.path.startswith("/api/"):
            f = STATIC / ("index.html" if u.path == "/" else u.path.removeprefix("/static/"))
            kind = {".js": "text/javascript", ".css": "text/css", ".html": "text/html"}.get(f.suffix, "application/octet-stream")
            return route.fulfill(status=200, body=f.read_bytes(), content_type=kind) if f.is_file() else route.fulfill(status=404, body="")
        body = route.request.post_data_json if route.request.method == "POST" else {}
        name = u.path.rsplit("/", 1)[-1]
        data = self.answer(u.path, body)
        self.sent.append(name)
        if code := self.fail.get(body.get("pagina")) if isinstance(body, dict) else None:
            return route.fulfill(status=code, body=json.dumps({"detail": f"Eroare de probă {code}"}), content_type="application/json")
        if name in self.hold:
            self.held.append((name, route, data))
        else:
            self.reply(route, data)

    @staticmethod
    def reply(route, data):
        route.fulfill(status=200, body=json.dumps(data), content_type="application/json")

    def release(self, name, last=False):
        got = [h for h in self.held if h[0] == name]
        h = got[-1 if last else 0]
        self.held.remove(h)
        self.reply(*h[1:])
        self.page.wait_for_timeout(150)

    def wait(self, name):
        for _ in range(100):
            if any(h[0] == name for h in self.held):
                return
            self.page.wait_for_timeout(20)
        raise AssertionError(f"nu a venit nicio cerere „{name}”")

    def open(self, people, files=(), rows=""):
        """Deschide altă lucrare, ca la alegerea unui folder."""
        self.proposals.append(proposal(people, rows))
        self.page.evaluate("(f) => { actNew(); U.files = f; actPropose(); }", [{"tip": "plan", "nume": "p"}, *files])
        self.page.wait_for_function("() => document.querySelector('#actPers') !== null")
        self.page.wait_for_timeout(100)

    def values(self, key):
        return self.page.eval_on_selector_all(f"#actPers [data-pk={key}]", "l => l.map((e) => e.value)")


@pytest.fixture
def site(browser):
    page = browser.new_page()
    s = Site(page)
    yield s
    assert s.errors == []
    page.close()


ANA, DAN = card("Popescu", "Ana", cnp="A-CNP", serie="AA", strada="Florilor", tip_strada="AL"), card("Ionescu", "Dan", cnp="D-CNP", serie="DD")


def test_meniul_documentatiilor(site):
    """Cele 15 tipuri din art. 18; se deschide doar ce e gata."""
    page, menu = site.page, site.page.locator("#cadMenu")
    assert not menu.is_visible() and "on" in page.get_attribute("#cadBtn", "class")
    page.click("#cadBtn")
    assert menu.is_visible() and page.locator("#cadMenu button").count() == 15
    assert page.locator("#cadMenu button:not([disabled])").all_inner_texts() == ["Actualizare informații cadastrale"]
    assert sorted(t[-2] for t in page.eval_on_selector_all("#cadMenu button", "l => l.map(b => b.title)")) == list("abcdefghijklmno")
    page.keyboard.press("Escape")
    assert not menu.is_visible()
    page.click("#cadBtn")
    page.click("[data-tool=cf]")
    assert not menu.is_visible() and page.is_visible("#toolCf") and not page.is_visible("#toolAct")
    page.focus("#cadBtn")
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")                                    # din tastatură, primul tip disponibil primește focusul
    assert page.is_visible("#toolAct") and not page.is_visible("#toolCf") and site.errors == []


def test_lucrare_noua(site):
    """Golește tot, doar după confirmare; ce sosește târziu pentru lucrarea veche nu mai apare."""
    page, asked = site.page, []
    assert not page.is_visible("#actNewBtn")                       # nu e nimic de golit
    site.open([person("Popescu", "Ana")])
    page.evaluate("() => actFiles()")
    page.once("dialog", lambda x: (asked.append(x.message), x.dismiss()))
    page.click("#actNewBtn")
    assert len(asked) == 1 and site.values("familie") == ["Popescu"]
    site.hold = {"verifica"}
    page.evaluate("() => { actCheck(); }")
    site.wait("verifica")
    page.once("dialog", lambda x: x.accept())
    page.click("#actForm [data-new]")
    while site.held:
        site.release("verifica")
    assert page.inner_html("#actForm") == page.inner_html("#actOut") == "" and page.inner_text("#actFiles").strip() == ""
    assert page.evaluate("() => [U.files.length, U.p, U.busy, U.touched.size]") == [0, None, 0, 0]
    assert not page.is_visible("#actNewBtn") and page.is_visible("#actDir")
    site.hold = set()
    site.open([person("Ionescu", "Dan")])                          # după golire se poate lucra mai departe
    assert site.values("familie") == ["Ionescu"] and site.errors == []


def test_raspunsul_unei_lucrari_inchise_nu_atinge_alta(site):
    site.hold = {"persoane"}
    site.open([person("Popescu", "Ana")], [ANA])
    site.wait("persoane")
    site.hold = set()
    site.open([person("Popescu", "Ana")])                          # lucrarea B: aceeași persoană, dar fără buletin
    site.release("persoane")
    assert site.values("cnp") == [""] and site.values("serie") == [""]
    assert "Popescu" not in site.page.inner_text("#ciScan")


def test_propunerea_si_verificarea_intarziate_se_ignora(site):
    site.hold = {"propune"}
    site.proposals.append(proposal([person("Veche", "Lucrare")]))
    site.page.evaluate("(f) => { actNew(); U.files = f; actPropose(); }", [{"tip": "plan", "nume": "p"}])
    site.wait("propune")
    site.hold = {"verifica"}
    site.open([person("Nouă", "Lucrare")])
    site.release("propune")
    assert site.values("familie") == ["Nouă"]
    site.page.fill("#a_nr_cp", "1")
    site.page.evaluate("() => { actCheck(); }")
    site.page.fill("#a_nr_cp", "2")
    site.page.evaluate("() => { actCheck(); }")
    site.page.wait_for_timeout(100)
    site.release("verifica", last=True)
    while site.held:
        site.release("verifica")
    assert "verificat 2" in site.page.inner_text("#actOut")        # rămâne ultima verificare cerută, nu ultima sosită
    assert site.page.is_enabled("#actGo")


def test_actele_si_scanarile_unei_lucrari_inchise(site):
    act = {"tip": "act", "nume": "5-01022026.pdf", "nr": "5", "data": "01.02.2026", "fel": "Certificat de urbanism", "emitent": "Primăria Loc. Test", "stare": "citit", "impozit": []}
    site.hold = {"acte"}
    site.open([], [act], "Act nr. 5 din 01.02.2026")
    site.page.evaluate("() => { actFill(); }")
    site.wait("acte")
    site.open([], [], "Act nr. 5 din 01.02.2026")
    site.release("acte")
    assert site.page.input_value("#a_acte") == "Act nr. 5 din 01.02.2026"
    site.hold = {"buletin"}
    site.open([person("Popescu", "Ana")], [{**ANA, "stare": "scanat", "pagini": ["x"], "cnp": ""}])
    site.wait("buletin")
    site.open([person("Ionescu", "Dan")], [{**DAN, "stare": "scanat", "pagini": ["y"], "cnp": ""}])
    site.page.wait_for_timeout(100)
    assert len([h for h in site.held if h[0] == "buletin"]) == 2   # lucrarea nouă nu așteaptă după cea închisă
    site.release("buletin")
    assert "Ionescu" in site.page.inner_text("#ciScan") and "Popescu" not in site.page.inner_text("#ciScan")


def test_persoana_scoasa_cat_se_asteapta(site):
    site.hold = {"persoane"}
    site.open([person("Popescu", "Ana"), person("Ionescu", "Dan")], [ANA, DAN])
    site.wait("persoane")
    site.page.click("[data-delp='0']")
    site.release("persoane")
    assert site.values("familie") == ["Ionescu"] and site.values("cnp") == ["D-CNP"]      # nu CNP-ul celei scoase


def test_ordinea_schimbata_cat_se_asteapta(site):
    site.hold = {"persoane"}
    site.open([person("Popescu", "Ana"), person("Ionescu", "Dan")], [ANA, DAN])
    site.wait("persoane")
    site.page.evaluate("() => { const d = actData(); d.persoane.reverse(); actRedraw(d); }")
    site.release("persoane")
    assert site.values("familie") == ["Ionescu", "Popescu"] and site.values("cnp") == ["D-CNP", "A-CNP"]


def test_campurile_omului_raman(site):
    site.hold = {"persoane"}
    site.open([person("Popescu", "Ana", serie="ZZ")], [ANA])
    site.wait("persoane")
    site.page.fill("#p_0_serie", "")                               # șters intenționat
    site.page.select_option("#p_0_art", "SOS")
    site.page.fill("#p_0_cnp", "x")
    site.page.fill("#p_0_cnp", "")
    site.page.click("#a_nr_cp")
    site.release("persoane")
    site.hold = set()
    site.page.evaluate("() => actFillPers()")                       # și la o completare ulterioară
    site.page.wait_for_timeout(200)
    assert site.values("serie") == [""] and site.values("cnp") == [""] and site.values("tip_strada") == ["SOS"]
    assert site.values("strada") == ["Florilor"]                   # ce nu a atins omul se completează
    assert "în formular e altceva la: CNP-ul, seria" in site.page.inner_text("#ciScan")


def test_buletinul_neclar_il_alege_omul(site):
    site.open([person("Marin", "Ion", sursa=""), person("Ion", "Marin", sursa="")], [card("Marin", "Ion", cnp="M-CNP")])
    assert site.values("cnp") == ["", ""] and "nu e sigur al cui e" in site.page.inner_text("#ciScan")
    site.page.click("#ciScan [data-linkci] >> nth=1")
    site.page.wait_for_timeout(200)
    assert site.values("cnp") == ["", "M-CNP"] and site.values("familie") == ["Marin", "Ion"]


def test_actul_schimbat_de_om_nu_se_completeaza_din_nou(site):
    act = {"tip": "act", "nume": "5-01022026.pdf", "nr": "5", "data": "01.02.2026", "fel": "Certificat de urbanism", "emitent": "Primăria Loc. Test", "stare": "citit", "impozit": []}
    site.open([], [act], "Certificat de urbanism nr. 5 din 01.02.2026 – Primăria Loc. Test")
    site.page.fill("#a_acte", "Certificat de urbanism nr. 5 din 01.02.2026")
    site.page.click("#a_nr_cp")
    site.page.evaluate("() => actFill()")
    site.page.wait_for_timeout(200)
    assert site.page.input_value("#a_acte") == "Certificat de urbanism nr. 5 din 01.02.2026"


def test_motivul_blocarii_apare(site):
    site.answer = lambda path, body, old=site.answer: {"rezultate": [], "oprite": {"cp": ["C1 și C2 se suprapun"], "dxf": ["C1 și C2 se suprapun"]}, "scop": "", "bife": []} if path.endswith("/verifica") else old(path, body)
    site.open([])
    site.page.click("#actGo")
    site.page.wait_for_timeout(200)
    t = site.page.inner_text("#actOut")
    assert "Nu ies ca piese finale" in t and "CP-ul: C1 și C2 se suprapun" in t and "PROVIZORIU" in t


def test_actele_necitite_se_vad_si_se_reiau(site):
    def scan(nr, page):
        return {"tip": "act", "nume": f"{nr}-04022026.pdf", "nr": nr, "data": "04.02.2026", "fel": "", "emitent": "", "impozit": [], "stare": "scanat", "pagini": [page]}
    first, last = "ACT DE CONSTATARE\nIng. Exemplu Ana", "ACT DE CONSTATARE\nIng. Exemplu Dan"
    site.silent = {first, "CI"}
    ci = {**card("", ""), "nume": "CI Popescu Ana.pdf", "persoana": "Popescu Ana", "stare": "scanat", "pagini": ["CI"]}
    site.open([person("Popescu", "Ana")], [scan("71", first), scan("72", last), ci], "Act nr. 71 din 04.02.2026\nAct nr. 72 din 04.02.2026")
    site.page.wait_for_function("() => U.files.every((f) => f.stare !== 'scanat') && !U.scanNote")
    site.page.wait_for_timeout(200)
    assert site.page.input_value("#a_acte").split("\n") == ["Act nr. 71 din 04.02.2026", "Act de constatare nr. 72 din 04.02.2026 – Ing. Exemplu Dan"]
    note = site.page.inner_text("#actScan")
    assert "Necitit: actul 71" in note and "nu a scos niciun text" in note and "nu a reieșit limpede" not in note
    assert "necitit; încearcă din nou" in site.page.inner_text("#ciScan") and "numele nu se citește" not in site.page.inner_text("#ciScan")
    site.silent, n = {"CI"}, site.sent.count("act")
    site.page.click("#actScan [data-again]")
    site.page.wait_for_function("() => document.querySelector('#a_acte').value.includes('Exemplu Ana')")
    site.page.wait_for_timeout(200)
    assert site.sent.count("act") == n + 1 and "Necitit" not in site.page.inner_text("#actScan")


def test_textul_citit_se_poate_vedea(site):
    a = {"tip": "act", "nume": "71-04022026.pdf", "nr": "71", "data": "04.02.2026", "fel": "", "emitent": "", "impozit": [], "stare": "scanat", "pagini": ["Rând <b>neclar</b> 123"]}
    site.open([person("Popescu", "Ana")], [a], "Act nr. 71 din 04.02.2026")
    site.page.wait_for_selector("#actScan details")
    site.page.click("#actScan summary")
    assert site.page.inner_text("#actScan pre") == "Rând <b>neclar</b> 123"
    assert site.page.evaluate("JSON.stringify(actSlim()).includes('neclar')") is False


def scan(nr, *pages):
    return {"tip": "act", "nume": f"{nr}-04022026.pdf", "nr": nr, "data": "04.02.2026", "fel": "", "emitent": "", "impozit": [], "stare": "scanat", "pagini": list(pages)}


def rows(*nr):
    return "\n".join(f"Act nr. {n} din 04.02.2026" for n in nr)


def settle(site):
    site.page.wait_for_function("() => !U.scan && !U.scanNote && !document.querySelector('#actScan')?.innerText.includes('Citesc')")
    site.page.wait_for_timeout(250)


def again(site):
    site.page.click("#actScan [data-again]")
    site.page.wait_for_timeout(100)
    settle(site)


FIRST, REST = "ACT DE CONSTATARE\nfila 1", "semnat\nIng. Exemplu Ana"


@pytest.mark.parametrize("second", ["Proces verbal de recepție, pomenit\nfila 2", "GOALĂ"])
def test_prima_pagina_necitita_se_poate_relua(site, second):       # OCR-001
    site.silent = {FIRST}
    site.open([], [scan("71", FIRST, second, REST)], rows("71"))
    settle(site)
    assert site.page.input_value("#a_acte") == rows("71") and "parțial" in site.page.inner_text("#actScan")
    site.silent, n = set(), site.sent.count("act")
    again(site)
    assert site.page.input_value("#a_acte") == "Act de constatare nr. 71 din 04.02.2026 – Ing. Exemplu Ana"
    assert site.sent.count("act") == n + 1 and site.page.locator("#actScan [data-again]").count() == 0      # doar pagina lipsă


def test_documentul_fara_niciun_text_nu_e_citit(site):             # OCR-001
    site.open([], [scan("71", "GOALĂ", "GOALĂ")], rows("71"))
    settle(site)
    assert "Necitit: actul 71" in site.page.inner_text("#actScan") and site.page.locator("#actScan [data-again]").count() == 1


def test_pagina_taiata_se_poate_relua(site):                       # OCR-005, în pagină
    site.cut = {FIRST}
    site.open([], [scan("71", FIRST)], rows("71"))
    settle(site)
    assert "parțial" in site.page.inner_text("#actScan") and site.page.locator("#actScan [data-again]").count() == 1


GOOD = "ACT DE CONSTATARE\nIng. Exemplu Dan"


def test_eroarea_unui_act_nu_le_opreste_pe_celelalte(site):        # OCR-002
    site.fail = {"rea": 400}
    site.open([], [scan("71", "rea"), scan("72", GOOD)], rows("71", "72"))
    settle(site)
    note = site.page.inner_text("#actScan")
    assert "Exemplu Dan" in site.page.input_value("#a_acte") and "Necitit: actul 71" in note and "72" not in note


def test_cand_modelul_lipseste_coada_asteapta(site):               # OCR-002
    site.fail = {"unu": 503, GOOD: 503}
    ci = {**card("", ""), "nume": "CI Popescu Ana.pdf", "persoana": "Popescu Ana", "stare": "scanat", "pagini": ["unu"]}
    site.open([person("Popescu", "Ana")], [ci, scan("72", GOOD)], rows("72"))
    settle(site)
    note = site.page.inner_text("#actScan")
    assert site.sent.count("act") == 0 and "În așteptare: actul 72" in note and "Necitit" not in note and "în așteptare" in site.page.inner_text("#ciScan")
    site.fail = {}
    again(site)
    assert "Exemplu Dan" in site.page.input_value("#a_acte") and site.sent.count("buletin") == 2


def test_actul_reluat_se_completeaza_si_dupa_o_editare(site):      # OCR-003
    site.silent = {GOOD}
    site.open([], [scan("71", GOOD), scan("72", GOOD.replace("Dan", "Ana")), scan("73", GOOD)], rows("71", "72", "73"))
    settle(site)
    site.page.select_option("#k_2", "Certificat de urbanism")       # omul alege felul actului 73
    was = site.page.input_value("#a_acte").split("\n")
    site.page.fill("#a_acte", "\n".join([was[0], "Act de constatare nr. 72 din 04.02.2026 – scris de om", was[2]]))
    site.page.locator("#a_acte").blur()
    site.silent = set()
    again(site)
    assert site.page.input_value("#a_acte").split("\n") == ["Act de constatare nr. 71 din 04.02.2026 – Ing. Exemplu Dan", "Act de constatare nr. 72 din 04.02.2026 – scris de om",
                                                          "Certificat de urbanism nr. 73 din 04.02.2026 – Ing. Exemplu Dan"]


def test_certificatul_fiscal_se_citeste_pana_la_capat(site):       # a doua clădire poate fi pe pagina următoare
    one = "CERTIFICAT DE ATESTARE FISCALĂ\nPRIMĂRIA COMUNEI TUZLA\nValoare impunere cladire: 1000"
    site.open([], [scan("71", one, "Valoare impunere cladire: 2000")], rows("71"))
    settle(site)
    assert site.sent.count("act") == 2


def test_arhiva_pleaca_cu_ce_scrie_acum_in_formular(site):         # AUD-001
    site.open([person("Popescu", "Ana", loc="Veche (Test, jud. Test)", siruta="1")])
    site.page.evaluate("() => { window.zips = []; const f = fetch; window.fetch = (u, o) => { if (String(u).endsWith('/zip')) zips.push(JSON.parse(o.body)); return f(u, o); }; }")
    site.page.fill("#actPers [data-pk=loc]", "Nouă (Test, jud. Test)")
    site.page.click("#actZip")
    site.page.wait_for_timeout(200)
    p = site.page.evaluate("zips[0].date.persoane[0]")
    assert p["loc"] == "Nouă (Test, jud. Test)" and "loc" in p["manual"]


def test_constructia_adaugata_nu_e_rama_plansei(site):
    p = proposal([])
    sq = p["contururi"][0]["puncte"]
    p["contururi"] = [{"strat": "Cartus", "eticheta": "", "puncte": sq, "mp": 2500, "rol": ""}, p["contururi"][0], {"strat": "0", "eticheta": "", "puncte": sq, "mp": 9, "rol": ""}, {"strat": "Cladiri", "eticheta": "", "puncte": sq, "mp": 5, "rol": "constructie"}]
    site.proposals.append(p)
    site.page.evaluate("() => { actNew(); U.files = [{ tip: 'plan', nume: 'p' }]; actPropose(); }")
    site.page.wait_for_function("() => document.querySelector('#actPers') !== null")
    for _ in range(2):
        site.page.click("text=Adaugă o construcție")
    assert site.page.eval_on_selector_all("#actB [data-k=contur]", "l => l.map((e) => e.value)") == ["3", "2"]


def test_actul_taiat_dar_recunoscut_ramane_de_reluat(site):       # OCR-001
    site.cut = {GOOD}
    site.open([], [scan("71", GOOD)], rows("71"))
    settle(site)
    note = site.page.inner_text("#actScan")
    assert "Exemplu Dan" in site.page.input_value("#a_acte") and "Citit parțial: actul 71" in note and site.page.evaluate("U.files.find((f) => f.nr === '71').pagini.length") == 1
    site.page.click("#actScan summary")
    assert "Exemplu Dan" in site.page.inner_text("#actScan pre")    # se poate verifica ce s-a citit
    site.cut = set()
    again(site)
    assert site.page.locator("#actScan [data-again]").count() == 0 and "parțial" not in site.page.inner_text("#actScan") and site.sent.count("act") == 2


def test_emitentul_sters_de_om_nu_revine_singur(site):
    site.cut = {GOOD}
    site.open([], [scan("71", GOOD), scan("72", GOOD.replace("Dan", "Ana"))], rows("71", "72"))
    settle(site)
    site.page.fill("#a_acte", "Act de constatare nr. 71 din 04.02.2026\n" + site.page.input_value("#a_acte").split("\n")[1])
    site.page.evaluate("() => actFill()")
    site.page.wait_for_timeout(200)
    assert "Exemplu Dan" not in site.page.input_value("#a_acte")


F1 = "CERTIFICAT DE ATESTARE FISCALĂ\nPRIMĂRIA COMUNEI TUZLA\nValoare impunere cladire: 1000"


def test_certificatul_fiscal_lung_se_citeste_tot(site):            # OCR-009
    site.open([], [scan("71", F1, "pagina 2", "Valoare impunere cladire: 2000", "pagina 4", "pagina 5")], rows("71"))
    settle(site)
    assert site.sent.count("act") == 5 and site.page.evaluate("U.files.find((f) => f.nr === '71').impozit") == ["1000", "2000"]


def test_alt_act_lung_se_citeste_doar_cat_trebuie(site):
    site.open([], [scan("71", "fila 1", "fila 2", "fila 3", "fila 4", "fila 5"), scan("72", GOOD, "2", "3", "4")], rows("71", "72"))
    settle(site)
    assert site.sent.count("act") == 3 + 1                         # primele două și ultima; la celălalt ajunge prima


def test_paginile_peste_limita_lasa_certificatul_incomplet(site):
    site.open([], [{**scan("71", F1, "pagina 2"), "omise": 4}], rows("71"))
    settle(site)
    assert "Citit parțial: actul 71" in site.page.inner_text("#actScan") and site.page.evaluate("U.files.find((f) => f.nr === '71').impozit") == []


def test_actul_pe_jumatate_scanat_citeste_doar_scanarea(site):
    a = {**scan("71", None, "Valoare impunere cladire: 2000"), "texte": [F1, None], "fel": "Certificat de atestare fiscală", "emitent": "Primăria Loc. Tuzla"}
    site.open([], [a], rows("71"))
    settle(site)
    assert site.sent.count("act") == 1 and site.page.evaluate("U.files.find((f) => f.nr === '71').impozit") == ["1000", "2000"]


def fiscal_mixed(picture):
    """Certificat fiscal cu text digital pe ambele pagini; pe a doua e și un tabel ca imagine."""
    return {**scan("71", None, picture), "texte": [F1, "pagina 2, cu text"], "mixte": [1], "baze": [None, "pagina 2, cu text"], "fel": "Certificat de atestare fiscală", "emitent": "Primăria Loc. Tuzla"}


MORE = "Valoare impunere cladire: 2000"
WORTH = "U.files.find((f) => f.nr === '71').impozit"


def test_tabelul_din_imagine_se_adauga_la_textul_paginii(site):    # OCR-009
    site.open([], [fiscal_mixed(MORE)], rows("71"))
    settle(site)
    assert site.sent.count("act") == 1 and site.page.evaluate(WORTH) == ["1000", "2000"] and "parțial" not in site.page.inner_text("#actScan")


def test_tabelul_necitit_lasa_valoarea_goala_si_se_reia(site):
    site.silent = {MORE}
    site.open([], [fiscal_mixed(MORE)], rows("71"))
    settle(site)
    assert "Citit parțial: actul 71" in site.page.inner_text("#actScan") and site.page.evaluate(WORTH) == [] and "Primăria Loc. Tuzla" in site.page.input_value("#a_acte")
    site.silent = set()
    again(site)
    assert site.page.evaluate(WORTH) == ["1000", "2000"] and site.page.locator("#actScan [data-again]").count() == 0


def test_sumele_nelegate_din_imagine_se_spun(site):
    site.open([], [fiscal_mixed("C2 casă 2000,50")], rows("71"))
    settle(site)
    assert "2000,50" in site.page.inner_text("#actScan") and "Verifică tu certificatul" in site.page.inner_text("#actScan") and site.page.evaluate(WORTH) == []


def test_fara_model_valoarea_ramane_goala(site):
    site.fail = {MORE: 503}
    site.open([], [fiscal_mixed(MORE)], rows("71"))
    settle(site)
    assert "În așteptare: actul 71" in site.page.inner_text("#actScan") and site.page.evaluate(WORTH) == []
    site.fail = {}
    again(site)
    assert site.page.evaluate(WORTH) == ["1000", "2000"]


def test_totalul_certificatului_se_controleaza_la_sfarsit(site):  # issue #36
    total = "Total valoare imp. cladire 3000 lei"
    site.open([], [scan("71", F1 + "\n" + total, MORE), scan("72", F1 + "\n" + total, "pagina 2")], rows("71", "72"))
    settle(site)
    note = site.page.inner_text("#actScan")
    assert site.page.evaluate(WORTH) == ["1000", "2000"] and site.page.evaluate(WORTH.replace("71", "72")) == []
    assert "Citit parțial: actul 72" in note and "3000.00" in note and "actul 71" not in note


def test_suma_intreaga_din_tabelul_mic_se_spune(site):
    site.open([], [fiscal_mixed("Construcție | Valoare impozabilă (lei)\nC2 | 2000")], rows("71"))
    settle(site)
    assert "(2000)" in site.page.inner_text("#actScan") and site.page.evaluate(WORTH) == []


def test_cladirea_fara_acte_nu_are_valoare_de_impozitare(site):
    p = proposal([])
    p["contururi"].append({**p["contururi"][0], "strat": "Cladiri", "mp": 5, "rol": "constructie"})
    one = {"contur": 1, "destinatie": "", "regim": "P", "desf": "5", "mentiuni": "", "impozit": "2000"}
    p["constructii"] = [{**one, "nr": 1, "acte": True}, {**one, "nr": 2, "acte": False}]
    site.proposals.append(p)
    site.page.evaluate("() => { actNew(); U.files = [{ tip: 'plan', nume: 'p' }]; actPropose(); }")
    site.page.wait_for_function("() => document.querySelectorAll('#actB [data-k=impozit]').length === 2")
    tax = site.page.locator("#actB [data-k=impozit]")
    assert [(tax.nth(i).input_value(), tax.nth(i).is_disabled()) for i in (0, 1)] == [("2000", False), ("", True)]
    first = site.page.locator("#actB [data-k=acte]").first
    first.uncheck()
    assert (tax.first.input_value(), tax.first.is_disabled()) == ("", True) and site.page.evaluate("actData().constructii[0].impozit") == ""
    first.check()
    assert (tax.first.input_value(), tax.first.is_disabled()) == ("2000", False)


def test_mai_multe_carnete_gps_raman(site):                        # 0.17.0
    got = site.page.evaluate("""() => { actNew();
      for (const [tip, nume, job] of [["gps", "a.rw5", "A"], ["gps", "b.rw5", "B"], ["gps", "a.rw5", "A"], ["cp", "1.cpxml"], ["cp", "2.cpxml"], ["ts", "x_600.txt", "X"], ["ts", "y_600.txt", "Y"]]) actAdd({ tip, nume, job });
      return U.files.map((f) => f.nume).sort(); }""")
    assert got == ["2.cpxml", "a.rw5", "b.rw5", "x_600.txt", "y_600.txt"] and site.errors == []      # 0.19.0: și carnetele stației totale rămân toate


def test_pagina_stampilei(site):                                   # 0.18.0
    from .test_stampila import picture
    png, state = picture(), {"has": False, "sent": []}

    def answer(route):
        if route.request.method == "POST":
            state["sent"].append(route.request.post_data_buffer or b"")
            state["has"] = bool(state["sent"][-1])
            return route.fulfill(json={"ok": True})
        return route.fulfill(body=png, content_type="image/png") if state["has"] else route.fulfill(status=404, json={"detail": "x"})
    site.page.route("**/api/admin/stampila*", answer)
    site.page.evaluate("""() => { document.body.innerHTML = '<div id="t"></div><div id="toast"></div>'; admSettings($("#t"), "stamp"); }""")
    site.page.wait_for_selector("text=Nu e încărcată nicio ștampilă.")
    site.page.set_input_files("#stFile", {"name": "s.png", "mimeType": "image/png", "buffer": png})
    site.page.wait_for_selector("#stImg")
    assert state["sent"] == [png] and site.page.evaluate("$('#stImg').naturalWidth || 300") == 300
    if out := __import__("os").environ.get("HUB_POZA"):
        site.page.screenshot(path=out)
    site.page.click("#stDel")
    site.page.wait_for_selector("text=Nu e încărcată nicio ștampilă.")
    assert state["sent"][-1] == b""


def test_intrebarea_despre_punctele_din_carnete(site):             # 0.18.4
    real, sent = site.answer, []

    def answer(path, body):
        if path.endswith(("/verifica", "/zip")):
            sent.append((path.rsplit("/", 1)[-1], body["date"]["puncte_carnet"]))
        r = real(path, body)
        return {**r, "puncte": "2 din 3 <b>puncte</b> lipsesc."} if path.endswith("/verifica") else r
    site.answer = answer
    site.proposals.append({**proposal([]), "gen_dxf": True})
    site.page.evaluate("() => { actNew(); U.files = [{ tip: 'plan', nume: 'p' }]; actPropose(); }")
    site.page.wait_for_selector("#actPts")
    assert "2 din 3 <b>puncte</b> lipsesc." in site.page.inner_text("#actPts")
    site.page.click("#actZip")                                     # fără răspuns, arhiva așteaptă
    site.page.wait_for_timeout(150)
    assert sent == [("verifica", "")]
    site.page.click("text=Da, ia-le din carnete")
    site.page.wait_for_selector("#actPts [data-pts=da][aria-pressed=true]")
    assert sent == [("verifica", ""), ("zip", "da"), ("verifica", "da")]
    site.page.click("text=Nu, rămâne ca în PAD")                   # răspunsul se poate schimba, fără să pornească altă arhivă
    site.page.wait_for_selector("#actPts [data-pts=nu][aria-pressed=true]")
    assert sent[3:] == [("verifica", "nu")]
    site.open([])                                                  # altă lucrare: întrebarea se pune din nou
    site.page.wait_for_timeout(150)
    assert sent[-1] == ("verifica", "")


def test_valorile_de_impozitare_pe_cladiri(site):                  # 0.19.0
    real, sent = site.answer, []

    def answer(path, body):
        r = real(path, body)
        if path.endswith("/acte"):
            sent.append(body["constructii"])
            return {**r, "impozite": {"1": "61.204,37", "2": "90.000,00"}, "suprafete": {"1": "50.2"}}
        return r
    site.answer = answer
    b = {"contur": 0, "destinatie": "", "cod": "CL", "regim": "P", "desf": 49.8, "mp_acte": "", "acte": True, "impozit": ""}
    site.proposals.append({**proposal([]), "constructii": [{**b, "nr": 1, "mentiuni": "edificată în anul 2021"}, {**b, "nr": 2, "desf": 80.4, "mentiuni": "", "impozit": "5"}]})
    site.page.evaluate("() => { actNew(); U.files = [{ tip: 'plan', nume: 'p' }]; return actPropose(); }")
    site.page.evaluate("() => actFill()")
    assert sent[-1] == [{"nr": "1", "mp": "49.8", "mentiuni": "edificată în anul 2021"}, {"nr": "2", "mp": "80.4", "mentiuni": ""}]
    assert site.page.eval_on_selector_all("#actB [data-k=impozit]", "l => l.map((x) => x.value)") == ["61.204,37", "5"] and site.errors == []      # ce e completat nu se schimbă
    assert site.page.eval_on_selector_all("#actB [data-k=mp_acte]", "l => l.map((x) => x.value)") == ["50.2", ""]      # 0.19.2: din certificatul de edificare
