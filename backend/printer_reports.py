"""Validated printer reports stored transactionally outside demo fixtures."""
import json
import os
import sqlite3
from pathlib import Path
from settings import demo_mode

SAMPLE_FILE = Path(__file__).parent / "sample_data" / "installed_printers_store.json"
STORE_FILE = Path(os.getenv("PRINTER_REPORT_DB", str(Path(__file__).parent / "data" / "printers.sqlite3")))


def _connect():
    STORE_FILE.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(STORE_FILE, timeout=10)
    connection.execute("CREATE TABLE IF NOT EXISTS reports (device TEXT PRIMARY KEY, collected_at TEXT NOT NULL, printers TEXT NOT NULL)")
    return connection


def save_report(device_name: str, printers: list[dict], collected_at: str) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT INTO reports VALUES (?, ?, ?) ON CONFLICT(device) DO UPDATE SET "
            "collected_at=excluded.collected_at, printers=excluded.printers "
            "WHERE excluded.collected_at >= reports.collected_at",
            (device_name.upper(), collected_at, json.dumps(printers)),
        )


def get_installed_printers(device_name: str) -> list[dict]:
    if demo_mode():
        return json.loads(SAMPLE_FILE.read_text(encoding="utf-8")).get(device_name.upper(), [])
    if not STORE_FILE.exists():
        return []
    with _connect() as conn:
        row = conn.execute("SELECT printers FROM reports WHERE device=?", (device_name.upper(),)).fetchone()
    return json.loads(row[0]) if row else []
