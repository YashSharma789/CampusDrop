"""Create a password account in the separate campus database."""

import os, sys, re, getpass
from sqlalchemy.exc import IntegrityError

os.environ["CAMPUS_MODE"] = "campus"
from app import transaction, password


def main():
    if len(sys.argv) != 4 or sys.argv[1] not in ("student", "security", "admin"):
        sys.exit('Usage: python manage.py student ST101 "Yash Sharma"')
    role, uid, name = sys.argv[1:]
    uid = uid.upper()
    if not re.fullmatch(r"[A-Z0-9_-]{2,30}", uid) or not name.strip():
        sys.exit("Invalid ID or name")
    pw = getpass.getpass("Password (at least 12 characters): ")
    if len(pw) < 12 or pw != getpass.getpass("Repeat password: "):
        sys.exit("Password too short or mismatch")
    with transaction() as db:
        try:
            db.execute(
                "INSERT INTO users(id,name,role,password) VALUES(?,?,?,?)",
                (uid, name.strip(), role, password(pw)),
            )
        except IntegrityError:
            sys.exit("ID already exists")
    print("Created", role, uid)


if __name__ == "__main__":
    main()
