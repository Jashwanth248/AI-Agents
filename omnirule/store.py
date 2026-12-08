"""Local SQLite reference records and idempotent file processing."""
import csv
import json
import sqlite3
from pathlib import Path


def connect(path: str | Path) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(path))
    db.execute("PRAGMA busy_timeout = 5000")
    db.execute("CREATE TABLE IF NOT EXISTS records (record_id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS processed_files (sha256 TEXT PRIMARY KEY, filename TEXT NOT NULL, ack_json TEXT NOT NULL)")
    db.commit()
    return db


def seed_records(db: sqlite3.Connection, path: str | Path, key: str = "customer_id") -> int:
    """Load fictional starting records; never overwrite existing IDs."""
    with Path(path).open(newline="", encoding="utf-8-sig") as source:
        rows = list(csv.DictReader(source))
    with db:
        for row in rows:
            record_id = row.get(key, "").strip()
            if record_id:
                db.execute("INSERT OR IGNORE INTO records VALUES (?, ?)", (record_id, json.dumps(row, sort_keys=True)))
    return len(rows)


def find_record(db: sqlite3.Connection, record_id: str) -> dict | None:
    row = db.execute("SELECT payload FROM records WHERE record_id = ?", (record_id,)).fetchone()
    return json.loads(row[0]) if row else None


def upsert(db: sqlite3.Connection, record_id: str, data: dict) -> None:
    db.execute("INSERT INTO records (record_id, payload) VALUES (?, ?) ON CONFLICT(record_id) DO UPDATE SET payload = excluded.payload", (record_id, json.dumps(data, sort_keys=True)))


def cached_ack(db: sqlite3.Connection, sha256: str) -> dict | None:
    row = db.execute("SELECT ack_json FROM processed_files WHERE sha256 = ?", (sha256,)).fetchone()
    return json.loads(row[0]) if row else None


def save_ack(db: sqlite3.Connection, sha256: str, filename: str, ack: dict) -> None:
    db.execute("INSERT INTO processed_files VALUES (?, ?, ?)", (sha256, filename, json.dumps(ack, sort_keys=True)))
