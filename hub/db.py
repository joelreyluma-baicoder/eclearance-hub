"""SQLite storage (R13): parameterized queries ONLY, never string-built SQL."""
import os
import sqlite3
from datetime import datetime

DB_PATH = os.environ.get("HUB_DB_PATH", "hub.db")
OFFICES = ("registrar", "library", "accounting")  # offices every student is checked against

SCHEMA = """
CREATE TABLE IF NOT EXISTS students (
    student_id     TEXT PRIMARY KEY,
    last_name      TEXT NOT NULL,
    first_name     TEXT NOT NULL,
    middle_initial TEXT,
    program_code   TEXT NOT NULL,
    year_level     INTEGER NOT NULL,
    email          TEXT NOT NULL,
    reg_status     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS clearance (
    student_id TEXT NOT NULL REFERENCES students(student_id),
    office     TEXT NOT NULL CHECK (office IN ('registrar','library','accounting')),
    status     TEXT NOT NULL CHECK (status IN ('CLEARED','HOLD')),
    reason     TEXT NOT NULL,
    updated_by TEXT NOT NULL DEFAULT 'system',
    updated_at TEXT NOT NULL,
    PRIMARY KEY (student_id, office)
);
"""


def get_connection(path=None):
    conn = sqlite3.connect(path or DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn):
    conn.executescript(SCHEMA)
    conn.commit()


def _now():
    return datetime.now().isoformat(timespec="seconds")


def upsert_students(conn, students):
    """students: list of dicts exactly as the Registrar API returns them."""
    conn.executemany(
        """INSERT INTO students
               (student_id, last_name, first_name, middle_initial, program_code,
                year_level, email, reg_status)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(student_id) DO UPDATE SET
               last_name=excluded.last_name, first_name=excluded.first_name,
               middle_initial=excluded.middle_initial, program_code=excluded.program_code,
               year_level=excluded.year_level, email=excluded.email,
               reg_status=excluded.reg_status""",
        [(s["student_id"], s["last_name"], s["first_name"], s.get("middle_initial", ""),
          s["program_code"], s["year_level"], s["email"], s["status"]) for s in students],
    )
    conn.commit()


def upsert_clearance(conn, rows):
    """rows: list of (student_id, office, status, reason)."""
    stamp = _now()
    conn.executemany(
        """INSERT INTO clearance (student_id, office, status, reason, updated_at)
           VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(student_id, office) DO UPDATE SET
               status=excluded.status, reason=excluded.reason,
               updated_by='system', updated_at=excluded.updated_at""",
        [(sid, office, status, reason, stamp) for sid, office, status, reason in rows],
    )
    conn.commit()


def get_student_status(conn, student_id):
    """Return {'student_id', 'overall', 'offices': [...]} or None if unknown student."""
    student = conn.execute(
        "SELECT student_id, last_name, first_name FROM students WHERE student_id = ?",
        (student_id,),
    ).fetchone()
    if student is None:
        return None
    rows = conn.execute(
        "SELECT office, status, reason, updated_at FROM clearance WHERE student_id = ? ORDER BY office",
        (student_id,),
    ).fetchall()
    offices = [dict(r) for r in rows]
    have = {o["office"] for o in offices}
    all_clear = have == set(OFFICES) and all(o["status"] == "CLEARED" for o in offices)
    return {"student_id": student["student_id"],
            "name": f"{student['first_name']} {student['last_name']}",
            "overall": "CLEARED" if all_clear else "HOLD",
            "offices": offices}