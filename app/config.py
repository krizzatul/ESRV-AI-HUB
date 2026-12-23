"""Configurare și stocare date pentru eSurvey AI Hub."""
import json
import os
import threading
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
# HUB_DATA_DIR: doar pentru teste (date într-un dosar temporar)
DATA_DIR = Path(os.environ.get("HUB_DATA_DIR") or BASE_DIR / "data")
STATIC_DIR = BASE_DIR / "static"
DATA_DIR.mkdir(parents=True, exist_ok=True)

CONFIG_FILE = DATA_DIR / "config.json"
USERS_FILE = DATA_DIR / "users.json"
AUDIT_FILE = DATA_DIR / "audit.log"
CHATS_DIR = DATA_DIR / "chats"

IS_WINDOWS = os.name == "nt"
VERSION = (BASE_DIR / "VERSION").read_text(encoding="utf-8").strip() if (BASE_DIR / "VERSION").exists() else "0.0.0"

DEFAULT_SYSTEM_PROMPT = (
    "Ești asistentul AI al firmei eSurvey GeoControl SRL din Tuzla, județul Constanța, care lucrează în topografie, "
    "cadastru și geodezie. Răspunzi în limba română, clar și la obiect. Folosești terminologia românească de "
    "specialitate (carte funciară, număr cadastral, Stereo 70, OCPI, ANCPI, intravilan, extravilan). "
    "Nu inventa articole de lege, numere de acte normative, coordonate sau suprafețe: dacă nu ești sigur, spui asta "
    "și explici ce trebuie verificat."
)

DEFAULT_CONFIG = {
    # Hub-ul e gândit pentru rețeaua locală: firewall-ul (regula eSurveyAIHub) îl deschide doar pentru LocalSubnet.
    "host": "0.0.0.0",
    "port": 8600,
    # a doua barieră după firewall: orice altă adresă primește 403 înainte de orice altceva
    "allowed_networks": ["127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "::1/128", "fe80::/10"],
    "name": "hub.esurvey.ro",      # numele din rețeaua locală (înregistrare A în ClouDNS → IP-ul serverului)
    "tls": True,
    "cert_file": "data/cert.pem",
    "key_file": "data/key.pem",
    "secure_cookies": True,
    "session_minutes": 120,
    "session_max_hours": 12,
    # 2FA oprit temporar (cât timp Hub-ul e în dezvoltare): doar parola. Secretele 2FA deja configurate rămân salvate
    # și se folosesc din nou când se pune True.
    "twofa": False,
    "max_login_failures": 5,
    "lockout_minutes": 15,
    "account_max_failures": 10,
    "account_window_minutes": 30,
    "account_lock_minutes": 30,
    # Modelele rulează în Ollama, administrat de Server Manager. Ollama ascultă doar local.
    "ollama_url": "http://127.0.0.1:11434",
    "default_model": "",
    "context": 8192,
    "keep_alive": "30m",
    # documente: modelul care transformă textul în vectori (căutarea după sens) și cel care citește scanările („” = oprit)
    "embed_model": "bge-m3",
    "ocr_model": "qwen3-vl:8b",
    # contextul folosit când conversația are fișiere atașate (imaginile și planurile cer mai mult loc)
    "attach_context": 16384,
    # unde stau documentele și baza lor; „” = data\. Se schimbă din Server Manager → AI → Stocare, care le și mută.
    "docs_dir": "",
    "system_prompt": DEFAULT_SYSTEM_PROMPT,
    # copia de siguranță (Administrare → Setări → Copie de siguranță); valorile lipsă sunt în app/backup.py
    "backup": {},
}

_lock = threading.Lock()


def _read_json(path: Path, default):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _write_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def load_config() -> dict:
    from . import secretbox
    cfg = dict(DEFAULT_CONFIG)
    cfg.update(secretbox.config_from_disk(_read_json(CONFIG_FILE, {})))
    return cfg


def save_config(cfg: dict):
    from . import secretbox
    with _lock:
        _write_json(CONFIG_FILE, secretbox.config_for_disk(cfg))


def read_json(path: Path, default):
    with _lock:
        return _read_json(path, default)


def write_json(path: Path, data):
    with _lock:
        _write_json(path, data)


def update_json(path: Path, default, fn):
    """Citește, modifică și scrie un fișier JSON sub același lacăt."""
    with _lock:
        data = _read_json(path, default)
        res = fn(data)
        out = data if res is None else res
        _write_json(path, out)
        return out


CONFIG = load_config()


def resolve_path(p: str) -> Path:
    path = Path(p)
    if path.is_absolute():
        return path
    if path.parts and path.parts[0] == "data":      # „data/...” = dosarul de date (care poate fi mutat)
        return DATA_DIR.joinpath(*path.parts[1:])
    return BASE_DIR / path
