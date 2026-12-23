"""Pictograma și manifestul se încarcă fără autentificare; de acolo ia Chrome numele aplicației instalate."""
import re

from app.config import STATIC_DIR


def test_pictograme_fara_autentificare(anon):
    m = anon.get("/static/manifest.json")
    assert m.status_code == 200 and m.json()["name"] == m.json()["short_name"] == "eSurvey AI Hub"
    assert (m.json()["start_url"], m.json()["display"]) == ("/", "standalone")
    urls = [i["src"] for i in m.json()["icons"]] + ["/favicon.ico"]
    for page in ("index.html", "login.html"):
        html = (STATIC_DIR / page).read_text(encoding="utf-8")
        assert 'rel="manifest" href="/static/manifest.json"' in html
        urls += re.findall(r'(?:href|src)="(/static/[^"]+\.(?:png|svg|ico)[^"]*)"', html)
    for u in set(urls):
        r = anon.get(u)
        assert r.status_code == 200 and r.headers["content-type"].startswith("image/"), u
