"""Local credentials. Operators issue codes only after a campus ID check."""

import math
import hashlib
import hmac
import secrets
import time
from fastapi import HTTPException


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def validate_password(value):
    if not isinstance(value, str) or not 6 <= len(value) <= 128 or not value.strip():
        raise HTTPException(400, "Use a password with 6–128 characters.")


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


MAX_FAILURES = 5
COOLDOWN = 120


def clear_failures(db, uid):
    db.run("DELETE FROM login_limits WHERE subject=?", digest(uid))


def cooldown(seconds):
    return HTTPException(429, "Too many incorrect passwords. Wait before trying again.",
                         headers={"Retry-After": str(seconds)})


def authenticate(db, data, demo):
    uid = str(data.get("id", "")).strip().upper()
    pw = data.get("password", "")
    row = db.one("SELECT password FROM users WHERE id=? AND enabled=1" + db.lock, uid)
    if demo:
        if not row:
            raise HTTPException(401, "Invalid credentials.")
        return new_session(db, uid)

    # Apply identical limits to unknown IDs. Lock the counter before checking
    # the password so concurrent attempts cannot consume the same allowance.
    subject = digest(uid)
    db.run("INSERT INTO login_limits VALUES(?,0,0) ON CONFLICT DO NOTHING", subject)
    counter = db.one("SELECT failures,expires FROM login_limits WHERE subject=?" + db.lock, subject)
    remaining = math.ceil(counter["expires"] / 1000 - time.time())
    failures = counter["failures"] if remaining > 0 else 0
    if failures >= MAX_FAILURES:
        raise cooldown(remaining)
    stored = (row and row["password"]) or ""
    valid_input = isinstance(pw, str) and len(pw) <= 128
    candidate = password(pw if valid_input else "",
                         stored.split(":")[0] if stored.count(":") == 1 else None)
    if not valid_input or not hmac.compare_digest(stored, candidate):
        failures += 1
        left = MAX_FAILURES - failures
        db.run("UPDATE login_limits SET failures=?, expires=? WHERE subject=?",
               failures, int(time.time() * 1000) + 1000 * (900 if left else COOLDOWN), subject)
        if not left:
            raise cooldown(COOLDOWN)
        unit = "attempt" if left == 1 else "attempts"
        raise HTTPException(401, f"Invalid campus ID or password. {left} {unit} left.")
    clear_failures(db, uid)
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
    clear_failures(db, uid)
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
