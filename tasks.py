"""FCM HTTP v1 delivery of generic, non-sensitive prompts. One scheduler per deployment."""

import os, json, time, httpx
from functools import lru_cache
from storage import connect
from google.oauth2 import service_account
from google.auth.transport.requests import Request


def push_config():
    if not os.getenv("FCM_ACCOUNT_JSON"):
        return None
    public = json.loads(os.environ["FCM_WEB_JSON"])
    fields = (
        "apiKey",
        "authDomain",
        "projectId",
        "storageBucket",
        "messagingSenderId",
        "appId",
        "vapidKey",
    )
    if not all(
        public.get(k)
        for k in ("apiKey", "projectId", "messagingSenderId", "appId", "vapidKey")
    ):
        raise RuntimeError(
            "FCM_WEB_JSON needs the Firebase web config and public vapidKey."
        )
    return {k: public[k] for k in fields if k in public and isinstance(public[k], str)}


@lru_cache
def credentials():
    return service_account.Credentials.from_service_account_info(
        json.loads(os.environ["FCM_ACCOUNT_JSON"]),
        scopes=["https://www.googleapis.com/auth/firebase.messaging"],
    )


def deliver(path):
    if not push_config():
        return
    t = int(time.time())
    with connect(path) as db:
        batch = db.all(
            """SELECT n.id,n.uid,n.attempts FROM notifications n JOIN users u ON u.id=n.uid
  WHERE n.sent IS NULL AND n.attempts<5 AND n.next_try<=? AND u.enabled=1 ORDER BY n.id LIMIT 20"""
            + db.lock,
            t,
        )
        for n in batch:
            db.run(
                "UPDATE notifications SET attempts=attempts+1,next_try=? WHERE id=?",
                t + 60 * 2 ** n["attempts"],
                n["id"],
            )
            n["devices"] = db.all("SELECT token FROM devices WHERE uid=?", n["uid"])
    for n in batch:
        ok = True
        for d in n["devices"]:
            try:
                c = credentials()
                if not c.valid:
                    c.refresh(Request())
                res = httpx.post(
                    f"https://fcm.googleapis.com/v1/projects/{c.project_id}/messages:send",
                    headers={"Authorization": "Bearer " + c.token},
                    json={
                        "message": {
                            "token": d["token"],
                            "notification": {
                                "title": "CampusDrop",
                                "body": "A parcel update is available. Open your activity for details.",
                            },
                        }
                    },
                    timeout=5,
                )
                if res.status_code == 404:
                    with connect(path) as db:
                        db.run("DELETE FROM devices WHERE token=?", d["token"])
                elif not res.is_success:
                    ok = False
            except Exception:
                ok = False
        if ok:
            with connect(path) as db:
                db.run(
                    "UPDATE notifications SET sent=? WHERE id=?",
                    int(time.time()),
                    n["id"],
                )
