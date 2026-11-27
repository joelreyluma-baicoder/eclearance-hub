"""R1/R2/R14: process the drop folder.
verify manifest -> reject replayed manifests -> import -> archive -> daily HOLD summary.

Run from the project root:   python -m hub.automation
"""
import csv
import logging
import os
import re
import shutil
from datetime import date, datetime

from hub import clearance, db, importers, registrar_client
from hub.manifest import ManifestError, verify_file

DROP, ARCHIVE, REJECTED, LOG_DIR = "drop", "archive", "rejected", "logs"
REJECT_LOG = os.path.join(LOG_DIR, "rejects.csv")

# Allow-list: only these file names are ever processed
HANDLERS = [
    (re.compile(r"^library_export_\d{4}-\d{2}-\d{2}\.xml$"), "library", importers.import_library),
    (re.compile(r"^accounting_balances_\d{4}-\d{2}-\d{2}\.csv$"), "accounting", importers.import_accounting),
]
DECISIONS = {"library": clearance.library_decision, "accounting": clearance.accounting_decision}

NONCE_DDL = ("CREATE TABLE IF NOT EXISTS used_nonces ("
             "nonce TEXT PRIMARY KEY, file TEXT NOT NULL, used_at TEXT NOT NULL)")

log = logging.getLogger("automation")


def _move(path, dest_dir):
    """Move the data file and its manifest, with a timestamp so names never collide."""
    os.makedirs(dest_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for src in (path, path + ".manifest.json"):
        if os.path.exists(src):
            shutil.move(src, os.path.join(dest_dir, f"{stamp}_{os.path.basename(src)}"))


def _reject(path, why):
    log.warning("REJECTED %s: %s", os.path.basename(path), why)
    _move(path, REJECTED)


def process_file(conn, path, students, master):
    name = os.path.basename(path)
    handler = next(((office, fn) for pat, office, fn in HANDLERS if pat.fullmatch(name)), None)
    if handler is None:
        return _reject(path, "file name is not on the allow-list")
    office, importer = handler

    try:  # security gate first: nothing is read until the file is proven genuine
        manifest = verify_file(path)
    except ManifestError as exc:
        return _reject(path, str(exc))

    nonce = manifest["nonce"]
    if conn.execute("SELECT 1 FROM used_nonces WHERE nonce = ?", (nonce,)).fetchone():
        return _reject(path, "REPLAY: this manifest was already used")

    try:
        accepted, rejected = importer(path, master)
    except importers.FileRejected as exc:
        return _reject(path, str(exc))

    if rejected:
        importers.write_reject_log(rejected, REJECT_LOG)
    by_id = {r["student_id"]: r for r in accepted}
    decide = DECISIONS[office]
    rows = [(s["student_id"], office, *decide(by_id.get(s["student_id"]))) for s in students]
    db.upsert_clearance(conn, rows)
    conn.execute("INSERT INTO used_nonces (nonce, file, used_at) VALUES (?, ?, ?)",
                 (nonce, name, datetime.now().isoformat(timespec="seconds")))
    conn.commit()
    log.info("IMPORTED %s: %d accepted, %d rejected", name, len(accepted), len(rejected))
    _move(path, ARCHIVE)


def write_summary(conn):
    """R2: daily count of students on HOLD per office."""
    counts = {o: 0 for o in db.OFFICES}
    for h in db.list_holds(conn):
        counts[h["office"]] += 1
    path = os.path.join(LOG_DIR, f"hold_summary_{date.today().isoformat()}.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "office", "students_on_hold"])
        for office, n in counts.items():
            w.writerow([date.today().isoformat(), office, n])
    log.info("Summary written: %s %s", path, counts)


def main():
    os.makedirs(LOG_DIR, exist_ok=True)
    os.makedirs(DROP, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.StreamHandler(),
                  logging.FileHandler(os.path.join(LOG_DIR, "automation.log"), encoding="utf-8")])

    conn = db.get_connection()
    db.init_db(conn)
    conn.execute(NONCE_DDL)
    conn.commit()

    files = sorted(os.path.join(DROP, f) for f in os.listdir(DROP)
                   if os.path.isfile(os.path.join(DROP, f)) and not f.endswith(".manifest.json"))
    if files:
        students = registrar_client.get_all_students()
        master = {s["student_id"]: s for s in students}
        db.upsert_students(conn, students)
        db.upsert_clearance(conn, [(s["student_id"], "registrar", *clearance.registrar_decision(s))
                                   for s in students])
        for path in files:
            process_file(conn, path, students, master)
    else:
        log.info("Drop folder is empty, nothing to import")
    write_summary(conn)
    conn.close()


if __name__ == "__main__":
    main()