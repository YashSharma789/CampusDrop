"""CampusDrop API. The parcel row is the serialization point for every handoff."""

import hmac
import os, time, secrets, io, re, subprocess, shutil, base64, asyncio, threading
from pathlib import Path
from datetime import date
from contextlib import asynccontextmanager
from collections import defaultdict, deque
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError
from apscheduler.schedulers.background import BackgroundScheduler
from qrcode import make
from qrcode.image.svg import SvgPathImage
from parcels import (
    now,
    check,
    audit,
    event,
    student,
    register,
    VIEW,
    locked,
    invalidate,
    pause,
    expire,
    eligible,
    handoff,
)
from storage import connect, schema
from accounts import (
    digest,
    password,
    bootstrap,
    activate,
    authenticate,
    clear_failures,
    issue_code,
    validate_password,
)
from tasks import deliver, mail_enabled

ROOT = Path(__file__).resolve().parent
if os.getenv("CAMPUS_MODE", "demo") not in ("demo", "campus"):
    raise RuntimeError("Choose campus or demo for CAMPUS_MODE.")
if os.getenv("DATABASE_URL") and not os.getenv("CAMPUS_MODE"):
    raise RuntimeError("Set CAMPUS_MODE explicitly before connecting to PostgreSQL.")
DEMO = os.getenv("CAMPUS_MODE", "demo") == "demo"
DB = (
    os.getenv("DATABASE_URL")
    or os.getenv("CAMPUS_DB")
    or str(ROOT / ("demo-v2.db" if DEMO else "campus-v2.db"))
)
CAMPUS_NAME = os.getenv("CAMPUS_NAME", "CampusDrop").strip()[:80]
if DEMO and os.getenv("RENDER"):
    raise RuntimeError("Set CAMPUS_MODE=campus before hosting.")


def transaction():
    return connect(DB)


POINTS = {
    "Main Gate": "Security cabin · Next to the bus stop",
    "North Gate": "Parcel desk · Opposite the library",
    "Hostel Block": "Reception · Ground floor",
}
ACCOUNTS = [
    ("ST101", "Yash Sharma", "student"),
    ("ST102", "Ananya Rao", "student"),
    ("ST103", "Arjun Kumar", "student"),
    ("SEC01", "Ravi Das", "security"),
    ("ADM01", "Mira Singh", "admin"),
]


def init():
    provisioned = not DEMO and os.getenv("CAMPUS_SCHEMA_READY") == "true"
    with connect(DB, not provisioned) as db:
        if provisioned:
            row = db.one("SELECT mode FROM instance WHERE id=1")
            if not row or row["mode"] != "campus":
                raise RuntimeError("Expected an initialized campus database.")
        else:
            schema(db, DEMO)
        if not db.one("SELECT 1 FROM pickup_points"):
            for point, desc in POINTS.items():
                db.run("INSERT INTO pickup_points VALUES(?,?)", point, desc)
        if DEMO and not db.one("SELECT 1 FROM users"):
            for i, (uid, name, role) in enumerate(ACCOUNTS):
                db.run(
                    "INSERT INTO users(id,name,role,phone) VALUES(?,?,?,?)",
                    uid,
                    name,
                    role,
                    "000000010" + str(i + 1),
                )
            for owner, carrier, track, point, shelf, age in [
                ("ST101", "Myntra", "MY78210458", "Main Gate", "A-07", 310000),
                ("ST102", "Blue Dart", "BD15900412", "Hostel Block", "C-04", 181000),
                ("ST101", "Flipkart", "FK83520146", "North Gate", "B-12", 8100),
                ("ST101", "Amazon", "AMZ49381276", "Main Gate", "A-03", 1080),
            ]:
                pid = register(
                    db, "SEC01", owner, carrier, track, point, shelf, now() - age
                )
                if carrier == "Myntra":
                    db.run("UPDATE parcels SET status='COLLECTED' WHERE id=?", pid)
                    db.run(
                        "INSERT INTO collections(pid,collector,guard,collected,method) VALUES(?,?,?,?,?)",
                        pid,
                        owner,
                        "SEC01",
                        now() - age + 7200,
                        "SELF",
                    )
                    event(
                        db,
                        pid,
                        "SEC01",
                        "Myntra parcel collected by Yash Sharma",
                        ts=now() - age + 7200,
                    )
        elif not DEMO:
            bootstrap(db)


