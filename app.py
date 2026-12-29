"""CampusDrop API. The parcel row is the serialization point for every handoff."""

import os, time, secrets, hashlib, io, re, subprocess, shutil, base64, asyncio, httpx, threading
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
from storage import connect, schema
from tasks import deliver, push_config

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
SUPA = os.getenv("SUPABASE_URL", "").rstrip("/") if not DEMO else ""
CAMPUS_NAME = os.getenv("CAMPUS_NAME", "CampusDrop").strip()[:80]
DOMAINS = {
    d.strip().lower() for d in os.getenv("CAMPUS_DOMAINS", "").split(",") if d.strip()
}
GOOGLE = bool(SUPA and os.getenv("GOOGLE_LOGIN") == "true")
if SUPA and not os.getenv("SUPABASE_PUBLISHABLE_KEY"):
    raise RuntimeError("Missing Supabase publishable key")
if DEMO and os.getenv("RENDER"):
    raise RuntimeError("Set CAMPUS_MODE=campus before hosting.")


def transaction():
    return connect(DB)


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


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


def now():
    return int(time.time())


def check(ok, msg, status=400):
    if not ok:
        raise HTTPException(status, msg)


def password(value, salt=None):
    salt = salt or secrets.token_hex(16)
    return (
        salt
        + ":"
        + hashlib.pbkdf2_hmac("sha256", value.encode(), salt.encode(), 600000).hex()
    )


def audit(db, actor, action, detail, pid=None):
    db.run(
        "INSERT INTO audit_logs(pid,ts,actor,action,detail) VALUES(?,?,?,?,?)",
        pid,
        now(),
        actor,
        action,
        detail,
    )


def event(db, pid, actor, msg, other=None, ts=None):
    p = db.one("SELECT owner FROM parcels WHERE id=?", pid)
    f = db.one("SELECT friend FROM delegations WHERE pid=? AND ended IS NULL", pid)
    other = other or (f and f["friend"])
    eid = db.add(
        "INSERT INTO events(pid,ts,actor,msg,recipient,other) VALUES(?,?,?,?,?,?)",
        pid,
        ts or now(),
        actor,
        msg,
        p["owner"],
        other,
    )
    audit(db, actor, "parcel", msg, pid)
    for target in {p["owner"], other}:
        if target:
            db.run("INSERT INTO notifications(uid,eid) VALUES(?,?)", target, eid)
    if "escalated" in msg or "override requested" in msg or "issue reported" in msg:
        db.run(
            "INSERT INTO notifications(uid,eid) SELECT id,? FROM users WHERE role='admin' AND enabled=1 ON CONFLICT DO NOTHING",
            eid,
        )


def student(db, uid):
    u = db.one(
        "SELECT id,name FROM users WHERE id=? AND role='student' AND enabled=1", uid
    )
    check(u, "Active student ID not found.")
    return u


def register(db, actor, owner, carrier, tracking, point, shelf, ts=None, hold=False):
    check(db.one("SELECT 1 FROM pickup_points WHERE name=?", point), "Unknown point.")
    if owner:
        student(db, owner)
    t = ts or now()
    pid = db.add(
        """INSERT INTO parcels(owner,carrier,tracking,point,shelf,arrived,deadline,status)
 VALUES(?,?,?,?,?,?,?,?)""",
        owner,
        carrier,
        tracking,
        point,
        shelf,
        t,
        t + 172800,
        "HOLD" if hold or not owner else "READY",
    )
    event(
        db,
        pid,
        actor,
        f"{carrier} parcel arrived at {point}"
        + (" · Pending verification" if hold or not owner else ""),
        ts=t,
    )
    return pid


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
        elif (
            not DEMO
            and not db.one("SELECT id FROM users WHERE role='admin'")
            and os.getenv("ADMIN_EMAIL")
            and SUPA
        ):
            db.run(
                "INSERT INTO users(id,name,email,role) VALUES('ADMIN','Campus administrator',?,'admin')",
                os.environ["ADMIN_EMAIL"].strip().lower(),
            )


