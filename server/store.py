"""Run storage in SQLite: one JSON document per run or suite, plus index columns."""
import json
import os
import sqlite3
import threading

from . import config

_DB = os.path.join(config.DATA_DIR, "optune.db")
_lock = threading.Lock()


def _conn():
    c = sqlite3.connect(_DB, timeout=30)
    c.execute("PRAGMA journal_mode=WAL")
    return c


def init():
    with _lock, _conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS docs (
            id TEXT PRIMARY KEY, kind TEXT, created TEXT, op_id TEXT, mode TEXT,
            status TEXT, speedup REAL, doc TEXT)""")


def save(doc):
    best = doc.get("best_speedup")
    with _lock, _conn() as c:
        c.execute("INSERT OR REPLACE INTO docs VALUES (?,?,?,?,?,?,?,?)",
                  (doc["id"], doc["kind"], doc["created_at"], (doc.get("operator") or {}).get("id"),
                   doc.get("mode"), doc.get("status"), best, json.dumps(doc)))


def get(doc_id):
    with _lock, _conn() as c:
        row = c.execute("SELECT doc FROM docs WHERE id=?", (doc_id,)).fetchone()
    return json.loads(row[0]) if row else None


def list_docs(kind=None, limit=500):
    q, args = "SELECT doc FROM docs", []
    if kind:
        q += " WHERE kind=?"
        args.append(kind)
    q += " ORDER BY created DESC LIMIT ?"
    args.append(limit)
    with _lock, _conn() as c:
        rows = c.execute(q, args).fetchall()
    return [json.loads(r[0]) for r in rows]


def delete(doc_id):
    with _lock, _conn() as c:
        c.execute("DELETE FROM docs WHERE id=?", (doc_id,))
