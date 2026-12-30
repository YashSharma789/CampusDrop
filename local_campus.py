"""Interactive local password mode. Never connects to the hosted database."""

import os
import getpass
import subprocess
import sys
from pathlib import Path


def main():
    os.chdir(Path(__file__).resolve().parent)
    os.environ.update(CAMPUS_MODE="campus", CAMPUS_SCHEMA_READY="false")
    for key in ("DATABASE_URL", "CAMPUS_DB", "INITIAL_ADMIN_PASSWORD", "SMTP_HOST"):
        os.environ.pop(key, None)
    from app import transaction
    from accounts import password

    with transaction() as db:
        admin = db.one(
            "SELECT id FROM users WHERE role='admin' AND enabled=1 AND password IS NOT NULL LIMIT 1"
        )
        if not admin:
            if db.one("SELECT id FROM users WHERE id='ADMIN' OR role='admin'"):
                sys.exit(
                    "Existing administrator needs recovery. See DEPLOY.md before continuing."
                )
            print("First run. Create a password for local administrator ADMIN.")
            while True:
                pw = getpass.getpass("New password (12 to 128 characters): ")
                if (
                    12 <= len(pw) <= 128
                    and pw.strip()
                    and pw == getpass.getpass("Repeat password: ")
                ):
                    break
                print("Invalid password or mismatch. Try again.")
            db.run(
                "INSERT INTO users(id,name,role,password) VALUES('ADMIN','Campus administrator','admin',?)",
                password(pw),
            )
            del pw
    import socket

    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", 8000)) == 0:
            sys.exit("Close the existing demo on port 8000 first, then try again.")
    subprocess.Popen([sys.executable, "open_browser.py"])
    import uvicorn

    uvicorn.run("app:app", host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