VIEW = """SELECT p.*,o.name AS "ownerName",d.id AS delegation,d.friend,d.expires,d.accepted_at AS accepted,
 f.name AS "friendName",c.collector,c.collected,c.method,v.name AS "collectorName",
 r.slot,q.queued,h.issue,h.author,h.resolution,h.id AS dispute,
 x.id AS override_id,x.status AS approval,x.expires AS approval_until,x.guard,x.reason,x.uid AS nominee
 FROM parcels p LEFT JOIN users o ON p.owner=o.id
 LEFT JOIN delegations d ON d.pid=p.id AND d.ended IS NULL
 LEFT JOIN users f ON f.id=d.friend LEFT JOIN collections c ON c.pid=p.id
 LEFT JOIN users v ON v.id=c.collector LEFT JOIN queue_entries q ON q.pid=p.id
 LEFT JOIN reservations r ON r.pid=p.id LEFT JOIN disputes h ON h.id=(SELECT max(id) FROM disputes WHERE pid=p.id)
 LEFT JOIN overrides x ON x.pid=p.id AND x.status IN ('PENDING','APPROVED')"""


def locked(db, pid):
    check(type(pid) == int, "Select a parcel.")
    check(
        db.one("SELECT id FROM parcels WHERE id=?" + db.lock, pid),
        "Parcel not found.",
        404,
    )
    return db.one(VIEW + " WHERE p.id=?", pid)


def invalidate(db, pid, end=None):
    db.run(
        "UPDATE pickup_tokens SET revoked=? WHERE pid=? AND used IS NULL AND revoked IS NULL",
        now(),
        pid,
    )
    db.run(
        "UPDATE overrides SET status='CANCELLED' WHERE pid=? AND status IN ('APPROVED','PENDING')",
        pid,
    )
    db.run("DELETE FROM queue_entries WHERE pid=?", pid)
    if end:
        db.run(
            "UPDATE delegations SET status=?,ended=? WHERE pid=? AND ended IS NULL",
            end,
            now(),
            pid,
        )


def pause(db, pid, status):
    invalidate(db, pid, "REVOKED")
    db.run("DELETE FROM reservations WHERE pid=?", pid)
    db.run("UPDATE parcels SET status=? WHERE id=?", status, pid)


def expire(db):
    t = now()
    db.run("DELETE FROM queue_entries WHERE queued<=?", t - 1800)
    db.run("DELETE FROM reservations WHERE slot<=?", t - 900)
    for p in db.all(
        """SELECT id,carrier,deadline,reminded,status FROM parcels WHERE
 (status='READY' AND (deadline<=? OR (reminded=0 AND arrived<=?)))
 OR id IN (SELECT pid FROM delegations WHERE ended IS NULL AND expires<=?)
 OR id IN (SELECT pid FROM overrides WHERE status IN ('PENDING','APPROVED') AND expires<=?)
 ORDER BY id""" + db.lock,
        t,
        t - 86400,
        t,
        t,
    ):
        pid = p["id"]
        if db.one(
            "SELECT id FROM delegations WHERE pid=? AND ended IS NULL AND expires<=?",
            pid,
            t,
        ):
            event(db, pid, "System", p["carrier"] + " friend authorization expired")
            invalidate(db, pid, "EXPIRED")
        if db.run(
            "UPDATE overrides SET status='EXPIRED' WHERE pid=? AND status IN ('PENDING','APPROVED') AND expires<=?",
            pid,
            t,
        ):
            event(db, pid, "System", "Emergency request expired")
        if p["status"] == "READY" and p["deadline"] <= t:
            event(
                db,
                pid,
                "System",
                p["carrier"] + " parcel escalated after 48 hours. Admin review needed.",
            )
            pause(db, pid, "ESCALATED")
        elif not p["reminded"] and db.run(
            "UPDATE parcels SET reminded=1 WHERE id=? AND status='READY' AND arrived<=?",
            pid,
            t - 86400,
        ):
            event(
                db,
                pid,
                "System",
                p["carrier"] + " parcel has been waiting for 24 hours",
            )


