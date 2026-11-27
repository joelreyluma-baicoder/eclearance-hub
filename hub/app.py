"""The Hub REST API (R7, R12). Run from the project root:  python -m hub.app"""
import logging
import re
from functools import wraps

from flask import Flask, Response, g, jsonify, request
from werkzeug.exceptions import HTTPException

from datetime import date

from hub import deadline

from hub import db, reports, slips, users

log = logging.getLogger("hub")
STUDENT_ID_RE = re.compile(r"^\d{4}-\d{5}$")


def create_app(db_path=None):
    app = Flask(__name__)
    app.config["DB_PATH"] = db_path or db.DB_PATH

    # ---------- helpers ----------

    def get_db():
        if "db" not in g:
            g.db = db.get_connection(app.config["DB_PATH"])
            users.init_users(g.db)
        return g.db

    @app.teardown_appcontext
    def close_db(_exc):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    def error(status, message):
        return jsonify({"error": message}), status

    def require_auth(*allowed_roles):
        """401 if not logged in, 403 if the role is not allowed."""
        def decorator(view):
            @wraps(view)
            def wrapper(*args, **kwargs):
                header = request.headers.get("Authorization", "")
                if not header.startswith("Bearer ") or len(header) < 8:
                    return error(401, "login required")
                user = users.user_for_token(get_db(), header[7:])
                if user is None:
                    return error(401, "invalid or expired token")
                if allowed_roles and user["role"] not in allowed_roles:
                    return error(403, "your role is not allowed to do this")
                g.user = user
                g.token = header[7:]
                return view(*args, **kwargs)
            return wrapper
        return decorator

    # ---------- endpoints ----------

    @app.get("/api/v1/health")
    def health():
        return jsonify({"status": "ok"})

    @app.post("/api/v1/login")
    def login():
        body = request.get_json(silent=True)
        if (not isinstance(body, dict)
                or not isinstance(body.get("username"), str)
                or not isinstance(body.get("password"), str)
                or not 1 <= len(body["username"]) <= 64
                or not 1 <= len(body["password"]) <= 200):
            return error(400, "send JSON: {\"username\": \"...\", \"password\": \"...\"}")
        conn = get_db()
        user = users.authenticate(conn, body["username"], body["password"])
        if user is None:
            return error(401, "invalid credentials")  # same message for wrong user or password
        token, expires = users.create_session(conn, user["id"])
        return jsonify({"token": token, "expires_at": expires, "role": user["role"]})

    @app.post("/api/v1/logout")
    @require_auth()
    def logout():
        users.delete_session(get_db(), g.token)
        return "", 204

    @app.get("/api/v1/me")
    @require_auth()
    def me():
        u = g.user
        return jsonify({"username": u["username"], "role": u["role"],
                        "student_id": u["student_id"], "office": u["office"]})

    @app.get("/api/v1/clearance/<student_id>")
    @require_auth("student", "staff", "admin")
    def clearance(student_id):
        if not STUDENT_ID_RE.fullmatch(student_id):
            return error(400, "student_id must look like 2026-12345")
        # Broken-access-control guard: a student may only read their OWN record
        if g.user["role"] == "student" and g.user["student_id"] != student_id:
            return error(403, "you may only view your own clearance")
        result = db.get_student_status(get_db(), student_id)
        if result is None:
            return error(404, "student not found")
        return jsonify(result)


    @app.post("/api/v1/clearance/<student_id>/<office>")
    @require_auth("staff", "admin")
    def set_office_status(student_id, office):
        if not STUDENT_ID_RE.fullmatch(student_id):
            return error(400, "student_id must look like 2026-12345")
        if office not in db.OFFICES:
            return error(400, f"office must be one of {db.OFFICES}")
        # Broken-access-control guard: staff may only change THEIR OWN office
        if g.user["role"] == "staff" and g.user["office"] != office:
            return error(403, "you may only change your own office")
        body = request.get_json(silent=True)
        if (not isinstance(body, dict)
                or body.get("status") not in db.STATUSES
                or not isinstance(body.get("reason"), str)
                or not 3 <= len(body["reason"].strip()) <= 200):
            return error(400, 'send JSON: {"status": "CLEARED" or "HOLD", "reason": "3-200 characters"}')
        conn = get_db()
        if not db.student_exists(conn, student_id):
            return error(404, "student not found")
        old = db.set_clearance(conn, student_id, office, body["status"],
                               body["reason"].strip(), g.user["username"], g.user["role"])
        log.info("%s set %s/%s to %s", g.user["username"], student_id, office, body["status"])
        return jsonify({"student_id": student_id, "office": office,
                        "old_status": old, "new_status": body["status"]})

    @app.get("/api/v1/holds")
    @require_auth("staff", "admin")
    def holds():
        office = request.args.get("office")
        if g.user["role"] == "staff":
            office = g.user["office"]  # staff only ever see their own office
        if office is not None and office not in db.OFFICES:
            return error(400, f"office must be one of {db.OFFICES}")
        return jsonify({"office": office, "holds": db.list_holds(get_db(), office)})

    @app.get("/api/v1/audit")
    @require_auth("admin")
    def audit():
        try:
            limit = int(request.args.get("limit", 100))
        except ValueError:
            return error(400, "limit must be a whole number")
        if not 1 <= limit <= 500:
            return error(400, "limit must be between 1 and 500")
        return jsonify({"entries": db.get_audit(get_db(), limit)})

    @app.get("/api/v1/deadline")
    @require_auth()
    def clearance_deadline():
        try:
            days = int(request.args.get("working_days", 5))
            start_raw = request.args.get("start")
            start = date.fromisoformat(start_raw) if start_raw else date.today()
            result = deadline.add_working_days(start, days)
        except ValueError:
            return error(400, "working_days must be 1-60 and start must look like 2026-12-01")
        return jsonify({"start": start.isoformat(), "working_days": days,
                        "deadline": result.isoformat()})

    @app.get("/api/v1/report")
    @require_auth("staff", "admin")
    def report():
        fmt = request.args.get("format", "json")
        if fmt not in reports.FORMATS:
            return error(400, f"format must be one of {reports.FORMATS}")
        office = request.args.get("office")
        if g.user["role"] == "staff":
            office = g.user["office"]  # staff only ever export their own office
        if office is not None and office not in db.OFFICES:
            return error(400, f"office must be one of {db.OFFICES}")
        masked = request.args.get("masked", "0")
        if masked not in ("0", "1"):
            return error(400, "masked must be 0 or 1")
        rows = db.list_holds(get_db(), office)
        if masked == "1":  # R16: posted reports show masked student IDs
            rows = [{**h, "student_id": slips.mask_id(h["student_id"])} for h in rows]
        body, mimetype = reports.render(fmt, rows)
        log.info("%s exported %s report (%s)", g.user["username"], office or "all", fmt)
        return Response(body, mimetype=mimetype, headers={
            "Content-Disposition": f"attachment; filename=holds.{fmt}"})

    @app.get("/api/v1/slip/<student_id>")
    @require_auth("student", "staff", "admin")
    def issue_slip(student_id):
        if not STUDENT_ID_RE.fullmatch(student_id):
            return error(400, "student_id must look like 2026-12345")
        if g.user["role"] == "student" and g.user["student_id"] != student_id:
            return error(403, "you may only get your own slip")
        result = db.get_student_status(get_db(), student_id)
        if result is None:
            return error(404, "student not found")
        if result["overall"] != "CLEARED":
            return error(409, "a slip can only be issued when every office is CLEARED")
        token, payload = slips.issue(student_id)
        log.info("%s issued a slip for %s", g.user["username"], student_id)
        if request.args.get("format") == "png":
            return Response(slips.qr_png(token), mimetype="image/png")
        return jsonify({"student_id": student_id, "token": token,
                        "expires_at": payload["exp"]})

    @app.post("/api/v1/slip/verify")
    @require_auth("staff", "admin")
    def verify_slip():
        body = request.get_json(silent=True)
        if (not isinstance(body, dict) or not isinstance(body.get("token"), str)
                or not 1 <= len(body["token"]) <= 1000):
            return error(400, 'send JSON: {"token": "..."}')
        try:
            payload = slips.verify(body["token"])
        except slips.SlipError as exc:
            return error(400, str(exc))
        # The slip is only as good as the student's status RIGHT NOW
        result = db.get_student_status(get_db(), payload["sid"])
        if result is None or result["overall"] != "CLEARED":
            return jsonify({"valid": False, "reason": "student is no longer fully cleared"})
        return jsonify({"valid": True, "student": result["name"],
                        "student_id": slips.mask_id(payload["sid"])})

    @app.get("/sw.js")
    def service_worker():
        resp = app.send_static_file("sw.js")
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    @app.after_request
    def security_headers(resp):
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' blob:; object-src 'none'; "
            "base-uri 'none'; frame-ancestors 'none'")
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    # ---------- safe error handling ----------

    @app.errorhandler(HTTPException)
    def http_error(exc):
        return error(exc.code, exc.name.lower())

    @app.errorhandler(Exception)
    def unexpected(exc):
        log.exception("Unhandled error")          # details go to the log...
        return error(500, "internal server error")  # ...users get a minimal message

    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    create_app().run(host="127.0.0.1", port=5000, debug=False)