def tick():
    with transaction() as db:
        db.run("DELETE FROM login_limits WHERE expires<=?", now() * 1000)
        expire(db)


init()
tick()


@asynccontextmanager
async def lifespan(app):
    scheduler = BackgroundScheduler(timezone="UTC")
    scheduler.add_job(tick, "interval", seconds=15, max_instances=1, coalesce=True)
    if not DEMO and mail_enabled():
        scheduler.add_job(deliver, "interval", seconds=15, args=[DB], max_instances=1)
    scheduler.start()
    try:
        yield
    finally:
        scheduler.shutdown(wait=False)


app = FastAPI(title="CampusDrop", lifespan=lifespan)


def session(db, token):
    u = db.one(
        "SELECT users.* FROM users JOIN sessions ON uid=users.id WHERE token=? AND until>? AND enabled=1",
        digest(token),
        now(),
    )
    check(u, "Please sign in again.", 401)
    return u


def points(db):
    return {
        p["name"]: p["description"]
        for p in db.all("SELECT * FROM pickup_points ORDER BY name")
    }


@app.get("/api/config")
def config():
    with transaction() as db:
        return dict(
            accounts=demo_accounts(db),
            points=points(db),
            ocr=bool(shutil.which("tesseract")),
            university=CAMPUS_NAME,
        )


@app.get("/health")
def health():
    with transaction() as db:
        db.one("SELECT 1")
    return {"ok": True}


attempts = defaultdict(deque)
mutex = threading.Lock()


def limit(key, n):
    with mutex:
        times = attempts[key]
        while times and times[0] < now() - 60:
            times.popleft()
        check(len(times) < n, "Too many attempts. Try again in one minute.", 429)
        times.append(now())


@app.post("/api/auth/login")
@app.post("/api/login")
def login(data: dict, request: Request = None):
    if request and not DEMO:
        limit(("login", request.client.host if request.client else "global"), 15)
    with transaction() as db:
        # Commit failed attempts before returning the HTTP error.
        try:
            return authenticate(db, data, DEMO)
        except HTTPException as exc:
            if exc.status_code not in (401, 429):
                raise
            failure = exc
    raise failure


@app.post("/api/auth/signup")
@app.post("/api/signup")
@app.post("/api/activate")
def signup(data: dict, request: Request = None):
    check(not DEMO, "Switch accounts in the demo.", 403)
    if request:
        limit(("activate", request.client.host if request.client else "global"), 10)
    with transaction() as db:
        return activate(
            db, data, audit, not request or request.url.path != "/api/activate"
        )


def demo_accounts(db):
    return (
        [
            [x["id"], x["name"], x["role"]]
            for x in db.all(
                "SELECT id,name,role FROM users WHERE enabled=1 ORDER BY role DESC,id"
            )
        ]
        if DEMO
        else []
    )


def routine_hold(p):
    # HOLD also covers reassignment and disputes. Fail closed if the
    # original registration is missing or the review deadline has passed.
    return bool(
        p["status"] == "HOLD" and p["owner"] and p["original_recipient"]
        and not p["dispute"] and not p["collected"] and not p["returned"]
        and p["deadline"] and p["deadline"] > now()
    )


