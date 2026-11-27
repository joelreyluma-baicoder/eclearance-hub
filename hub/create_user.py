"""Create a Hub user. The password is typed at a hidden prompt, so it never lands in code or Git.

Examples (project root):
  python -m hub.create_user levi.student student --student-id 2026-29417
  python -m hub.create_user library.staff staff --office library
  python -m hub.create_user hub.admin admin
"""
import argparse
import getpass
import sqlite3
import sys

from hub import db, users

parser = argparse.ArgumentParser(description="Create a Hub user")
parser.add_argument("username")
parser.add_argument("role", choices=users.ROLES)
parser.add_argument("--student-id")
parser.add_argument("--office", choices=users.OFFICES)
args = parser.parse_args()

password = getpass.getpass("Password (min 10 characters): ")
if password != getpass.getpass("Repeat password: "):
    sys.exit("Passwords do not match")

conn = db.get_connection()
db.init_db(conn)
users.init_users(conn)
try:
    users.create_user(conn, args.username, password, args.role, args.student_id, args.office)
except ValueError as exc:
    sys.exit(f"Not created: {exc}")
except sqlite3.IntegrityError:
    sys.exit("Not created: that username already exists, or the student ID is unknown")
print(f"Created {args.role} user {args.username!r}")
conn.close()