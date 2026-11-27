import os

# Test keys, set BEFORE the hub modules are used. Your real .env is never read for these.
os.environ["HUB_HMAC_KEY"] = "t" * 64
os.environ["MANIFEST_HMAC_KEY"] = "test-manifest-key"
os.environ["REGISTRAR_API_KEY"] = "test-key"

import pytest

from hub import db, users
from hub.app import create_app
from tests.helpers import STUDENTS

PASSWORD = "test-password-1"


@pytest.fixture(scope="session")
def db_path(tmp_path_factory):
    path = str(tmp_path_factory.mktemp("hub") / "test.db")
    conn = db.get_connection(path)
    db.init_db(conn)
    users.init_users(conn)
    db.upsert_students(conn, STUDENTS)
    db.upsert_clearance(conn, [
        ("2026-29417", "registrar", "CLEARED", "Enrolled"),
        ("2026-29417", "library", "CLEARED", "No fines"),
        ("2026-29417", "accounting", "CLEARED", "Fully paid"),
        ("2025-81367", "registrar", "HOLD", "Registrar status is LOA"),
        ("2025-81367", "library", "HOLD", "1 unreturned book(s)"),
        ("2025-81367", "accounting", "CLEARED", "Fully paid"),
    ])
    users.create_user(conn, "mark.student", PASSWORD, "student", student_id="2026-29417")
    users.create_user(conn, "ana.student", PASSWORD, "student", student_id="2025-81367")
    users.create_user(conn, "library.staff", PASSWORD, "staff", office="library")
    users.create_user(conn, "sa.staff", PASSWORD, "staff", office="student_affairs")
    users.create_user(conn, "hub.admin", PASSWORD, "admin")
    conn.close()
    return path


@pytest.fixture(scope="session")
def client(db_path):
    return create_app(db_path).test_client()


@pytest.fixture(scope="session")
def tokens(client):
    out = {}
    for name in ("mark.student", "ana.student", "library.staff", "sa.staff", "hub.admin"):
        r = client.post("/api/v1/login", json={"username": name, "password": PASSWORD})
        assert r.status_code == 200
        out[name] = r.get_json()["token"]
    return out


@pytest.fixture(scope="session")
def auth(tokens):
    return lambda who: {"Authorization": "Bearer " + tokens[who]}