def state(db, u):
    uid, role = u["id"], u["role"]
    s = role == "student"
    parcels = db.all(
        VIEW
        + (" WHERE p.owner=? OR d.friend=? OR c.collector=?" if s else "")
        + " ORDER BY p.arrived DESC,p.id DESC",
        *([uid] * 3 if s else []),
    )
    pts = points(db)
    queues = {pt: [] for pt in pts}
    for q in db.all(
        "SELECT p.point,p.id FROM parcels p JOIN queue_entries q ON q.pid=p.id ORDER BY q.queued,p.id"
    ):
        queues[q["point"]].append(q["id"])
    for p in parcels:
        if role == "security":
            p["canClear"] = routine_hold(p)
        p.pop("original_recipient", None)
        if p["queued"] and p["id"] in queues[p["point"]]:
            p["position"] = queues[p["point"]].index(p["id"]) + 1
        if s:
            for k in ("shelf", "reason", "guard", "nominee", "override_id"):
                p.pop(k, None)
            if p.pop("author", None) != uid:
                p.pop("issue", None)
                p.pop("resolution", None)
            if p["owner"] != uid:
                for k in ("tracking", "issue", "resolution"):
                    p.pop(k, None)
    events = db.all(
        "SELECT id,pid,ts,actor,msg FROM events"
        + (" WHERE recipient=? OR other=?" if s else "")
        + " ORDER BY ts DESC,id DESC LIMIT 100",
        *([uid] * 2 if s else []),
    )
    busy = db.all(
        "SELECT p.point,r.slot,count(*) n FROM reservations r JOIN parcels p ON p.id=r.pid WHERE slot>? GROUP BY p.point,r.slot",
        now(),
    )
    return dict(
        accounts=demo_accounts(db),
        user={k: u[k] for k in ("id", "name", "role", "seen")},
        points=pts,
        parcels=parcels,
        expected=(
            db.all(
                """SELECT e.*,u.name FROM expected_parcels e JOIN users u ON u.id=e.owner
            WHERE u.enabled=1 AND (e.owner=? OR ?='security')
            ORDER BY e.eta IS NULL,e.eta,e.created DESC""",
                uid,
                role,
            )
            if role != "admin"
            else []
        ),
        events=events,
        busy=busy,
        time=now(),
        queues={k: len(v) for k, v in queues.items()},
    )


