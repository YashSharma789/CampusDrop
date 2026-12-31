"""Parcel state transitions, locking, handoff and audit. Call inside a transaction."""

import time
from fastapi import HTTPException


def now():
    return int(time.time())


def check(ok, msg, status=400):
    if not ok:
        raise HTTPException(status, msg)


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


VIEW = """SELECT p.*,o.name AS "ownerName",
 CASE WHEN p.status='HOLD' AND p.owner IS NOT NULL THEN
    (SELECT e.recipient FROM events e WHERE e.pid=p.id ORDER BY e.id LIMIT 1)=p.owner
    AND NOT EXISTS (SELECT 1 FROM audit_logs a WHERE a.pid=p.id AND a.action='correct')
 END AS original_recipient,d.id AS delegation,d.friend,d.expires,d.accepted_at AS accepted,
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
