"""
Store simples (arquivo JSON) para os relatorios de impressoras instaladas
que o script scripts/Get-InstalledPrinters.ps1 envia via POST.

Isso e o primeiro ponto do prototipo que RECEBE dado (em vez de so puxar
de uma API como Intune/Vicarius) -- por isso precisa de algum lugar pra
guardar entre uma chamada e outra. Um arquivo JSON resolve pro prototipo;
em producao, isso deveria ser uma tabela num banco de verdade (Postgres/
SQLite), nao um arquivo.

Chave usada: nome do dispositivo (deviceName reportado pelo script),
normalizado em maiusculas, pra casar com o "name" que ja usamos no
Device vindo do Intune.
"""

import json
from pathlib import Path
from threading import Lock

STORE_FILE = Path(__file__).parent / "sample_data" / "installed_printers_store.json"
_lock = Lock()


def _read_all() -> dict:
    if not STORE_FILE.exists():
        return {}
    return json.loads(STORE_FILE.read_text(encoding="utf-8"))


def _write_all(data: dict) -> None:
    STORE_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def save_report(device_name: str, printers: list[dict]) -> None:
    with _lock:
        data = _read_all()
        data[device_name.upper()] = printers
        _write_all(data)


def get_installed_printers(device_name: str) -> list[dict]:
    data = _read_all()
    return data.get(device_name.upper(), [])
