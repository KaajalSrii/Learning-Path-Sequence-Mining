"""SQLite access (parameterised queries only) and ordered SQL migrations."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from flask import current_app, g

MIGRATIONS = Path(__file__).parent / "migrations"


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        con = sqlite3.connect(current_app.config["DATABASE"], timeout=10)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        g.db = con
    return g.db


def close_db(_exc=None):
    con = g.pop("db", None)
    if con is not None:
        con.close()


def query(sql, args=(), one=False):
    cur = get_db().execute(sql, args)
    rows = cur.fetchall()
    cur.close()
    return (rows[0] if rows else None) if one else rows


def execute(sql, args=()):
    con = get_db()
    cur = con.execute(sql, args)
    con.commit()
    last = cur.lastrowid
    cur.close()
    return last


def migrate(db_path: str) -> list[str]:
    """Apply any not-yet-applied migrations in order. Safe to run repeatedly."""
    con = sqlite3.connect(db_path)
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT DEFAULT (datetime('now')))")
    done = {r[0] for r in con.execute("SELECT version FROM schema_migrations")}
    applied = []
    for f in sorted(MIGRATIONS.glob("*.sql")):
        if f.name in done:
            continue
        con.executescript(f.read_text(encoding="utf-8"))
        con.execute("INSERT INTO schema_migrations(version) VALUES (?)", (f.name,))
        con.commit()
        applied.append(f.name)
    con.close()
    return applied
