"""Create a password account in the separate campus database."""

import os, sys, re, getpass
from sqlalchemy.exc import IntegrityError

os.environ["CAMPUS_MODE"] = "campus"
from accounts import clear_failures
from app import transaction, password, audit, now


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "reset":
        uid = sys.argv[2].strip().upper()
        pw = getpass.getpass("New password (6–128 characters): ")
        if (
            not 6 <= len(pw) <= 128
            or not pw.strip()
            or pw != getpass.getpass("Repeat password: ")
        ):
            sys.exit("Invalid password or mismatch")
        with transaction() as db:
            if (
                db.run(
                    "UPDATE users SET password=? WHERE id=? AND enabled=1",
                    password(pw),
                    uid,
                )
                != 1
            ):
                sys.exit("Enabled account not found")
            db.run("DELETE FROM sessions WHERE uid=?", uid)
            db.run(
                "UPDATE pickup_tokens SET revoked=? WHERE uid=? AND revoked IS NULL AND used IS NULL",
                now(),
                uid,
            )
            clear_failures(db, uid)
            audit(db, "Operator", "Password reset", uid)
        print("Reset complete")
        return
    if len(sys.argv) != 4 or sys.argv[1] not in ("student", "security", "admin"):
        sys.exit('Usage: python manage.py student ST101 "Yash Sharma"')
    role, uid, name = sys.argv[1:]
    uid = uid.upper()
    if not re.fullmatch(r"[A-Z0-9_-]{2,30}", uid) or not name.strip():
        sys.exit("Invalid ID or name")
    pw = getpass.getpass("Password (at least 6 characters): ")
    if (
        not 6 <= len(pw) <= 128
        or not pw.strip()
        or pw != getpass.getpass("Repeat password: ")
    ):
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