def tick():
    with transaction() as db:
        expire(db)


init()
tick()


@asynccontextmanager
async def lifespan(app):
    scheduler = BackgroundScheduler(timezone="UTC")
    scheduler.add_job(tick, "interval", seconds=15, max_instances=1, coalesce=True)
    if push_config():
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
            supabase=bool(SUPA),
            university=CAMPUS_NAME,
            google=SUPA + "/auth/v1/authorize" if GOOGLE else None,
            push=push_config(),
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
    ident = str(data.get("id", "")).strip()
    pw = str(data.get("password", ""))
    if request and not DEMO:
        limit(("login", request.client.host if request.client else "global"), 15)
    if SUPA:
        try:
            if "auth_code" in data:
                verifier = data.get("code_verifier", "")
                auth_code = data["auth_code"]
                check(
                    GOOGLE
                    and isinstance(verifier, str)
                    and re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", verifier)
                    and isinstance(auth_code, str)
                    and 0 < len(auth_code) < 1024,
                    "Start Google sign-in again.",
                    401,
                )
                grant = "pkce"
                payload = {"auth_code": auth_code, "code_verifier": verifier}
            else:
                grant = "password"
                payload = {"email": ident, "password": pw}
            res = httpx.post(
                SUPA + "/auth/v1/token?grant_type=" + grant,
                headers={"apikey": os.environ["SUPABASE_PUBLISHABLE_KEY"]},
                json=payload,
                timeout=10,
            )
            check(res.is_success, "Invalid campus credentials.", 401)
            profile = res.json()["user"]
            check(
                profile.get("email_confirmed_at"),
                "Verify your campus email first.",
                403,
            )
            ident = profile["email"].lower()
            check(
                not DOMAINS or ident.rpartition("@")[2] in DOMAINS,
                "Use your university email address.",
                403,
            )
        except httpx.HTTPError:
            raise HTTPException(503, "Campus login service unavailable.")
    with transaction() as db:
        u = db.one(
            "SELECT * FROM users WHERE enabled=1 AND "
            + ("email=?" if SUPA else "id=?"),
            ident if SUPA else ident.upper(),
        )
        check(
            u
            and (
                bool(SUPA)
                or DEMO
                or (
                    u["password"]
                    and secrets.compare_digest(
                        u["password"], password(pw, u["password"].split(":")[0])
                    )
                )
            ),
            "Invalid credentials.",
            401,
        )
        key = secrets.token_urlsafe(32)
        db.run("DELETE FROM sessions WHERE until<=?", now())
        db.run(
            "INSERT INTO sessions VALUES(?,?,?)", digest(key), u["id"], now() + 28800
        )
        return dict(token=key)

@app.post("/api/auth/signup")
@app.post("/api/signup")
def signup(data: dict, request: Request = None):
    check(not SUPA, "Use campus SSO to sign in.")
    if request and not DEMO:
        limit(("signup", request.client.host if request.client else "global"), 15)
    uid = str(data.get("id", "")).strip().upper()
    name = str(data.get("name", "")).strip()
    role = str(data.get("role", "student")).strip().lower()
    pw = str(data.get("password", ""))
    check(re.fullmatch(r"[A-Z0-9_-]{2,30}", uid), "Campus ID must be 2–30 letters, digits, _ or -.")
    check(0 < len(name) <= 50, "Enter your full name (1–50 characters).")
    check(role in ("student", "security", "admin"), "Choose a valid role.")
    check(len(pw) >= 6, "Password must be at least 6 characters.")
    with transaction() as db:
        try:
            db.run(
                "INSERT INTO users(id,name,role,password) VALUES(?,?,?,?)",
                uid,
                name,
                role,
                password(pw),
            )
        except IntegrityError:
            raise HTTPException(409, "Campus ID already exists. Sign in instead.")
        audit(db, uid, "signup", uid + " · " + role)
        key = secrets.token_urlsafe(32)
        db.run("DELETE FROM sessions WHERE until<=?", now())
        db.run(
            "INSERT INTO sessions VALUES(?,?,?)", digest(key), uid, now() + 28800
        )
        return dict(token=key)
        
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