def execute(db, u, action, data, authorization):
    uid, role = u["id"], u["role"]

    def only(*roles):
        check(role in roles, "Access denied.", 403)

    def field(key, limit=50):
        value = data.get(key)
        check(
            isinstance(value, str) and 0 < len(value.strip()) <= limit,
            f"Check {key} (1–{limit} characters).",
        )
        return value.strip()

    def optional(key, cap=80):
        return field(key, cap) if data.get(key) else None

    if action == "logout":
        db.run("DELETE FROM sessions WHERE token=?", digest(authorization))
        return {}
    if action == "state":
        return state(db, u)
    if action == "seen":
        db.run(
            "UPDATE users SET seen=(SELECT coalesce(max(id),0) FROM events) WHERE id=?",
            uid,
        )
        return {}
    if action == "lookup":
        only("student", "security", "admin")
        value = field("student").upper()
        if (
            role in ("admin", "security")
            and value.isdigit()
            and not db.one("SELECT id FROM users WHERE id=?", value)
        ):
            match = db.one("SELECT id FROM users WHERE phone=?", value)
            if match:
                value = match["id"]
        return dict(student(db, value))
    if action in ("expect", "cancel_expected"):
        only("student")
        student(db, uid)
        db.one("SELECT id FROM users WHERE id=?" + db.lock, uid)
        ref = optional("ref")
        if action == "cancel_expected" or ref:
            check(
                db.run("DELETE FROM expected_parcels WHERE ref=? AND owner=?", ref, uid)
                == 1,
                "This expected parcel has changed. Refresh and retry.",
                409,
            )
        if action == "cancel_expected":
            return {}
        check(
            db.one("SELECT count(*) AS n FROM expected_parcels WHERE owner=?", uid)["n"]
            < 10,
            "You have 10 open notices. Remove an old notice first.",
            409,
        )
        carrier = field("carrier", 30)
        eta = optional("eta", 10)
        if eta:
            try:
                check(
                    date.fromisoformat(eta).isoformat() == eta, "Invalid arrival date."
                )
            except ValueError:
                raise HTTPException(400, "Invalid arrival date.")
        track = (optional("tracking", 50) or "").upper() or None
        if track:
            check(
                re.fullmatch("[A-Z0-9-]{4,50}", track),
                "Use 4–50 letters, digits or hyphens.",
            )
            check(
                not db.one(
                    "SELECT id FROM parcels WHERE tracking=? AND owner=?", track, uid
                ),
                "This parcel is already registered at the gate.",
                409,
            )
            check(
                not db.one(
                    "SELECT ref FROM expected_parcels WHERE tracking=? AND owner=?",
                    track,
                    uid,
                ),
                "You already added this tracking ID.",
                409,
            )
        key = secrets.token_hex(16)
        db.run(
            "INSERT INTO expected_parcels(ref,owner,carrier,tracking,eta,created) VALUES(?,?,?,?,?,?)",
            key,
            uid,
            carrier,
            track,
            eta,
            now(),
        )
        return {"ref": key}
    if action == "register":
        only("security")
        track = field("tracking").upper()
        check(re.fullmatch("[A-Z0-9-]{4,50}", track), "Invalid tracking number.")
        pending = data.get("unknown") is True
        owner = None if pending else field("student").upper()
        ref = optional("ref")
        if owner:
            db.one("SELECT id FROM users WHERE id=?" + db.lock, owner)
        if ref:
            check(data.get("labelChecked") is True, "Verify the physical label first.")
            match = db.one(
                "SELECT * FROM expected_parcels WHERE ref=? AND owner=?" + db.lock,
                ref,
                owner,
            )
            check(
                match and (not match["tracking"] or match["tracking"] == track),
                "Recipient or tracking mismatch, or notice changed. Recheck the label and refresh.",
                409,
            )
            check(
                not db.one(
                    "SELECT ref FROM expected_parcels WHERE owner=? AND tracking=? AND ref<>?",
                    owner,
                    track,
                    ref,
                ),
                "A different notice matches this tracking ID.",
                409,
            )
        else:
            match = db.one(
                "SELECT ref FROM expected_parcels WHERE owner=? AND tracking=?",
                owner,
                track,
            )
        pid = register(
            db,
            uid,
            owner,
            field("carrier", 30),
            track,
            field("point"),
            field("shelf", 15),
            hold=data.get("hold") is True,
        )
        if match:
            db.run("DELETE FROM expected_parcels WHERE ref=?", match["ref"])
            audit(db, uid, "expected parcel received", owner, pid)
        return {"pid": pid}
    def confirm_admin():
        only("admin")
        check(not DEMO, "Password changes require campus mode.", 403)
        limit((uid, "admin_confirmation"), 10)
        current = data.get("current")
        stored = u["password"] or ""
        check(
            isinstance(current, str) and len(current) <= 128
            and stored.count(":") == 1
            and hmac.compare_digest(password(current, stored.split(":")[0]), stored),
            "Check your current administrator password.", 403,
        )

    if action == "change_password":
        confirm_admin()
        new = data.get("password")
        validate_password(new)
        check(new != data["current"], "Choose a different password.")
        db.run("UPDATE users SET password=? WHERE id=?", password(new), uid)
        db.run("DELETE FROM sessions WHERE uid=?", uid)
        clear_failures(db, uid)
        audit(db, uid, "password changed", uid)
        return {}

    if action in ("audit", "users", "create", "toggle", "point", "reset_code"):
        only("admin")
        if action == "audit":
            return {
                "logs": db.all(
                    "SELECT * FROM audit_logs WHERE id<? ORDER BY id DESC LIMIT 100",
                    (
                        int(data["before"])
                        if str(data.get("before", "")).isdigit()
                        else 2147483647
                    ),
                )
            }
        if action == "users":
            return {
                "users": db.all("SELECT id,name,role,enabled FROM users ORDER BY id")
            }
        if action == "point":
            pt = field("point", 40)
            db.run(
                "INSERT INTO pickup_points VALUES(?,?) ON CONFLICT(name) DO UPDATE SET description=excluded.description",
                pt,
                field("description", 90),
            )
            audit(db, uid, action, pt)
            return {}
        target = field("student").upper()
        if action == "reset_code":
            check(
                not DEMO and data.get("checked") is True,
                "Verify the physical campus ID first.",
            )
            row = db.one(
                "SELECT role FROM users WHERE id=? AND enabled=1" + db.lock, target
            )
            check(
                row and target != uid,
                "Use the operator console for admin recovery.",
                403,
            )
            if row["role"] == "admin":
                confirm_admin()
            audit(db, uid, "recovery code issued", target)
            return issue_code(db, target)
        if action == "create":
            r = field("role")
            email = optional("email", 160)
            phone = optional("phone", 15)
            check(not phone or phone.isdigit(), "Use digits only.")
            check(
                r in ("admin", "security", "student")
                and re.fullmatch("[A-Z0-9_-]{2,30}", target),
                "Invalid role or campus ID.",
            )
            check(
                not email or re.fullmatch(r"[^@\s,;<>]+@[^@\s,;<>]+", email),
                "Check the email address.",
            )
            if not DEMO:
                check(data.get("checked") is True, "Confirm the campus ID first.")
            if not DEMO and r == "admin":
                confirm_admin()
            pw = data.get("password") if not DEMO and r == "security" else None
            if not DEMO and r == "security":
                validate_password(pw)
            db.run(
                "INSERT INTO users(id,name,role,email,password,phone) VALUES(?,?,?,?,?,?)",
                target,
                field("name"),
                r,
                email.lower() if email else None,
                password(pw) if pw else None,
                phone,
            )
            audit(db, uid, "create", target + " · " + r)
            if not DEMO and r in ("student", "admin"):
                return issue_code(db, target)
        else:
            check(target != uid, "Cannot disable your own account.")
            user = db.one("SELECT * FROM users WHERE id=?" + db.lock, target)
            check(user, "User not found.")
            if user["role"] == "admin" and not DEMO:
                confirm_admin()
                check(data.get("expected") == user["enabled"], "Access changed. Reopen Accounts.", 409)
            if user["enabled"]:
                check(
                    not db.one(
                        "SELECT id FROM parcels WHERE owner=? AND status NOT IN ('COLLECTED','RETURNED')",
                        target,
                    ),
                    "Reassign active parcels first.",
                )
                for row in db.all(
                    "SELECT p.id FROM parcels p JOIN delegations d ON p.id=d.pid WHERE friend=? AND ended IS NULL",
                    target,
                ):
                    if locked(db, row["id"])["friend"] == target:
                        invalidate(db, row["id"], "REVOKED")
                db.run("DELETE FROM sessions WHERE uid=?", target)
                db.run(
                    "UPDATE users SET password=NULL WHERE id=? AND password LIKE 'activate:%'",
                    target,
                )
                db.run(
                    "UPDATE overrides SET status='CANCELLED' WHERE (guard=? OR reviewer=?) AND status IN ('PENDING','APPROVED')",
                    target,
                    target,
                )
            db.run("UPDATE users SET enabled=1-enabled WHERE id=?", target)
            audit(db, uid, "disable" if user["enabled"] else "enable", target)
        return {}
    if action in ("verify", "collect"):
        only("security")
        bad = "Invalid, expired or already used pass. Ask for a fresh pass."
        key = digest(field("code").upper())
        t = db.one("SELECT pid FROM pickup_tokens WHERE digest=?", key)
        check(t, bad, 409)
        p = locked(db, t["pid"])
        t = db.one(
            "SELECT * FROM pickup_tokens WHERE digest=? AND valid>? AND used IS NULL AND revoked IS NULL",
            key,
            now(),
        )
        check(t and t["did"] == p["delegation"] and eligible(p) == t["uid"], bad, 409)
        if action == "collect":
            return handoff(db, u, p, data, token=t["id"])
        name = student(db, t["uid"])["name"]
        audit(db, uid, "verify", "Pass checked for " + t["uid"], p["id"])
        return dict(
            id=p["id"],
            name=name,
            student=t["uid"],
            point=p["point"],
            shelf=p["shelf"],
            carrier=p["carrier"],
            tracking=p["tracking"],
            delegated=bool(p["friend"]),
        )
    pid = data.get("id")
    p = locked(db, pid)
    owner = p["owner"] == uid
    carrier = p["carrier"]
    if action == "report":
        check(owner or role != "student", "Access denied.", 403)
        check(not p["issue"] or p["resolution"], "An issue is already open.")
        db.run(
            "INSERT INTO disputes(pid,author,issue,created) VALUES(?,?,?,?)",
            pid,
            uid,
            field("issue", 300),
            now(),
        )
        event(db, pid, uid, carrier + " issue reported")
        if not p["collected"] and not p["returned"]:
            pause(db, pid, "HOLD")
        return {}
    if action in ("resolve", "release", "return", "correct"):
        if action == "release" and role == "security":
            check(routine_hold(p), "This parcel requires administrator review.", 403)
        else:
            only("admin")
        if action == "resolve":
            check(
                data.get("dispute", p["dispute"]) == p["dispute"],
                "Dispute changed.",
                409,
            )
            check(p["issue"] and not p["resolution"], "No open issue.")
            db.run(
                "UPDATE disputes SET resolver=?,resolved=?,resolution=? WHERE id=?",
                uid,
                now(),
                field("resolution", 300),
                p["dispute"],
            )
            event(db, pid, uid, carrier + " issue resolved. See parcel details.")
            return {}
        check(not p["collected"] and not p["returned"], "Already closed.")
        if action == "correct":
            target = student(db, field("student").upper())["id"]
            check(target != p["owner"], "Already assigned to this student.")
            event(db, pid, uid, carrier + " assignment removed for review")
            pause(db, pid, "HOLD")
            db.run("UPDATE parcels SET owner=? WHERE id=?", target, pid)
            event(db, pid, uid, carrier + " assigned to you. Awaiting desk clearance.")
        else:
            check(
                p["status"] in ("HOLD", "ESCALATED")
                and not (p["issue"] and not p["resolution"]),
                "Resolve open issues first.",
            )
            if action == "return":
                check(data.get("checked") is True, "Confirm physical return first.")
                pause(db, pid, "RETURNED")
                db.run("UPDATE parcels SET returned=? WHERE id=?", now(), pid)
                event(db, pid, uid, carrier + " returned to courier")
            else:
                check(
                    p["owner"] and data.get("checked") is True,
                    "Confirm recipient and clearance first.",
                )
                student(db, p["owner"])
                db.run(
                    "UPDATE parcels SET status='READY',reminded=?,deadline=? WHERE id=?",
                    0 if role == "security" else 1,
                    now() + 172800,
                    pid,
                )
                event(db, pid, uid, carrier + " cleared for pickup · 48 hours")
        audit(db, uid, action, field("reason", 250), pid)
        return {}
    if action in ("override", "approve", "reject", "manual"):
        only("admin" if action in ("approve", "reject") else "security")
        who = eligible(p)
        student(db, who)
        if action == "override":
            only("security")
            check(
                data.get("checked") is True and field("student").upper() == who,
                "Check the physical ID of the authorized collector.",
            )
            reason = field("reason", 250)
            db.run(
                """INSERT INTO overrides(pid,uid,did,guard,reason,created,expires,status) VALUES(?,?,?,?,?,?,?,'PENDING')""",
                pid,
                who,
                p["delegation"],
                uid,
                reason,
                now(),
                min(now() + 600, p["expires"] or now() + 600),
            )
            audit(db, uid, "manual request", who + " · " + reason, pid)
            event(db, pid, uid, carrier + " override requested for " + who)
            return {}
        oid = data.get("override_id")
        check(
            oid
            and oid == p["override_id"]
            and p["nominee"] == who
            and p["approval_until"] > now(),
            "Expired or cancelled request.",
            409,
        )
        if action == "manual":
            only("security")
            return handoff(db, u, p, data, override=oid)
        only("admin")
        check(
            p["approval"] == "PENDING" and p["guard"] != uid,
            "Request already reviewed.",
        )
        status = "APPROVED" if action == "approve" else "REJECTED"
        db.run(
            "UPDATE overrides SET reviewer=?,reviewed=?,status=? WHERE id=?",
            uid,
            now(),
            status,
            oid,
        )
        event(db, pid, uid, carrier + " emergency request " + status.lower())
        return {}
    only("student")
    check(p["status"] == "READY" and p["deadline"] > now(), "Parcel unavailable.", 409)
    if action == "invite":
        friend = field("student").upper()
        check(
            owner and not p["friend"] and friend != uid,
            "Choose another student for an available parcel.",
        )
        f = student(db, friend)
        mins = data.get("minutes")
        check(mins in (15, 30, 60, 120), "Invalid duration.")
        invalidate(db, pid)
        db.run(
            "INSERT INTO delegations(pid,owner,friend,created,expires,status) VALUES(?,?,?,?,?,'PENDING')",
            pid,
            uid,
            friend,
            now(),
            min(p["deadline"], now() + 60 * int(mins)),
        )
        event(
            db,
            pid,
            uid,
            f"{u['name']} invited {f['name']} to collect a {carrier} parcel",
        )
    elif action in ("accept", "decline", "revoke"):
        check(
            p["friend"]
            and data.get("delegation") == p["delegation"]
            and p["expires"] > now()
            and (owner if action == "revoke" else uid == p["friend"]),
            "Request no longer available.",
        )
        if action == "accept":
            check(not p["accepted"], "Already accepted.")
            db.run(
                "UPDATE delegations SET accepted_at=?,status='ACCEPTED' WHERE id=?",
                now(),
                p["delegation"],
            )
            status = "ACCEPTED"
        else:
            status = (
                "REVOKED" if owner else "WITHDRAWN" if p["accepted"] else "DECLINED"
            )
            invalidate(db, pid, status)
        event(
            db,
            pid,
            uid,
            u["name"] + " · " + carrier + " pickup " + status.lower(),
            p["friend"],
        )
    elif action in ("join", "leave", "pass"):
        check(uid == eligible(p), "Only the authorized collector can do this.", 403)
        if action == "pass":
            code = secrets.token_hex(6).upper()
            valid = min(now() + 300, p["expires"] or now() + 300, p["deadline"])
            db.run(
                "UPDATE pickup_tokens SET revoked=? WHERE pid=? AND revoked IS NULL AND used IS NULL",
                now(),
                pid,
            )
            db.run(
                "INSERT INTO pickup_tokens(pid,uid,did,digest,valid) VALUES(?,?,?,?,?)",
                pid,
                uid,
                p["delegation"],
                digest(code),
                valid,
            )
            audit(db, uid, "pass", "New single-use pass", pid)
            buf = io.BytesIO()
            make(code, image_factory=SvgPathImage).save(buf)
            return dict(
                code=code, valid=valid, qr=base64.b64encode(buf.getvalue()).decode()
            )
        check(bool(p["queued"]) == (action == "leave"), "Queue status changed.")
        if action == "join":
            db.run("INSERT INTO queue_entries VALUES(?,?)", pid, now())
        else:
            db.run("DELETE FROM queue_entries WHERE pid=?", pid)
        event(
            db,
            pid,
            uid,
            u["name"]
            + (" joined " if action == "join" else " left ")
            + p["point"]
            + " queue",
        )
    elif action == "book":
        slot = data.get("slot")
        check(owner and type(slot) == int, "Invalid slot.")
        db.one("SELECT name FROM pickup_points WHERE name=?" + db.lock, p["point"])
        db.run("DELETE FROM reservations WHERE pid=?", pid)
        if slot:
            check(
                now() < slot <= now() + 86400
                and slot % 900 == 0
                and slot < p["deadline"],
                "Choose a slot before the collection deadline.",
            )
            n = db.one(
                "SELECT count(*) n FROM reservations r JOIN parcels p ON p.id=r.pid WHERE slot=? AND point=?",
                slot,
                p["point"],
            )["n"]
            check(n < 5, "Slot full.")
            db.run("INSERT INTO reservations VALUES(?,?)", pid, slot)
        event(
            db,
            pid,
            uid,
            carrier + (" pickup slot booked" if slot else " booking cancelled"),
        )
    else:
        raise HTTPException(404, "Unknown action.")
    return {}


