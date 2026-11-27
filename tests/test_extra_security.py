"""R17 extra security tests: SQL injection and masked reports."""
import pytest

from hub import app as appmod
from hub import db, users

PASSWORD = "correct-horse-9"
STUDENT = {"student_id": "2026-29417", "last_name": "Navarro", "first_name": "Mark",
           "middle_initial": "D", "program_code": "IT", "year_level": 1,
           "email": "mark.navarro@dnsc.edu.ph", "status": "ENROLLED"}


@pytest.fixture()
def client(tmp_path):
    path = str(tmp_path / "extra.db")
    conn = db.get_connection(path)
    db.init_db(conn)
    db.upsert_students(conn, [STUDENT])
    users.init_users(conn)
    users.create_user(conn, "mark.student", PASSWORD, "student", student_id="2026-29417")
    users.create_user(conn, "library.staff", PASSWORD, "staff", office="library")
    users.create_user(conn, "hub.admin", PASSWORD, "admin")
    db.set_clearance(conn, "2026-29417", "library", "HOLD", "Overdue book", "library.staff", "staff")
    conn.close()
    return appmod.create_app(path).test_client()


def login(client, username, password=PASSWORD):
    return client.post("/api/v1/login", json={"username": username, "password": password})


def auth(client, username):
    return {"Authorization": "Bearer " + login(client, username).json["token"]}


@pytest.mark.parametrize("payload", ["' OR '1'='1", "admin'--", "x' OR 1=1 --", "' UNION SELECT * FROM users --"])
def test_sql_injection_in_login_username_fails(client, payload):
    assert login(client, payload, "whatever-pass").status_code == 401
    assert login(client, "mark.student", payload).status_code == 401


def test_sql_injection_cannot_drop_tables(client):
    login(client, "x'; DROP TABLE users; --", "whatever-pass")
    assert login(client, "mark.student").status_code == 200  # users table still exists and works


def test_sql_injection_in_url_path_is_rejected_by_allow_list(client):
    r = client.get("/api/v1/clearance/2026-29417' OR '1'='1", headers=auth(client, "hub.admin"))
    assert r.status_code in (400, 404)


def test_sql_injection_in_query_parameter_is_rejected(client):
    r = client.get("/api/v1/holds?office=' OR '1'='1", headers=auth(client, "hub.admin"))
    assert r.status_code == 400


def test_report_ids_are_masked_when_requested(client):
    h = auth(client, "library.staff")
    plain = client.get("/api/v1/report?format=csv", headers=h).get_data(as_text=True)
    masked = client.get("/api/v1/report?format=csv&masked=1", headers=h).get_data(as_text=True)
    assert "2026-29417" in plain
    assert "2026-29417" not in masked and "2026-***17" in masked


def test_report_masked_flag_is_allow_listed(client):
    r = client.get("/api/v1/report?masked=yes", headers=auth(client, "library.staff"))
    assert r.status_code == 400