def eligible(p):
    check(
        p["status"] == "READY" and p["deadline"] > now(),
        "Parcel unavailable. Refresh the register.",
        409,
    )
    check(
        not p["friend"] or (p["accepted"] and p["expires"] > now()),
        "Friend authorization is pending or expired.",
        409,
    )
    return p["friend"] or p["owner"]


def handoff(db, u, p, data, token=None, override=None):
    pid = p["id"]
    who = eligible(p)
    name = student(db, who)["name"]
    check(
        data.get("checked") is True
        and data.get("student") == who
        and data.get("id") == pid,
        "Confirm the collector's physical campus ID.",
    )
    if override:
        check(
            db.run(
                "UPDATE overrides SET status='USED' WHERE id=? AND pid=? AND guard=? AND uid=? AND status='APPROVED' AND expires>? AND reviewer<>guard",
                override,
                pid,
                u["id"],
                who,
                now(),
            )
            == 1,
            "No valid approval.",
            409,
        )
    else:
        check(
            db.run(
                "UPDATE pickup_tokens SET used=? WHERE id=? AND uid=? AND valid>? AND revoked IS NULL AND used IS NULL",
                now(),
                token,
                who,
                now(),
            )
            == 1,
            "Pass is no longer valid.",
            409,
        )
    method = "OVERRIDE" if override else "FRIEND" if p["friend"] else "SELF"
    check(
        db.run(
            "UPDATE parcels SET status='COLLECTED' WHERE id=? AND status='READY' AND deadline>?",
            pid,
            now(),
        )
        == 1,
        "Already collected or unavailable.",
        409,
    )
    db.run(
        "INSERT INTO collections VALUES(?,?,?,?,?,?,?)",
        pid,
        who,
        u["id"],
        now(),
        method,
        token,
        override,
    )
    event(
        db,
        pid,
        u["id"],
        f"{p['carrier']} parcel collected by {name} ({who}) · {method.lower()}",
    )
    invalidate(db, pid, "USED")
    db.run("DELETE FROM reservations WHERE pid=?", pid)
    return {"collected": True}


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
        if data.get("device"):
            db.run(
                "DELETE FROM devices WHERE uid=? AND token=?",
                uid,
                field("device", 4096),
            )
        return {}
    if action == "state":
        return state(db, u)
    if action == "seen":
        db.run(
            "UPDATE users SET seen=(SELECT coalesce(max(id),0) FROM events) WHERE id=?",
            uid,
        )
        return {}
    if action == "subscribe":
        check(push_config(), "Push is not configured.")
        db.run(
            "INSERT INTO devices VALUES(?,?) ON CONFLICT(token) DO UPDATE SET uid=excluded.uid",
            field("device", 4096),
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
    if action in ("audit", "users", "create", "toggle", "point"):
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
            check(not SUPA or email and "@" in email, "Enter a verified campus email.")
            pw = None if SUPA or DEMO else field("password", 128)
            check(not pw or len(pw) >= 12, "Use at least 12 characters.")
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
        else:
            check(target != uid, "Cannot disable your own account.")
            user = db.one("SELECT * FROM users WHERE id=?" + db.lock, target)
            check(user, "User not found.")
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
                db.run("DELETE FROM devices WHERE uid=?", target)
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
                    "UPDATE parcels SET status='READY',reminded=1,deadline=? WHERE id=?",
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
            actor = u["id"]
            if action in ("verify", "collect", "manual", "lookup", "override"):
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