def api(action: str, data: dict, authorization: str = Header("")):
    actor = None
    try:
        with transaction() as db:
            u = session(db, authorization)
            if u["role"] == "admin" and action in ("create", "toggle", "reset_code", "change_password"):
                # Lock in one order, then recheck the actor after any concurrent
                # disable/reset. Self-disable and self-reset are forbidden, so
                # the authenticated actor always remains an active administrator.
                db.all("SELECT id FROM users WHERE role='admin' ORDER BY id" + db.lock)
                u = session(db, authorization)
            actor = u["id"]
            if action in (
                "verify",
                "collect",
                "manual",
                "lookup",
                "override",
                "expect",
            ):
                limit((actor, action), 60)
            if action not in ("state", "seen", "audit", "users"):
                expire(db)
            return execute(db, u, action, data, authorization)
    except IntegrityError:
        raise HTTPException(
            409, "Duplicate record. Check tracking ID, account or pending request."
        )
    except HTTPException as e:
        if actor and action in (
            "verify",
            "collect",
            "manual",
            "approve",
            "override",
            "pass",
        ):
            with transaction() as db:
                audit(db, actor, "denied " + action, str(e.detail))
        raise


def revision(key):
    with transaction() as db:
        u = session(db, key)
        r = db.one(
            "SELECT COALESCE(MAX(id),0) n FROM events"
            + (" WHERE recipient=? OR other=?" if u["role"] == "student" else ""),
            *([u["id"]] * 2 if u["role"] == "student" else []),
        )
        return r["n"]


