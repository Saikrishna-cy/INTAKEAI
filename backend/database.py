"""
SQLite-based storage for business configs and leads.
Zero external dependencies — runs locally out of the box.
"""
import sqlite3
import json
import datetime
from typing import Optional, List, Dict, Any
import os

DB_PATH = os.environ.get("DB_PATH", "greetly.db")


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS business_configs (
            business_id TEXT PRIMARY KEY,
            config_json TEXT NOT NULL,
            created_at TEXT DEFAULT (datetime('now')),
            updated_at TEXT DEFAULT (datetime('now'))
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS leads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            business_id TEXT NOT NULL,
            name TEXT,
            email TEXT,
            phone TEXT,
            intent TEXT,
            conversation_count INTEGER DEFAULT 1,
            created_at TEXT DEFAULT (datetime('now'))
        )
    """)
    conn.commit()
    conn.close()


class Database:
    def __init__(self):
        init_db()

    def save_config(self, business_id: str, config: dict) -> None:
        conn = get_conn()
        conn.execute("""
            INSERT INTO business_configs (business_id, config_json, updated_at)
            VALUES (?, ?, datetime('now'))
            ON CONFLICT(business_id) DO UPDATE SET
                config_json = excluded.config_json,
                updated_at = excluded.updated_at
        """, (business_id, json.dumps(config)))
        conn.commit()
        conn.close()

    def get_config(self, business_id: str) -> Optional[dict]:
        conn = get_conn()
        row = conn.execute(
            "SELECT config_json FROM business_configs WHERE business_id = ?",
            (business_id,)
        ).fetchone()
        conn.close()
        if row:
            return json.loads(row["config_json"])
        return None

    def save_lead(self, business_id: str, lead: dict) -> dict:
        conn = get_conn()
        cursor = conn.execute("""
            INSERT INTO leads (business_id, name, email, phone, intent)
            VALUES (?, ?, ?, ?, ?)
        """, (
            business_id,
            lead.get("name", ""),
            lead.get("email", ""),
            lead.get("phone", ""),
            lead.get("intent", ""),
        ))
        lead_id = cursor.lastrowid
        conn.commit()
        conn.close()
        return {
            "id": lead_id,
            "business_id": business_id,
            "created_at": datetime.datetime.now().isoformat(),
            **lead,
        }

    def get_leads(self, business_id: str) -> List[dict]:
        conn = get_conn()
        rows = conn.execute(
            "SELECT * FROM leads WHERE business_id = ? ORDER BY created_at DESC",
            (business_id,)
        ).fetchall()
        conn.close()
        return [dict(row) for row in rows]

    def delete_lead(self, lead_id: int) -> None:
        conn = get_conn()
        conn.execute("DELETE FROM leads WHERE id = ?", (lead_id,))
        conn.commit()
        conn.close()

    def get_stats(self, business_id: str) -> dict:
        conn = get_conn()
        total = conn.execute(
            "SELECT COUNT(*) as c FROM leads WHERE business_id = ?", (business_id,)
        ).fetchone()["c"]
        today = conn.execute(
            "SELECT COUNT(*) as c FROM leads WHERE business_id = ? AND date(created_at) = date('now')",
            (business_id,)
        ).fetchone()["c"]
        this_week = conn.execute(
            "SELECT COUNT(*) as c FROM leads WHERE business_id = ? AND created_at >= datetime('now', '-7 days')",
            (business_id,)
        ).fetchone()["c"]
        conn.close()
        return {"total": total, "today": today, "this_week": this_week}
