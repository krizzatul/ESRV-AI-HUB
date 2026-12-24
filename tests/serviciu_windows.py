"""Rulat de tests/serviciu_windows.ps1 ca LOCAL SERVICE: copia de siguranță cu drepturile, DPAPI și rețeaua adevărate ale serviciului."""
import getpass
import os
import sys
import traceback
from pathlib import Path

PW, NAS, SECRET = "Parola copiilor 2026", r"\\localhost\hubnas\copii hub", "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"


def expect(fn, *words):
    from app.backup import BackupError
    try:
        fn()
    except BackupError as e:
        assert any(w in str(e) for w in words), e
        print("  refuzat, cum trebuie:", e)
        return
    raise AssertionError("trebuia refuzat")


def main(step: str, base: Path):
    os.environ["HUB_DATA_DIR"] = str(base / ("date2" if step == "nou" else "date"))
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from app import auth, backup, chats, docs, secretbox
    from app.config import CONFIG, USERS_FILE
    print("pas:", step, "| cont:", getpass.getuser() if os.environ.get("USERNAME") else "?")
    nas = {"dest": NAS, "nas_user": "hubnas", "nas_password": "Proba-Nas-2026!", "passphrase": PW, "enabled": True}
    if step == "refuz":
        auth.set_user("sef", "Parola-Test-12345", SECRET, "admin")
        assert '"totp": "dpapi:' in USERS_FILE.read_text(encoding="utf-8")
        chats.save_chat("sef", {"messages": [{"role": "user", "content": "Întrebare"}]})
        cid = docs.save_collection("sef", {"name": "Legi"})
        tmp = docs.FILES_DIR.parent / "x.tmp"
        tmp.write_bytes(b"Legea 7/1996 " * 1_000_000)
        docs.FILES_DIR.mkdir(exist_ok=True)
        docs.add_document("sef", cid, "", "lege.txt", ".txt", tmp, "sha")
        expect(lambda: backup.save_cfg({"dest": str(base / "copii"), "passphrase": PW}), "icacls")
        expect(lambda: backup.save_cfg({"dest": r"Q:\copii", "passphrase": PW}), "Discul Q:")
    elif step == "local":
        backup.save_cfg({"dest": str(base / "copii"), "passphrase": PW, "enabled": True})
        h = backup.run()
        assert h["status"] == "ok", h
        cid, did = (lambda c: (c["id"], docs.listing("sef", c["id"])["docs"][0]["id"]))(docs.collections("sef")[0])
        from app import winfiles
        with winfiles.open_shared(docs.file_path(cid, did, ".txt")) as f:          # un document în curs de copiere poate fi șters
            f.read(10)
            copy = docs.file_path(cid, did, ".txt")
            data = copy.read_bytes()
            copy.unlink()
        copy.write_bytes(data)
        import tempfile

        from app import archive
        from tests.rar import rar
        d = Path(tempfile.mkdtemp(dir=docs.FILES_DIR / "_primire"))                 # RAR, cu biblioteca din Windows
        (d / "a.rar").write_bytes(rar({"Lucrare țară/Memoriu [Ordin 600].txt": b"text"}))
        assert archive._rar(d / "a.rar", d) == [{"path": "Lucrare țară/Memoriu [Ordin 600].txt", "size": 4, "file": "0001.txt"}]
        secretul = backup.CONFIG["backup"]["passphrase"]
        assert secretul == PW
        backup.start_restore({"name": h["file"]}, "sef")                            # peste datele actuale, cu fișierele jurnalului deschise
        wait(backup)
        assert auth.get_users()["sef"]["totp"] == SECRET and len(chats.list_chats("sef")) == 1
    elif step == "nas":
        expect(lambda: backup.save_cfg({"dest": NAS, "passphrase": PW}), "LOCAL SERVICE", "mod de conectare", "nu acceptă")
        expect(lambda: backup.save_cfg({**nas, "nas_password": "gresita"}), "nu acceptă")
        expect(lambda: backup.save_cfg({**nas, "dest": r"\\localhost\nuexista\x"}), "Nu găsesc")
        backup.save_cfg(nas)
        h = backup.run()
        assert h["status"] == "ok", h
        assert backup.copies({})["copies"][0]["name"] == h["file"]
        r = backup.browse({})
        print("  discuri:", [(f["name"], f["label"]) for f in r["folders"]])
        assert "C:\\" in [f["name"] for f in r["folders"]]
        assert "Windows" in [f["name"] for f in backup.browse({"dest": "C:\\"})["folders"]] and backup.browse({"dest": "C:\\"})["parent"] == ""
        r = backup.browse({"dest": r"\\localhost\hubnas"})
        assert [f["name"] for f in r["folders"]] == ["copii hub"] and r["parent"] == "", r
        assert backup.browse({"dest": r"\\localhost\hubnas", "new": "Copii țară"})["path"].endswith("Copii țară")
        expect(lambda: backup.browse({"dest": str(base), "new": "x"}), "icacls")
    elif step == "nou":                          # alt Windows: secretele criptate dincolo nu se pot citi aici
        secretbox._ENTROPY = b"alt calculator"
        auth.set_user("nou", "Parola-Test-12345", "", "admin")
        old = next(iter(__import__("json").loads((base / "date" / "users.json").read_text(encoding="utf-8")).values()))["totp"]
        assert old.startswith("dpapi:") and secretbox.reveal(old) == ""
        here = {k: nas[k] for k in ("dest", "nas_user", "nas_password", "passphrase")}
        name = backup.copies(here)["copies"][0]["name"]
        backup.start_restore({**here, "name": name}, "nou")
        wait(backup)
        assert list(auth.get_users()) == ["sef"] and auth.get_users()["sef"]["totp"] == SECRET
        assert '"totp": "dpapi:' in USERS_FILE.read_text(encoding="utf-8")
        d = docs.listing("sef", docs.collections("sef")[0]["id"])["docs"][0]
        assert docs.document_file("sef", d["id"])[0].stat().st_size == 13_000_000
        assert CONFIG["backup"]["nas_password"] == nas["nas_password"] and backup.run()["status"] == "ok"
    print("  reușit")


def wait(backup):
    import time
    while backup._state["running"]:
        time.sleep(0.1)
    assert backup.history()[0]["status"] == "ok", backup.history()[0]


if __name__ == "__main__":
    out = Path(sys.argv[2]) / "date" / f"rezultat_{sys.argv[1]}.log"
    with open(out, "w", encoding="utf-8", buffering=1) as f:
        sys.stdout = sys.stderr = f
        try:
            main(sys.argv[1], Path(sys.argv[2]))
        except BaseException:
            traceback.print_exc()
            sys.exit(1)
