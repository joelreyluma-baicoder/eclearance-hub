"""R10: export the HOLD report as CSV, JSON or XML."""
import csv
import io
import json
import re
import xml.etree.ElementTree as ET

FORMATS = ("csv", "json", "xml")
FIELDS = ["student_id", "last_name", "first_name", "office", "reason", "updated_at"]
_BAD_XML_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _safe_cell(value):
    """Stop spreadsheet formula injection: a cell starting with = + - @ would run in Excel."""
    s = str(value)
    return "'" + s if s and s[0] in "=+-@\t\r" else s


def to_csv(holds):
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow(FIELDS)
    for h in holds:
        w.writerow([_safe_cell(h[f]) for f in FIELDS])
    return out.getvalue()


def to_json(holds):
    return json.dumps({"count": len(holds), "holds": holds}, indent=2)


def to_xml(holds):
    """Built with ElementTree (never string concatenation), so values are escaped safely."""
    root = ET.Element("holds", count=str(len(holds)))
    for h in holds:
        item = ET.SubElement(root, "hold")
        for f in FIELDS:
            ET.SubElement(item, f).text = _BAD_XML_CHARS.sub("", str(h[f]))
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")


def render(fmt, holds):
    """Return (body, mimetype). fmt must already be checked against FORMATS."""
    if fmt == "csv":
        return to_csv(holds), "text/csv"
    if fmt == "xml":
        return to_xml(holds), "application/xml"
    return to_json(holds), "application/json"