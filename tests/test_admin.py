import time

import pyotp

from app import auth

from .conftest import ADMIN_SECRET, PASSWORD


def _next(secret):
    """Un cod valid, diferit de cel curent (un cod nu se poate folosi de două ori)."""
    return pyotp.TOTP(secret).at(time.time() + 30)


def test_utilizator_nou_fara_2fa(admin, anon):
    r = admin.post("/api/admin/users", json={"action": "create", "user": "mihai", "name": "Mihai",
                                              "password": "Alta-Parola-123", "role": "utilizator", "code": admin.code()})
    assert r.status_code == 200 and "qr" not in r.json()
    assert anon.post("/api/login", json={"username": "mihai", "password": "Alta-Parola-123"}).status_code == 200
    assert auth.role_of("mihai") == "utilizator"


def test_admin_nou_primeste_qr_si_2fa_obligatoriu(admin, anon):
    import time
    r = admin.post("/api/admin/users", json={"action": "create", "user": "dan", "name": "Dan",
                                              "password": "Alta-Parola-123", "role": "admin",
                                              "code": pyotp.TOTP(ADMIN_SECRET).at(time.time() + 30)})
    assert r.status_code == 200
    d = r.json()
    assert "<svg" in d["qr"]
    assert anon.post("/api/login", json={"username": "dan", "password": "Alta-Parola-123"}).json() == {"need_code": True}
    code = pyotp.TOTP(d["secret"]).now()
    assert anon.post("/api/login", json={"username": "dan", "password": "Alta-Parola-123", "code": code}).status_code == 200


def test_cont_nou_cere_cod_2fa_corect(admin):
    r = admin.post("/api/admin/users", json={"action": "create", "user": "x1", "password": "Alta-Parola-123",
                                              "code": "000000"})
    assert r.status_code == 403
    assert "x1" not in auth.get_users()


def test_parola_scurta_si_nume_invalid(admin):
    assert admin.post("/api/admin/users", json={"action": "create", "user": "x2", "password": "scurta",
                                                 "code": admin.code()}).status_code == 400
    assert admin.post("/api/admin/users", json={"action": "create", "user": "a b/c", "password": "Alta-Parola-123",
                                                 "code": admin.code()}).status_code == 400


def test_nu_isi_sterge_propriul_cont(admin):
    assert admin.post("/api/admin/users", json={"action": "delete", "user": "sef", "code": admin.code()}).status_code == 400
    assert admin.post("/api/admin/users", json={"action": "role", "user": "sef", "role": "utilizator",
                                                 "code": admin.code()}).status_code == 400


def test_stergere_si_rol(admin):
    assert admin.post("/api/admin/users", json={"action": "role", "user": "ana", "role": "admin",
                                                 "code": admin.code()}).status_code == 200
    assert auth.role_of("ana") == "admin"
    assert admin.post("/api/admin/users", json={"action": "delete", "user": "ana",
                                                 "code": _next(ADMIN_SECRET)}).status_code == 200
    assert "ana" not in auth.get_users()


def test_setari(admin):
    assert admin.post("/api/admin/settings", json={"context": 100}).status_code == 400
    assert admin.post("/api/admin/settings", json={"context": 16384, "default_model": "qwen3:8b",
                                                    "system_prompt": "Test"}).status_code == 200
    s = admin.get("/api/admin/settings").json()
    assert s["context"] == 16384 and s["default_model"] == "qwen3:8b" and s["system_prompt"] == "Test"


def test_schimbare_parola(user):
    r = user.post("/api/me/password", json={"current": PASSWORD, "new": "Parola-Noua-12345", "code": user.code()})
    assert r.status_code == 200
    assert auth.verify_password("Parola-Noua-12345", auth.get_users()["ana"]["password"])


def test_jurnal(admin):
    admin.post("/api/admin/settings", json={"context": 8192})
    assert any(e["action"] == "setări" for e in admin.get("/api/admin/audit").json())
