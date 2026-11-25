"""
Management commands (run from the project folder):
  python manage.py init-db                       create/upgrade the platform database
  python manage.py create-admin --email a@b.c    create an administrator (asks for a password)
  python manage.py seed-demo --password "..."    OPTIONAL clearly-labelled demonstration accounts/content
  python manage.py check-research                report whether research outputs are present
"""
from __future__ import annotations

import argparse
import getpass
import sys

from app import create_app
from app.db import execute, query
from app.security import hash_password, validate_email, validate_password


def cmd_init(app, _a):
    print("Database ready at", app.config["DATABASE"])


def cmd_admin(app, a):
    with app.app_context():
        email = a.email.strip().lower()
        if not validate_email(email):
            sys.exit("Invalid email address.")
        pw = a.password or getpass.getpass("Password for the new administrator: ")
        err = validate_password(pw)
        if err:
            sys.exit(err)
        if query("SELECT 1 FROM users WHERE email = ?", (email,), one=True):
            sys.exit("A user with that email already exists.")
        execute("INSERT INTO users(email, password_hash, full_name, role) VALUES (?,?,?,'admin')",
                (email, hash_password(pw), a.name))
        print("Administrator created:", email)


def cmd_demo(app, a):
    with app.app_context():
        err = validate_password(a.password)
        if err:
            sys.exit(err)
        made = []
        for email, name, role in (("demo.student@example.com", "Demo Student", "student"),
                                  ("demo.teacher@example.com", "Demo Teacher", "teacher"),
                                  ("demo.institution@example.com", "Demo Institution", "institution")):
            if query("SELECT 1 FROM users WHERE email = ?", (email,), one=True):
                continue
            uid = execute("INSERT INTO users(email, password_hash, full_name, role, is_demo) VALUES (?,?,?,?,1)",
                          (email, hash_password(a.password), name, role))
            if role == "institution":
                execute("INSERT INTO institutions(user_id, name, description) VALUES (?,?,?)",
                        (uid, "Demo Institution", "DEMONSTRATION DATA - not a real organisation."))
            made.append(email)
        teacher = query("SELECT id FROM users WHERE email = 'demo.teacher@example.com'", one=True)
        course = query("SELECT id FROM courses WHERE code = 'AAA'", one=True)
        if teacher and course and not query("SELECT 1 FROM lessons WHERE course_id = ? AND title LIKE '[DEMO]%'", (course["id"],), one=True):
            execute("INSERT OR IGNORE INTO course_teachers(course_id, teacher_id) VALUES (?,?)", (course["id"], teacher["id"]))
            execute("INSERT INTO lessons(course_id, title, content, position, created_by) VALUES (?,?,?,?,?)",
                    (course["id"], "[DEMO] Welcome lesson", "Demonstration content created by 'seed-demo'. Replace it with real material.", 1, teacher["id"]))
            execute("INSERT INTO assignments(course_id, title, description, created_by) VALUES (?,?,?,?)",
                    (course["id"], "[DEMO] Reflection", "Demonstration assignment.", teacher["id"]))
        print("Demonstration accounts created (password as given):", ", ".join(made) or "none (already exist)")


def cmd_check(app, _a):
    s = app.extensions["research"]
    print("Research folder:", s.dir)
    print("Available:", s.available(), "| levels:", s.levels_available())
    if s.available():
        print("Generated:", s.manifest().get("generated_utc"))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-db").set_defaults(fn=cmd_init)
    a = sub.add_parser("create-admin"); a.add_argument("--email", required=True); a.add_argument("--name", default="Administrator")
    a.add_argument("--password"); a.set_defaults(fn=cmd_admin)
    d = sub.add_parser("seed-demo"); d.add_argument("--password", required=True); d.set_defaults(fn=cmd_demo)
    sub.add_parser("check-research").set_defaults(fn=cmd_check)
    args = p.parse_args()
    args.fn(create_app(), args)


if __name__ == "__main__":
    main()
