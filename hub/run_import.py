"""Run both importers: verify manifest -> fetch Registrar master -> import -> log rejects.

Run from the project root:   python -m hub.run_import
"""
import logging
import os

from hub import importers, registrar_client
from hub.manifest import ManifestError, verify_file

DROP_FOLDER = "starter_kit/drop_folder"
REJECT_LOG = os.path.join("logs", "rejects.csv")

JOBS = [
    ("library", "library_export_2026-11-20.xml", importers.import_library),
    ("accounting", "accounting_balances_2026-11-20.csv", importers.import_accounting),
]


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    master = {s["student_id"]: s for s in registrar_client.get_all_students()}
    print(f"Registrar masterlist: {len(master)} students\n")

    all_rejected = []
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

    if all_rejected:
        importers.write_reject_log(all_rejected, REJECT_LOG)
        print(f"\nReject details saved to {REJECT_LOG}")


if __name__ == "__main__":
    main()