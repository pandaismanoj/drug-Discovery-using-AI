"""SQLite-backed shared state and append-only event log."""
from __future__ import annotations

import json
import os
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS molecules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    smiles TEXT NOT NULL,
    stage TEXT NOT NULL,
    score REAL,
    status TEXT NOT NULL,
    provenance TEXT,
    approved_by TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    agent TEXT,
    tool TEXT,
    args TEXT,
    result TEXT,
    created_at TEXT NOT NULL
);
"""


class Store:
    def __init__(self, path: str = "runs/agent_state.sqlite"):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.path = path
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def add_molecule(self, smiles: str, stage: str, status: str, score: float | None = None,
                     provenance: str = "", approved_by: str | None = None) -> int:
        cur = self.conn.execute(
            "INSERT INTO molecules (smiles, stage, score, status, provenance, approved_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (smiles, stage, score, status, provenance, approved_by, time.strftime("%Y-%m-%dT%H:%M:%S")),
        )
        self.conn.commit()
        return cur.lastrowid

    def list_molecules(self, status: str | None = None) -> list[dict]:
        if status:
            rows = self.conn.execute("SELECT * FROM molecules WHERE status = ? ORDER BY id", (status,))
        else:
            rows = self.conn.execute("SELECT * FROM molecules ORDER BY id")
        return [dict(row) for row in rows]

    def log_event(self, run_id: str, agent: str, tool: str, args: dict, result: dict) -> None:
        self.conn.execute(
            "INSERT INTO events (run_id, agent, tool, args, result, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (run_id, agent, tool, json.dumps(args), json.dumps(result)[:4000],
             time.strftime("%Y-%m-%dT%H:%M:%S")),
        )
        self.conn.commit()

    def events(self, run_id: str) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM events WHERE run_id = ? ORDER BY id", (run_id,))
        return [dict(row) for row in rows]

    def close(self) -> None:
        self.conn.close()
