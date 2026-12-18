"""0.2: acces doar din rețeaua locală, 2FA obligatoriu doar pentru administratori, certificatul firmei."""
import pyotp
from fastapi.testclient import TestClient

from app import auth, main
from .conftest import PASSWORD


def _c(ip):
    return TestClient(main.app, base_url="https://127.0.0.1", client=(ip, 1), raise_server_exceptions=False,
                      headers={"X-Hub-Request": "1"})


def test_doar_retea_locala(users):
    for ip in ("82.76.238.113", "8.8.8.8", "2001:db8::5"):
        assert _c(ip).get("/login").status_code == 403
        assert _c(ip).get("/api/health").status_code == 403
    assert _c("192.168.50.31").get("/login").status_code == 200
    assert _c("127.0.0.1").get("/api/health").status_code == 200


def test_antetul_de_proxy_ignorat(users):
    r = _c("8.8.8.8").get("/login", headers={"X-Forwarded-For": "192.168.50.5"})
    assert r.status_code == 403


def test_utilizator_isi_activeaza_si_dezactiveaza_2fa(users):
    auth.set_user("ion", PASSWORD, "", "utilizator", "Ion")
    c = _c("192.168.50.40")
    assert c.post("/api/login", json={"username": "ion", "password": PASSWORD}).status_code == 200
    assert c.get("/api/me").json()["totp"] is False
    r = c.post("/api/me/2fa/begin", json={}).json()
    assert c.post("/api/me/2fa/confirm", json={"code": "000000"}).status_code == 403
    assert c.post("/api/me/2fa/confirm", json={"code": pyotp.TOTP(r["secret"]).now()}).status_code == 200
    assert auth.has_totp("ion")
    c2 = _c("192.168.50.41")
    assert c2.post("/api/login", json={"username": "ion", "password": PASSWORD}).json() == {"need_code": True}
    import time
    assert c.post("/api/me/2fa/disable", json={"code": pyotp.TOTP(r["secret"]).at(time.time() + 30)}).status_code == 200
    assert not auth.has_totp("ion")


def test_admin_fara_2fa_poate_doar_sa_il_configureze(users):
    auth.set_user("boss", PASSWORD, "", "admin", "Boss")
    c = _c("192.168.50.42")
    assert c.post("/api/login", json={"username": "boss", "password": PASSWORD}).status_code == 200
    assert c.get("/api/me").json()["needs_2fa_setup"] is True
    assert c.get("/api/chats").status_code == 403
    assert c.get("/api/admin/users").status_code == 403
    r = c.post("/api/me/2fa/begin", json={}).json()
    assert c.post("/api/me/2fa/confirm", json={"code": pyotp.TOTP(r["secret"]).now()}).status_code == 200
    assert c.get("/api/chats").status_code == 200


def test_adminul_nu_isi_poate_dezactiva_2fa(admin):
    assert admin.post("/api/me/2fa/disable", json={"code": admin.code()}).status_code == 403
    assert auth.has_totp("sef")


def test_certificatul_firmei(users, tmp_path, monkeypatch):
    from app import tlscert
    from app.config import CONFIG
    monkeypatch.setattr(tlscert, "TLS", tmp_path)
    monkeypatch.setattr(tlscert, "CA_CRT", tmp_path / "ca.crt")
    monkeypatch.setattr(tlscert, "CA_KEY", tmp_path / "ca.key")
    monkeypatch.setitem(CONFIG, "cert_file", str(tmp_path / "cert.pem"))
    monkeypatch.setitem(CONFIG, "key_file", str(tmp_path / "key.pem"))
    crt, _ = tlscert.ensure()
    from cryptography import x509
    c = x509.load_pem_x509_certificate(open(crt, "rb").read())
    ca = x509.load_pem_x509_certificate((tmp_path / "ca.crt").read_bytes())
    assert c.issuer == ca.subject
    assert "hub.esurvey.ro" in c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)
    nc = ca.extensions.get_extension_for_class(x509.NameConstraints).value
    assert any(getattr(s, "value", None) == "esurvey.ro" for s in nc.permitted_subtrees)
    r = _c("192.168.50.43").get("/ca.crt")
    assert r.status_code == 200 and b"BEGIN CERTIFICATE" in r.content and b"PRIVATE" not in r.content


def test_admin_fara_intrebari(tmp_path, monkeypatch):
    import configurare
    from app import auth
    monkeypatch.setenv("HUB_ADMIN_PASSWORD", "o-parola-lunga-123")
    configurare.make_user_unattended("sef")
    u = auth.get_users()["sef"]
    assert u["role"] == "admin" and "totp" not in u
    assert auth.needs_2fa_setup("sef")
    import os
    assert "HUB_ADMIN_PASSWORD" not in os.environ
    monkeypatch.setenv("HUB_ADMIN_PASSWORD", "scurta")
    import pytest
    with pytest.raises(ValueError):
        configurare.make_user_unattended("altul")
