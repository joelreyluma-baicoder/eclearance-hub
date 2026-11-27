"""Registrar API client (R5): paging, retries, and error handling."""
import logging
import os
import re
import time

import requests
from dotenv import load_dotenv

load_dotenv()

log = logging.getLogger("registrar_client")

BASE_URL = os.environ.get("REGISTRAR_BASE_URL", "http://127.0.0.1:8001/api/v1")
API_KEY = os.environ.get("REGISTRAR_API_KEY")
TIMEOUT = 5        # seconds to wait for a response
MAX_RETRIES = 4    # attempts for 503s and network problems
STUDENT_ID_RE = re.compile(r"^\d{4}-\d{5}$")


class RegistrarError(Exception):
    """Any problem talking to the Registrar API."""


class RegistrarAuthError(RegistrarError):
    """401: missing or invalid API key."""


class RegistrarBadRequest(RegistrarError):
    """400: we sent a bad request (a bug on our side)."""


def _get(path, params=None):
    """GET with timeout, retries on 503/network errors, and safe JSON parsing."""
    if not API_KEY:
        raise RegistrarAuthError("REGISTRAR_API_KEY is not set in .env")

    url = f"{BASE_URL}{path}"
    last_problem = "unknown"

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = requests.get(
                url, params=params,
                headers={"X-API-Key": API_KEY}, timeout=TIMEOUT,
            )
        except (requests.Timeout, requests.ConnectionError) as exc:
            last_problem = f"network problem ({exc.__class__.__name__})"
            log.warning("Attempt %d/%d: %s", attempt, MAX_RETRIES, last_problem)
            time.sleep(attempt)  # simple backoff: 1s, 2s, 3s...
            continue

        if resp.status_code == 503:
            try:
                wait = float(resp.headers.get("Retry-After", 2))
            except ValueError:
                wait = 2
            last_problem = "Registrar busy (503)"
            log.warning("Attempt %d/%d: 503, retrying in %.0fs", attempt, MAX_RETRIES, wait)
            time.sleep(wait)
            continue

        if resp.status_code == 401:
            raise RegistrarAuthError("Registrar rejected the API key (401)")
        if resp.status_code == 400:
            raise RegistrarBadRequest(f"Registrar says bad request (400): {resp.text[:200]}")
        if resp.status_code == 404:
            return None  # caller decides what "not found" means
        if resp.status_code != 200:
            raise RegistrarError(f"Unexpected status {resp.status_code}")

        try:
            return resp.json()
        except ValueError:
            raise RegistrarError("Registrar returned invalid JSON")

    raise RegistrarError(f"Gave up after {MAX_RETRIES} attempts: {last_problem}")


def get_student(student_id):
    """Return one student dict, or None if the Registrar doesn't know them."""
    if not STUDENT_ID_RE.fullmatch(student_id or ""):
        raise ValueError(f"Invalid student ID format: {student_id!r}")
    return _get(f"/students/{student_id}")


def get_all_students(size=20):
    """Walk every page and return the full list of students."""
    students, page = [], 1
    while True:
        payload = _get("/students", {"page": page, "size": size})
        if not payload or not isinstance(payload.get("data"), list):
            raise RegistrarError("Unexpected response shape from /students")
        students.extend(payload["data"])
        if not payload.get("has_next"):
            return students
        page += 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    everyone = get_all_students()
    print(f"Fetched {len(everyone)} students")
    print("Lookup 2023-59928 ->", get_student("2023-59928")["last_name"])
    print("Lookup 2020-00000 ->", get_student("2020-00000"))
    # Many quick calls, so we hit the mock's deliberate 503 and watch the retry work
    for _ in range(12):
        get_student("2023-59928")
    print("Done: no crash even with 503s")