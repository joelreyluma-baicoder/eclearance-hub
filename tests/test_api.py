from hub import db, users


def test_health_ok_and_not_cached(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200 and r.headers["Cache-Control"] == "no-store"


def test_home_page_has_security_headers(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "default-src 'self'" in r.headers["Content-Security-Policy"]
    assert r.headers["X-Content-Type-Options"] == "nosniff"


# ---------- login ----------

def test_login_wrong_password_is_401(client):
    r = client.post("/api/v1/login", json={"username": "mark.student", "password": "wrong-password"})
    assert r.status_code == 401


def test_login_unknown_user_gives_same_message(client):
    a = client.post("/api/v1/login", json={"username": "nobody.here", "password": "wrong-password"})
    b = client.post("/api/v1/login", json={"username": "mark.student", "password": "wrong-password"})
    assert a.get_json() == b.get_json()


def test_login_bad_body_is_400(client):
    assert client.post("/api/v1/login", json={"username": "x"}).status_code == 400


def test_logout_invalidates_token(client):
    r = client.post("/api/v1/login", json={"username": "mark.student", "password": "test-password-1"})
    h = {"Authorization": "Bearer " + r.get_json()["token"]}
    assert client.get("/api/v1/me", headers=h).status_code == 200
    assert client.post("/api/v1/logout", headers=h).status_code == 204
    assert client.get("/api/v1/me", headers=h).status_code == 401


def test_expired_token_is_rejected(client, db_path, monkeypatch):
    monkeypatch.setattr(users, "TOKEN_TTL_MINUTES", -5)
    conn = db.get_connection(db_path)
    uid = conn.execute("SELECT id FROM users WHERE username = ?", ("mark.student",)).fetchone()["id"]
    token, _ = users.create_session(conn, uid)
    conn.close()
    assert client.get("/api/v1/me", headers={"Authorization": "Bearer " + token}).status_code == 401


# ---------- access control ----------

def test_no_token_is_401(client):
    assert client.get("/api/v1/clearance/2026-29417").status_code == 401


def test_malformed_auth_header_is_401(client):
    assert client.get("/api/v1/me", headers={"Authorization": "Bearer"}).status_code == 401


def test_student_reads_own_clearance(client, auth):
    r = client.get("/api/v1/clearance/2026-29417", headers=auth("mark.student"))
    assert r.status_code == 200 and r.get_json()["overall"] == "CLEARED"


def test_student_cannot_read_someone_elses_clearance(client, auth):
    assert client.get("/api/v1/clearance/2025-81367", headers=auth("mark.student")).status_code == 403


def test_loa_student_overall_is_hold(client, auth):
    r = client.get("/api/v1/clearance/2025-81367", headers=auth("ana.student"))
    assert r.get_json()["overall"] == "HOLD"


def test_bad_student_id_format_is_400(client, auth):
    assert client.get("/api/v1/clearance/2026-1234", headers=auth("library.staff")).status_code == 400


def test_unknown_student_is_404(client, auth):
    assert client.get("/api/v1/clearance/2099-00000", headers=auth("library.staff")).status_code == 404


def test_student_cannot_change_clearance(client, auth):
    r = client.post("/api/v1/clearance/2026-29417/library", headers=auth("mark.student"),
                    json={"status": "CLEARED", "reason": "self sign-off"})
    assert r.status_code == 403


def test_staff_cannot_change_another_office(client, auth):
    r = client.post("/api/v1/clearance/2026-29417/accounting", headers=auth("library.staff"),
                    json={"status": "CLEARED", "reason": "not my office"})
    assert r.status_code == 403


def test_signoff_body_is_validated(client, auth):
    r = client.post("/api/v1/clearance/2026-29417/library", headers=auth("library.staff"),
                    json={"status": "MAYBE", "reason": "x"})
    assert r.status_code == 400


def test_staff_cannot_read_audit_log(client, auth):
    assert client.get("/api/v1/audit", headers=auth("library.staff")).status_code == 403


def test_staff_holds_are_limited_to_their_office(client, auth):
    holds = client.get("/api/v1/holds", headers=auth("library.staff")).get_json()["holds"]
    assert holds and all(h["office"] == "library" for h in holds)


# ---------- sign-off, audit, slips (changes Mark, then restores him) ----------

def test_signoff_is_audited_and_hold_blocks_slip(client, auth):
    lib = auth("library.staff")
    url = "/api/v1/clearance/2026-29417/library"
    r = client.post(url, headers=lib, json={"status": "HOLD", "reason": "Overdue book at shelf check"})
    assert r.status_code == 200 and r.get_json()["old_status"] == "CLEARED"
    assert client.get("/api/v1/slip/2026-29417", headers=auth("mark.student")).status_code == 409
    assert client.post(url, headers=lib, json={"status": "CLEARED", "reason": "Book returned"}).status_code == 200
    entries = client.get("/api/v1/audit", headers=auth("hub.admin")).get_json()["entries"]
    assert len(entries) >= 2 and entries[0]["actor"] == "library.staff"


def test_cleared_student_gets_slip_and_staff_can_verify(client, auth):
    r = client.get("/api/v1/slip/2026-29417", headers=auth("mark.student"))
    assert r.status_code == 200
    v = client.post("/api/v1/slip/verify", headers=auth("library.staff"), json={"token": r.get_json()["token"]})
    assert v.get_json()["valid"] is True and v.get_json()["student_id"] == "2026-***17"


def test_forged_slip_is_rejected_by_verifier(client, auth):
    token = client.get("/api/v1/slip/2026-29417", headers=auth("mark.student")).get_json()["token"]
    v = client.post("/api/v1/slip/verify", headers=auth("library.staff"), json={"token": token + "x"})
    assert v.status_code == 400


def test_student_on_hold_cannot_get_slip(client, auth):
    assert client.get("/api/v1/slip/2025-81367", headers=auth("ana.student")).status_code == 409


def test_student_cannot_get_other_students_slip(client, auth):
    assert client.get("/api/v1/slip/2025-81367", headers=auth("mark.student")).status_code == 403


def test_student_cannot_verify_slips(client, auth):
    assert client.post("/api/v1/slip/verify", headers=auth("mark.student"), json={"token": "x"}).status_code == 403


# ---------- reports and deadline ----------

def test_staff_csv_report_only_has_own_office(client, auth):
    r = client.get("/api/v1/report?format=csv", headers=auth("library.staff"))
    assert r.status_code == 200 and r.mimetype == "text/csv"
    assert "accounting" not in r.get_data(as_text=True)


def test_report_format_allow_list(client, auth):
    assert client.get("/api/v1/report?format=pdf", headers=auth("hub.admin")).status_code == 400


def test_student_cannot_export_reports(client, auth):
    assert client.get("/api/v1/report?format=csv", headers=auth("mark.student")).status_code == 403


def test_deadline_rejects_too_many_days(client, auth):
    assert client.get("/api/v1/deadline?working_days=999", headers=auth("mark.student")).status_code == 400