"""R9 / R11: map the Library XML and Accounting CSV into one common schema.

Every record is validated against allow-lists. Bad records are never dropped
silently: they go to the reject log with every reason found.
"""
import csv
import os
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

from defusedxml import ElementTree as ET  # safe XML parsing (blocks entity attacks)

MAX_FILE_BYTES = 5 * 1024 * 1024  # refuse suspiciously large files

STUDENT_ID_RE = re.compile(r"^\d{4}-\d{5}$")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._+-]+@dnsc\.edu\.ph$")
NAME_RE = re.compile(r"^([A-Za-z][A-Za-z' .-]*?),\s*([A-Za-z][A-Za-z' .-]*?)(?:\s+([A-Za-z])\.)?$")

# Library program code -> Registrar program code (lookup rule)
PROGRAM_LOOKUP = {"BSA": "AGRI", "BSED-MATH": "EDMATH", "BSCRIM": "CRIM",
                  "BSIT": "IT", "BSIS": "IS"}


class FileRejected(Exception):
    """The whole file is unusable (missing, too big, or not parseable)."""


# ---------- small validators: each returns (value, error_or_None) ----------

def parse_name(raw):
    """'MORALES, Rhea B.' -> ('Morales', 'Rhea', 'B')"""
    m = NAME_RE.match((raw or "").strip())
    if not m:
        return None, f"name not in 'LAST, First M.' format: {raw!r}"
    last, first, mi = m.groups()
    return (last.title(), first.strip(), (mi or "").upper()), None


def parse_student_id(raw, master):
    sid = (raw or "").strip()
    if not STUDENT_ID_RE.fullmatch(sid):
        return None, f"invalid student number format: {sid!r}"
    if sid not in master:
        return sid, "student not in Registrar masterlist"
    return sid, None


def parse_date(raw, fmt, allow_empty=False):
    raw = (raw or "").strip()
    if not raw:
        return (None, None) if allow_empty else (None, "date is empty")
    try:
        return datetime.strptime(raw, fmt).date().isoformat(), None
    except ValueError:
        return None, f"invalid date: {raw!r}"


def parse_money(raw, field):
    cleaned = (raw or "").strip().replace(",", "")
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        return None, f"{field} is not a number: {raw!r}"
    if value < 0:
        return None, f"{field} is negative: {raw!r}"
    return value, None


def parse_count(raw, field, low=0, high=1000):
    try:
        n = int((raw or "").strip())
    except ValueError:
        return None, f"{field} is not a whole number: {raw!r}"
    if not low <= n <= high:
        return None, f"{field} out of range: {n}"
    return n, None


def _check_file(path):
    if not os.path.isfile(path):
        raise FileRejected(f"file not found: {path}")
    if os.path.getsize(path) > MAX_FILE_BYTES:
        raise FileRejected(f"file too large: {path}")


# ---------- importers ----------

def import_library(path, master):
    """Return (accepted, rejected). master = {student_id: registrar_student}."""
    _check_file(path)
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, ValueError) as exc:
        raise FileRejected(f"library XML is not well-formed: {exc}")

    accepted, rejected, seen = [], [], set()
    for node in root.findall("borrower"):
        card = node.get("card", "?")
        get = lambda tag: (node.findtext(tag) or "")
        errors = []

        name, e = parse_name(get("name"));                         errors += [e] if e else []
        sid, e = parse_student_id(get("studentNo"), master);       errors += [e] if e else []
        prog_raw = get("program").strip()
        program = PROGRAM_LOOKUP.get(prog_raw)
        if program is None:
            errors.append(f"unknown program code: {prog_raw!r}")
        year, e = parse_count(get("yearLevel"), "yearLevel", 1, 6); errors += [e] if e else []
        email = get("email").strip()
        if not EMAIL_RE.fullmatch(email):
            errors.append("email is not a valid @dnsc.edu.ph address")
        borrowed, e = parse_date(get("lastBorrowed"), "%m/%d/%Y"); errors += [e] if e else []
        books, e = parse_count(get("unreturnedBooks"), "unreturnedBooks"); errors += [e] if e else []
        fines, e = parse_money(get("unpaidFines"), "unpaidFines"); errors += [e] if e else []
        if sid and sid in seen:
            errors.append("duplicate record for this student (first record kept)")

        if errors:
            rejected.append({"source": "library", "record": card,
                             "student_id": sid or get("studentNo").strip(), "reasons": errors})
            continue
        seen.add(sid)
        accepted.append({
            "student_id": sid, "office": "library",
            "last_name": name[0], "first_name": name[1], "middle_initial": name[2],
            "program_code": program, "year_level": year, "email": email,
            "last_borrowed": borrowed, "unreturned_books": books, "unpaid_fines": fines,
        })
    return accepted, rejected


def import_accounting(path, master):
    """Return (accepted, rejected) for the Accounting CSV."""
    _check_file(path)
    accepted, rejected, seen = [], [], set()
    try:
        with open(path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            needed = {"StudentNo", "Name", "Term", "Assessed", "Paid", "Balance", "LastPaymentDate"}
            if not reader.fieldnames or not needed <= set(reader.fieldnames):
                raise FileRejected("accounting CSV is missing required columns")
            rows = list(enumerate(reader, start=2))  # row 2 = first data row
    except UnicodeDecodeError:
        raise FileRejected("accounting CSV is not valid UTF-8")

    for row_no, row in rows:
        errors = []
        sid, e = parse_student_id(row.get("StudentNo"), master); errors += [e] if e else []
        name, e = parse_name(row.get("Name"));                   errors += [e] if e else []
        term = (row.get("Term") or "").strip()
        if not re.fullmatch(r"[12]S \d{4}-\d{4}", term):
            errors.append(f"invalid term: {term!r}")
        assessed, e = parse_money(row.get("Assessed"), "Assessed"); errors += [e] if e else []
        paid, e = parse_money(row.get("Paid"), "Paid");             errors += [e] if e else []
        balance, e = parse_money(row.get("Balance"), "Balance");    errors += [e] if e else []
        last_paid, e = parse_date(row.get("LastPaymentDate"), "%Y-%m-%d", allow_empty=True)
        errors += [e] if e else []
        if None not in (assessed, paid, balance) and assessed - paid != balance:
            errors.append("Assessed - Paid does not equal Balance")
        if sid and sid in seen:
            errors.append("duplicate record for this student (first record kept)")

        if errors:
            rejected.append({"source": "accounting", "record": f"row {row_no}",
                             "student_id": sid or (row.get("StudentNo") or "").strip(), "reasons": errors})
            continue
        seen.add(sid)
        accepted.append({"student_id": sid, "office": "accounting", "term": term,
                         "assessed": assessed, "paid": paid, "balance": balance,
                         "last_payment_date": last_paid})
    return accepted, rejected


def write_reject_log(rejected, path):
    """Append rejects to a CSV: nothing is ever dropped silently."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    new = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["logged_at", "source", "record", "student_id", "reasons"])
        stamp = datetime.now().isoformat(timespec="seconds")
        for r in rejected:
            w.writerow([stamp, r["source"], r["record"], r["student_id"], " | ".join(r["reasons"])])