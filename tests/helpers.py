import hashlib
import hmac
import json
import os

MANIFEST_KEY = "test-manifest-key"

STUDENTS = [
    {"student_id": "2026-29417", "last_name": "Navarro", "first_name": "Mark",
     "middle_initial": "", "program_code": "IT", "year_level": 3,
     "email": "mark@dnsc.edu.ph", "status": "ENROLLED"},
    {"student_id": "2025-81367", "last_name": "Morales", "first_name": "Ana",
     "middle_initial": "", "program_code": "IS", "year_level": 2,
     "email": "ana@dnsc.edu.ph", "status": "LOA"},
]
MASTER = {s["student_id"]: s for s in STUDENTS}

CSV_HEADER = "StudentNo,Name,Term,Assessed,Paid,Balance,LastPaymentDate"


def make_manifest(path, key=MANIFEST_KEY, nonce="nonce-1"):
    """Write a correctly signed <path>.manifest.json for the file at path."""
    with open(path, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    m = {"file": os.path.basename(path), "source": "test", "sha256": digest,
         "record_count": 1, "created_at": "2026-11-27T00:00:00", "nonce": nonce}
    body = json.dumps(m, sort_keys=True, separators=(",", ":")).encode()
    m["signature"] = hmac.new(key.encode(), body, hashlib.sha256).hexdigest()
    with open(path + ".manifest.json", "w", encoding="utf-8") as f:
        json.dump(m, f)


def write_csv(tmp_path, rows, name="acc.csv"):
    path = tmp_path / name
    path.write_text(CSV_HEADER + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
    return str(path)