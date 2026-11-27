"""Users and login sessions (R12). Every query is parameterized (R13)."""
import re
from datetime import datetime, timedelta, timezone

from hub import security

ROLES = ("student", "staff", "admin")
OFFICES = ("registrar", "library", "accounting", "student_affairs")
TOKEN_TTL_MINUTES = 60
USERNAME_RE = re.compile(r"^[a-z0-9._-]{3,32}$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('student','staff','admin')),
    student_id    TEXT REFERENCES students(student_id),
    office        TEXT CHECK (office IN ('registrar','library','accounting','student_affairs')),
    created_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
"""


def _now():
    return datetime.now(timezone.utc)


def init_users(conn):
    conn.executescript(SCHEMA)
    conn.commit()


def create_user(conn, username, password, role, student_id=None, office=None):
    """Create a user. Raises ValueError with a clear message on bad input."""
    if not USERNAME_RE.fullmatch(username or ""):
        raise ValueError("username must be 3-32 chars: lowercase letters, digits, . _ -")
    if len(password or "") < 10:
        raise ValueError("password must be at least 10 characters")
    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}")
    if role == "student" and not student_id:
        raise ValueError("a student user needs --student-id")
    if role == "staff" and office not in OFFICES:
        raise ValueError(f"a staff user needs --office, one of {OFFICES}")
    conn.execute(
        "INSERT INTO users (username, password_hash, role, student_id, office, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (username, security.hash_password(password), role, student_id, office,
         _now().isoformat(timespec="seconds")),
    )
    conn.commit()


def authenticate(conn, username, password):
    """Return the user row if the credentials are right, else None."""
    row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    if row is None:
        security.burn_time()
        return None
    return row if security.verify_password(password, row["password_hash"]) else None


def create_session(conn, user_id):
    """Return (token, expires_at). Only the token's SHA-256 is stored."""
    token = security.new_token()
    now = _now()
    expires = now + timedelta(minutes=TOKEN_TTL_MINUTES)
    conn.execute(
        "INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (security.token_fingerprint(token), user_id,
         now.isoformat(timespec="seconds"), expires.isoformat(timespec="seconds")),
    )
    conn.commit()
    return token, expires.isoformat(timespec="seconds")


def user_for_token(conn, token):
    """Return the user row for a valid, unexpired token, else None."""
    row = conn.execute(
        "SELECT u.*, s.expires_at AS session_expires FROM sessions s "
        "JOIN users u ON u.id = s.user_id WHERE s.token_hash = ?",
        (security.token_fingerprint(token),),
    ).fetchone()
    if row is None:
        return None
    if datetime.fromisoformat(row["session_expires"]) <= _now():
        return None
    return row


def delete_session(conn, token):
    conn.execute("DELETE FROM sessions WHERE token_hash = ?", (security.token_fingerprint(token),))
    conn.commit()