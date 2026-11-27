"""Developer tool: print one student's clearance from the database.

Usage (project root):   python -m hub.show_status 2023-59928
"""
import sys

from hub import db

if len(sys.argv) != 2:
    sys.exit("Usage: python -m hub.show_status <student_id>")

conn = db.get_connection()
result = db.get_student_status(conn, sys.argv[1])
if result is None:
    sys.exit("Student not found")

print(f"{result['student_id']}  {result['name']}  ->  OVERALL: {result['overall']}")
for o in result["offices"]:
    print(f"  {o['office']:<11} {o['status']:<8} {o['reason']}")
conn.close()