"""Diacriticele stricate de instalarea veche (UTF-8 citit ca ANSI) se refac o singură dată."""
import json

import pytest

from app import config
from app.config import CONFIG_FILE, DEFAULT_SYSTEM_PROMPT, load_config, repair_text, set_port

TEXT = DEFAULT_SYSTEM_PROMPT + " Începe cu răspunsul: „așa” – Ăî ÂÎȘȚ m² 5 € ÎN ȚARĂ."


def mangle(s):
    """Ce făcea Get-Content din PowerShell 5: cp1252, cu octeții nedefiniți lăsați ca atare."""
    return "".join(bytes([b]).decode("cp1252") if b not in (0x81, 0x8d, 0x8f, 0x90, 0x9d) else chr(b) for b in s.encode())


@pytest.mark.parametrize("ori", [0, 1, 2, 4])
def test_reface(ori):
    s = TEXT
    for _ in range(ori):
        s = mangle(s)
    assert (s == TEXT) == (ori == 0)
    assert repair_text({"a": [s, 3, None], "b": s + " Și țară."}) == {"a": [TEXT, 3, None], "b": TEXT + " Și țară."}


def test_o_singura_data(users):
    CONFIG_FILE.write_text(json.dumps({"system_prompt": mangle(TEXT), "docs_dir": mangle("D:\\Acte țară"), "port": 1}), encoding="utf-8-sig")
    c = load_config()
    assert c["system_prompt"] == TEXT and c["docs_dir"] == "D:\\Acte țară"
    set_port(8600)
    raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    assert raw["port"] == 8600 and raw["system_prompt"] == TEXT and raw["text_ok"]
    raw["system_prompt"] = "ROMÂ»"
    config.write_json(CONFIG_FILE, raw)
    assert load_config()["system_prompt"] == "ROMÂ»"