@app.get("/api/stream")
async def stream(request: Request, authorization: str = Header("")):
    last = await asyncio.to_thread(revision, authorization)

    async def messages():
        nonlocal last
        yield "data: ready\n\n"
        for i in range(90):
            await asyncio.sleep(2)
            if await request.is_disconnected():
                return
            try:
                current = await asyncio.to_thread(revision, authorization)
            except HTTPException:
                yield "data: closed\n\n"
                return
            if current != last:
                last = current
                yield "data: changed\n\n"
            elif i % 10 == 0:
                yield ": heartbeat\n\n"

    return StreamingResponse(
        messages(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@app.post("/api/parcels/scan-label")
@app.post("/label")
def label(data: dict, authorization: str = Header("")):
    with transaction() as db:
        check(session(db, authorization)["role"] == "security", "Access denied.", 403)
    check(shutil.which("tesseract"), "Install Tesseract OCR and restart the server.")
    raw = data.get("image")
    check(isinstance(raw, str) and len(raw) < 4000000, "Image too large.")
    try:
        img = base64.b64decode(raw, validate=True)
        check(img.startswith(b"\xff\xd8"), "JPEG required.")
        out = subprocess.run(
            ["tesseract", "stdin", "stdout", "--psm", "6"],
            input=img,
            capture_output=True,
            timeout=12,
            check=True,
        ).stdout.decode()
    except (ValueError, subprocess.SubprocessError):
        raise HTTPException(400, "Could not read label. Enter the details manually.")
    return dict(text=out[:1500])


from routes import install

install(app, api)
app.post("/api/{action}")(api)
app.mount("/", StaticFiles(directory=ROOT / "static", html=True), name="web")
if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
