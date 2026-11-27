"""SQLite storage (R13): parameterized queries ONLY, never string-built SQL."""
import os
import sqlite3
from datetime import datetime

DB_PATH = os.environ.get("HUB_DB_PATH", "hub.db")
OFFICES = ("registrar", "library", "accounting", "student_affairs")
STATUSES = ("CLEARED", "HOLD")

CLEARANCE_DDL = """
CREATE TABLE clearance (
    student_id TEXT NOT NULL REFERENCES students(student_id),
    office     TEXT NOT NULL CHECK (office IN ('registrar','library','accounting','student_affairs')),
    status     TEXT NOT NULL CHECK (status IN ('CLEARED','HOLD')),
    reason     TEXT NOT NULL,
    updated_by TEXT NOT NULL DEFAULT 'system',
    updated_at TEXT NOT NULL,
    PRIMARY KEY (student_id, office)
);
"""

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
""" + CLEARANCE_DDL.replace("CREATE TABLE clearance", "CREATE TABLE IF NOT EXISTS clearance") + """
CREATE TABLE IF NOT EXISTS audit_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    at          TEXT NOT NULL,
    actor       TEXT NOT NULL,
    actor_role  TEXT NOT NULL,
    student_id  TEXT NOT NULL,
    office      TEXT NOT NULL,
    old_status  TEXT,
    new_status  TEXT NOT NULL,
    reason      TEXT NOT NULL
);
"""


def get_connection(path=None):
    conn = sqlite3.connect(path or DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _migrate_clearance(conn):
    """Old databases only allow 3 offices. SQLite can't edit a CHECK, so rebuild the table."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='clearance'"
    ).fetchone()
    if row and "student_affairs" not in row["sql"]:
        conn.executescript(
            "ALTER TABLE clearance RENAME TO clearance_old;"
            + CLEARANCE_DDL
            + "INSERT INTO clearance SELECT * FROM clearance_old;"
            "DROP TABLE clearance_old;"
        )


def seed_student_affairs(conn):
    """Every student gets a Student Affairs row. Default CLEARED until staff record something."""
    conn.execute(
        "INSERT OR IGNORE INTO clearance (student_id, office, status, reason, updated_at) "
        "SELECT student_id, 'student_affairs', 'CLEARED', 'No Student Affairs record', ? FROM students",
        (_now(),),
    )
    conn.commit()


def init_db(conn):
    conn.executescript(SCHEMA)
    _migrate_clearance(conn)
    seed_student_affairs(conn)
    conn.commit()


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
    seed_student_affairs(conn)


def upsert_clearance(conn, rows):
    """rows: list of (student_id, office, status, reason). Used by the importer."""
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


def student_exists(conn, student_id):
    return conn.execute(
        "SELECT 1 FROM students WHERE student_id = ?", (student_id,)
    ).fetchone() is not None


def set_clearance(conn, student_id, office, status, reason, actor, actor_role):
    """Staff/admin change one office's status. The change and its audit entry are saved
    together or not at all. Returns the old status (or None)."""
    if office not in OFFICES or status not in STATUSES:
        raise ValueError("bad office or status")
    stamp = _now()
    with conn:  # one transaction: commits on success, rolls back on error
        old = conn.execute(
            "SELECT status FROM clearance WHERE student_id = ? AND office = ?",
            (student_id, office),
        ).fetchone()
        conn.execute(
            """INSERT INTO clearance (student_id, office, status, reason, updated_by, updated_at)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(student_id, office) DO UPDATE SET
                   status=excluded.status, reason=excluded.reason,
                   updated_by=excluded.updated_by, updated_at=excluded.updated_at""",
            (student_id, office, status, reason, actor, stamp),
        )
        conn.execute(
            """INSERT INTO audit_log
                   (at, actor, actor_role, student_id, office, old_status, new_status, reason)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (stamp, actor, actor_role, student_id, office,
             old["status"] if old else None, status, reason),
        )
    return old["status"] if old else None


def list_holds(conn, office=None):
    sql = ("SELECT c.student_id, s.last_name, s.first_name, c.office, c.reason, c.updated_at "
           "FROM clearance c JOIN students s ON s.student_id = c.student_id "
           "WHERE c.status = 'HOLD'")
    params = ()
    if office:
        sql += " AND c.office = ?"
        params = (office,)
    sql += " ORDER BY c.office, s.last_name"
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def get_audit(conn, limit=100):
    rows = conn.execute(
        "SELECT id, at, actor, actor_role, student_id, office, old_status, new_status, reason "
        "FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    return [dict(r) for r in rows]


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