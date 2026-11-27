"""Run the full import: verify manifests -> fetch Registrar -> import -> compute clearance -> save.

Run from the project root:   python -m hub.run_import
"""
import logging
import os

from hub import clearance, db, importers, registrar_client
from hub.manifest import ManifestError, verify_file

DROP_FOLDER = "starter_kit/drop_folder"
REJECT_LOG = os.path.join("logs", "rejects.csv")

JOBS = [
    ("library", "library_export_2026-11-20.xml", importers.import_library),
    ("accounting", "accounting_balances_2026-11-20.csv", importers.import_accounting),
]


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    students = registrar_client.get_all_students()
    master = {s["student_id"]: s for s in students}
    print(f"Registrar masterlist: {len(master)} students\n")

    all_rejected = []
    imported = {}  # source -> {student_id: record}; only files that passed every check

    for source, filename, importer in JOBS:
        path = os.path.join(DROP_FOLDER, filename)

        # Security gate: no record is read until the file is proven genuine (R14)
        try:
            verify_file(path)
        except ManifestError as exc:
            print(f"[{source}] FILE REJECTED, nothing imported: {exc}")
            continue

        try:
            accepted, rejected = importer(path, master)
        except importers.FileRejected as exc:
            print(f"[{source}] FILE REJECTED, nothing imported: {exc}")
            continue

        print(f"[{source}] {len(accepted)} accepted, {len(rejected)} rejected")
        for r in rejected:
            print(f"    {r['record']} ({r['student_id']}): {'; '.join(r['reasons'])}")
        all_rejected += rejected
        imported[source] = {rec["student_id"]: rec for rec in accepted}

    if all_rejected:
        importers.write_reject_log(all_rejected, REJECT_LOG)
        print(f"\nReject details saved to {REJECT_LOG}")

    # Compute clearance. An office whose file was rejected is NOT recomputed,
    # so a tampered file can never wipe out or auto-clear anyone's status.
    conn = db.get_connection()
    db.init_db(conn)
    db.upsert_students(conn, students)

    rows = []
    for s in students:
        sid = s["student_id"]
        rows.append((sid, "registrar", *clearance.registrar_decision(s)))
        if "library" in imported:
            rows.append((sid, "library", *clearance.library_decision(imported["library"].get(sid))))
        if "accounting" in imported:
            rows.append((sid, "accounting", *clearance.accounting_decision(imported["accounting"].get(sid))))
    db.upsert_clearance(conn, rows)

    overall = [db.get_student_status(conn, s["student_id"])["overall"] for s in students]
    print(f"\nSaved to {db.DB_PATH}: {overall.count('CLEARED')} students CLEARED, "
          f"{overall.count('HOLD')} on HOLD")
    conn.close()


if __name__ == "__main__":
    main()