"""Local credentials. Operators issue codes only after a campus ID check."""

import hashlib
import hmac
import secrets
import time
from fastapi import HTTPException


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def validate_password(value):
    if not isinstance(value, str) or not 12 <= len(value) <= 128 or not value.strip():
        raise HTTPException(400, "Use a password with 12–128 characters.")


def password(value, salt=None):
    salt = salt or secrets.token_hex(16)
    return (
        salt
        + ":"
        + hashlib.pbkdf2_hmac("sha256", value.encode(), salt.encode(), 600000).hex()
    )


def issue_code(db, uid):
    # A marker replaces the old password immediately. It cannot pass password verification.
    code = secrets.token_urlsafe(16)
    marker = f"activate:{int(time.time())+900}:{digest(code)}"
    db.run("UPDATE users SET password=? WHERE id=?", marker, uid)
    db.run("DELETE FROM sessions WHERE uid=?", uid)
    db.run(
        "UPDATE pickup_tokens SET revoked=? WHERE uid=? AND revoked IS NULL AND used IS NULL",
        int(time.time()),
        uid,
    )
    return {"code": code, "student": uid}


def new_session(db, uid):
    key = secrets.token_urlsafe(32)
    now = int(time.time())
    db.run("DELETE FROM sessions WHERE until<=?", now)
    db.run("INSERT INTO sessions VALUES(?,?,?)", digest(key), uid, now + 28800)
    return {"token": key}


def authenticate(db, data, demo):
    uid = str(data.get("id", "")).strip().upper()
    pw = data.get("password", "")
    row = db.one("SELECT password FROM users WHERE id=? AND enabled=1" + db.lock, uid)
    if not demo:
        stored = (row and row["password"]) or ""
        if not isinstance(pw, str) or len(pw) > 128:
            raise HTTPException(401, "Invalid credentials.")
        candidate = password(
            pw, stored.split(":")[0] if stored.count(":") == 1 else None
        )
        if not hmac.compare_digest(stored, candidate):
            raise HTTPException(401, "Invalid credentials.")
    if not row:
        raise HTTPException(401, "Invalid credentials.")
    return new_session(db, uid)


def activate(db, data, audit, student_only=False):
    if "role" in data and data["role"] != "student":
        raise HTTPException(403, "Staff accounts require administrator approval.")
    uid = str(data.get("id", "")).strip().upper()
    pw = data.get("password")
    validate_password(pw)
    row = db.one(
        "SELECT password,role FROM users WHERE id=? AND enabled=1" + db.lock, uid
    )
    marker = ((row and row["password"]) or "").split(":")
    if (
        len(marker) != 3
        or marker[0] != "activate"
        or not marker[1].isdigit()
        or int(marker[1]) <= time.time()
        or (student_only and row["role"] != "student")
        or not hmac.compare_digest(marker[2], digest(str(data.get("code", "")).strip()))
    ):
        raise HTTPException(403, "Invalid or expired code. Ask the desk for a new one.")
    db.run("UPDATE users SET password=? WHERE id=?", password(pw), uid)
    db.run("DELETE FROM sessions WHERE uid=?", uid)
    audit(db, uid, "activated", uid)
    return new_session(db, uid)


def bootstrap(db):
    import os

    if db.one("SELECT id FROM users WHERE role='admin'"):
        return
    pw = os.getenv("INITIAL_ADMIN_PASSWORD")
    if not pw:
        return
    validate_password(pw)
    db.run(
        "INSERT INTO users(id,name,role,password) VALUES('ADMIN','Campus administrator','admin',?)",
        password(pw),
    )
