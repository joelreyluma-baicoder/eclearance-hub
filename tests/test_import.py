import logging
import os
import shutil

import pytest

from hub import automation, db, importers
from hub.manifest import ManifestError, verify_file
from tests.helpers import MASTER, STUDENTS, make_manifest, write_csv

GOOD_ROW = '2026-29417,"NAVARRO, Mark A.",1S 2026-2027,"10,000.00","10,000.00",0.00,2026-10-01'
NO_PAY_ROW = '2025-81367,"MORALES, Ana",1S 2026-2027,"5,000.00",0.00,"5,000.00",'


# ---------- name parsing ----------

def test_parse_name_splits_and_title_cases():
    value, err = importers.parse_name("MORALES, Rhea B.")
    assert err is None and value == ("Morales", "Rhea", "B")


def test_parse_name_without_comma_is_rejected():
    assert importers.parse_name("PASCUAL Ramil")[1] is not None


# ---------- accounting CSV ----------

def test_accounting_good_rows_are_accepted(tmp_path):
    accepted, rejected = importers.import_accounting(write_csv(tmp_path, [GOOD_ROW, NO_PAY_ROW]), MASTER)
    assert len(accepted) == 2 and rejected == []
    assert str(accepted[1]["balance"]) == "5000.00"          # commas stripped, exact Decimal
    assert accepted[1]["last_payment_date"] is None          # empty date allowed


def test_accounting_unknown_student_is_rejected(tmp_path):
    row = '2099-00001,"GHOST, Student",1S 2026-2027,100.00,0.00,100.00,'
    _, rejected = importers.import_accounting(write_csv(tmp_path, [row]), MASTER)
    assert any("not in Registrar" in r for r in rejected[0]["reasons"])


def test_accounting_wrong_arithmetic_is_rejected(tmp_path):
    row = '2026-29417,"NAVARRO, Mark",1S 2026-2027,100.00,50.00,0.00,'
    _, rejected = importers.import_accounting(write_csv(tmp_path, [row]), MASTER)
    assert any("does not equal" in r for r in rejected[0]["reasons"])


def test_accounting_duplicate_student_is_rejected(tmp_path):
    accepted, rejected = importers.import_accounting(write_csv(tmp_path, [GOOD_ROW, GOOD_ROW]), MASTER)
    assert len(accepted) == 1 and len(rejected) == 1


def test_accounting_missing_columns_rejects_whole_file(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(importers.FileRejected):
        importers.import_accounting(str(path), MASTER)


def test_missing_file_is_rejected(tmp_path):
    with pytest.raises(importers.FileRejected):
        importers.import_accounting(str(tmp_path / "nope.csv"), MASTER)


# ---------- library XML ----------

LIB_XML = """<?xml version="1.0"?>
<library>
  <borrower card="LIB-1"><name>NAVARRO, Mark A.</name><studentNo>2026-29417</studentNo>
    <program>BSIT</program><yearLevel>3</yearLevel><email>mark@dnsc.edu.ph</email>
    <lastBorrowed>11/20/2026</lastBorrowed><unreturnedBooks>0</unreturnedBooks><unpaidFines>0.00</unpaidFines></borrower>
  <borrower card="LIB-2"><name>MORALES, Ana</name><studentNo>2025-81367</studentNo>
    <program>BSHM</program><yearLevel>2</yearLevel><email>ana@dnsc.edu.ph</email>
    <lastBorrowed>31/09/2026</lastBorrowed><unreturnedBooks>1</unreturnedBooks><unpaidFines>-5.00</unpaidFines></borrower>
</library>"""


def test_library_maps_good_record_and_rejects_bad_with_all_reasons(tmp_path):
    path = tmp_path / "lib.xml"
    path.write_text(LIB_XML, encoding="utf-8")
    accepted, rejected = importers.import_library(str(path), MASTER)
    assert len(accepted) == 1 and accepted[0]["program_code"] == "IT"
    assert accepted[0]["last_borrowed"] == "2026-11-20"
    reasons = " | ".join(rejected[0]["reasons"])
    assert "unknown program" in reasons and "invalid date" in reasons and "negative" in reasons


def test_library_xml_with_entities_is_rejected_cleanly(tmp_path):
    path = tmp_path / "evil.xml"
    path.write_text('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaa">]><library>&a;</library>',
                    encoding="utf-8")
    with pytest.raises(importers.FileRejected):
        importers.import_library(str(path), MASTER)


# ---------- manifest verification (R14) ----------

def _file(tmp_path, name="data.csv"):
    p = tmp_path / name
    p.write_bytes(b"hello")
    return str(p)


def test_genuine_file_passes(tmp_path):
    p = _file(tmp_path)
    make_manifest(p)
    assert verify_file(p)["nonce"] == "nonce-1"


def test_file_altered_after_signing_is_rejected(tmp_path):
    p = _file(tmp_path)
    make_manifest(p)
    with open(p, "wb") as f:
        f.write(b"tampered")
    with pytest.raises(ManifestError, match="hash mismatch"):
        verify_file(p)


def test_manifest_signed_with_wrong_key_is_rejected(tmp_path):
    p = _file(tmp_path)
    make_manifest(p, key="attacker-key")
    with pytest.raises(ManifestError, match="signature invalid"):
        verify_file(p)


def test_missing_manifest_is_rejected(tmp_path):
    with pytest.raises(ManifestError, match="no manifest"):
        verify_file(_file(tmp_path))


def test_manifest_for_a_different_file_is_rejected(tmp_path):
    a = _file(tmp_path, "a.csv")
    make_manifest(a)
    b = str(tmp_path / "b.csv")
    shutil.copy(a, b)
    shutil.copy(a + ".manifest.json", b + ".manifest.json")
    with pytest.raises(ManifestError, match="different file"):
        verify_file(b)


# ---------- replay protection (R14) ----------

def test_replayed_manifest_is_rejected(tmp_path, monkeypatch, caplog):
    monkeypatch.chdir(tmp_path)  # archive/ and rejected/ are created here
    conn = db.get_connection(str(tmp_path / "t.db"))
    db.init_db(conn)
    conn.execute(automation.NONCE_DDL)
    conn.commit()
    db.upsert_students(conn, STUDENTS)

    def drop_file():
        folder = tmp_path / "drop"
        folder.mkdir(exist_ok=True)
        f = folder / "accounting_balances_2026-11-20.csv"
        f.write_text("StudentNo,Name,Term,Assessed,Paid,Balance,LastPaymentDate\n" + GOOD_ROW + "\n",
                     encoding="utf-8")
        make_manifest(str(f), nonce="nonce-replay")
        return str(f)

    automation.process_file(conn, drop_file(), STUDENTS, MASTER)
    assert os.listdir(tmp_path / "archive")                       # first use: imported and archived

    with caplog.at_level(logging.WARNING, logger="automation"):
        automation.process_file(conn, drop_file(), STUDENTS, MASTER)
    assert "REPLAY" in caplog.text
    assert os.listdir(tmp_path / "rejected")                      # second use: rejected
    conn.close()