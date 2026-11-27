from datetime import date
from decimal import Decimal

import pytest

from hub import clearance, deadline, reports


# ---------- clearance rules ----------

def test_loa_student_is_on_hold():
    assert clearance.registrar_decision({"status": "LOA"})[0] == "HOLD"


def test_enrolled_student_is_cleared_by_registrar():
    assert clearance.registrar_decision({"status": "ENROLLED"})[0] == "CLEARED"


def test_no_library_record_is_cleared():
    assert clearance.library_decision(None)[0] == "CLEARED"


def test_unreturned_book_is_hold():
    rec = {"unreturned_books": 1, "unpaid_fines": Decimal("0")}
    assert clearance.library_decision(rec)[0] == "HOLD"


def test_unpaid_fine_is_hold_with_reason():
    status, reason = clearance.library_decision({"unreturned_books": 0, "unpaid_fines": Decimal("10.00")})
    assert status == "HOLD" and "10.00" in reason


def test_no_accounting_record_fails_safe_to_hold():
    assert clearance.accounting_decision(None)[0] == "HOLD"


def test_balance_above_zero_is_hold():
    assert clearance.accounting_decision({"balance": Decimal("1500.00")})[0] == "HOLD"


def test_zero_balance_is_cleared():
    assert clearance.accounting_decision({"balance": Decimal("0.00")})[0] == "CLEARED"


# ---------- deadline (fake holidays, no internet) ----------

def test_deadline_skips_weekends(monkeypatch):
    monkeypatch.setattr(deadline, "get_holidays", lambda year: set())
    assert deadline.add_working_days(date(2026, 12, 18), 1) == date(2026, 12, 21)  # Fri -> Mon


def test_deadline_skips_holidays(monkeypatch):
    monkeypatch.setattr(deadline, "get_holidays", lambda year: {date(2026, 12, 25)})
    # Thu 24 Dec + 1 working day: Fri 25 is a holiday, then the weekend, so Mon 28
    assert deadline.add_working_days(date(2026, 12, 24), 1) == date(2026, 12, 28)


@pytest.mark.parametrize("days", [0, 61, -3])
def test_deadline_rejects_out_of_range_days(days):
    with pytest.raises(ValueError):
        deadline.add_working_days(date(2026, 12, 1), days)


# ---------- report exports ----------

HOLD = {"student_id": "2026-29417", "last_name": "Navarro", "first_name": "Mark",
        "office": "library", "reason": "=HYPERLINK(\"http://evil\")", "updated_at": "2026-11-27T10:00:00"}


def test_csv_neutralizes_formula_injection():
    assert "'=HYPERLINK" in reports.to_csv([HOLD])


def test_xml_escapes_markup():
    out = reports.to_xml([dict(HOLD, reason="<script>alert(1)</script>")])
    assert "<script>" not in out and "&lt;script&gt;" in out


def test_json_report_has_count():
    assert '"count": 1' in reports.to_json([HOLD])