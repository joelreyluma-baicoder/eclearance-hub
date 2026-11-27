"""R3: decide CLEARED or HOLD for each student and office.

Rules (document these in your design document):
  registrar  - HOLD unless the Registrar status is ENROLLED (so a student on LOA is on HOLD).
  library    - HOLD if any unreturned book or any unpaid fine. No library record = never borrowed = CLEARED.
  accounting - HOLD if the balance is above zero. No record = HOLD (fail safe: we cannot prove it is paid).
Overall is CLEARED only when every office is CLEARED.
"""


def peso(amount):
    return f"PHP {amount:,.2f}"


def registrar_decision(student):
    if student["status"] == "ENROLLED":
        return "CLEARED", "Enrolled"
    return "HOLD", f"Registrar status is {student['status']}, not eligible for clearance"


def library_decision(record):
    if record is None:
        return "CLEARED", "No library borrowing record"
    problems = []
    if record["unreturned_books"] > 0:
        problems.append(f"{record['unreturned_books']} unreturned book(s)")
    if record["unpaid_fines"] > 0:
        problems.append(f"unpaid fines {peso(record['unpaid_fines'])}")
    if problems:
        return "HOLD", "; ".join(problems)
    return "CLEARED", "No unreturned books or fines"


def accounting_decision(record):
    if record is None:
        return "HOLD", "No accounting record received"
    if record["balance"] > 0:
        return "HOLD", f"Unpaid balance {peso(record['balance'])}"
    return "CLEARED", "Fully paid"