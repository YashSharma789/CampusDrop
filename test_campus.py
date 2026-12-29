"""Isolated service tests. Run with python -m unittest -v."""

import unittest, tempfile, os
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from fastapi import HTTPException

folder = tempfile.TemporaryDirectory()
os.environ.pop("DATABASE_URL", None)
os.environ.pop("RENDER", None)
os.environ.pop("FCM_ACCOUNT_JSON", None)
os.environ.update(CAMPUS_MODE="demo", CAMPUS_DB=os.path.join(folder.name, "init.db"))
import app as server


class CampusTests(unittest.TestCase):
    def setUp(self):
        server.DB = os.getenv("PG_TEST_URL") or os.path.join(
            folder.name, self._testMethodName + ".db"
        )
        if os.getenv("PG_TEST_URL"):
            import storage, uuid

            storage.PG_SCHEMA = "test_" + uuid.uuid4().hex
        server.init()
        self.keys = {
            uid: server.login({"id": uid})["token"] for uid, *_ in server.ACCOUNTS
        }
        self.owner = "ST101"
        self.friend = "ST102"
        self.desk = "SEC01"

    def do(self, who, action, **data):
        return server.api(action, {"id": 4, **data}, self.keys[who])

    def reject(self, *args, **kwargs):
        with self.assertRaises(HTTPException):
            self.do(*args, **kwargs)

    def test_expected_privacy_edit_cancel(self):
        ref = self.do(self.owner, "expect", carrier="Amazon")["ref"]
        self.assertFalse(self.do(self.friend, "state")["expected"])
        self.reject(self.friend, "cancel_expected", ref=ref)
        self.reject(self.desk, "expect", carrier="Shop")
        self.reject(self.owner, "expect", ref=ref, carrier="Shop", eta="2026-02-30")
        new = self.do(
            self.owner,
            "expect",
            ref=ref,
            carrier="Shop",
            tracking="x-444",
            eta="2027-02-01",
        )["ref"]
        self.reject(self.owner, "expect", carrier="Shop", tracking="X-444")
        self.reject(self.owner, "cancel_expected", ref=ref)
        self.do(self.owner, "cancel_expected", ref=new)
        self.assertFalse(self.do(self.desk, "state")["expected"])

    def test_expected_receipt(self):
        original = self.do(self.owner, "state")["parcels"]
        ref = self.do(self.owner, "expect", carrier="Shop", tracking="CD-444")["ref"]
        self.assertEqual(self.do(self.owner, "state")["parcels"], original)
        d = dict(
            ref=ref,
            student=self.owner,
            carrier="Shop",
            tracking="CD-444",
            point="Main Gate",
            shelf="B",
            labelChecked=True,
        )
        self.reject(self.owner, "register", **d)
        for invalid in [
            dict(student=self.friend),
            dict(tracking="CD-445"),
            dict(labelChecked=False),
        ]:
            self.reject(self.desk, "register", **{**d, **invalid})
        self.assertEqual(len(self.do(self.owner, "state")["expected"]), 1)
        self.do(self.desk, "register", **d)
        self.reject(self.desk, "register", **d)
        self.assertFalse(self.do(self.owner, "state")["expected"])

    def test_expected_auto_match(self):
        for who in (self.owner, self.friend):
            self.do(who, "expect", carrier="Shop", tracking="CD-555")
        self.do(
            self.desk,
            "register",
            carrier="Shop",
            tracking="CD-555",
            student=self.owner,
            point="Main Gate",
            shelf="C",
        )
        self.assertFalse(self.do(self.owner, "state")["expected"])
        self.assertEqual(len(self.do(self.friend, "state")["expected"]), 1)

    def invite(self):
        self.do(self.owner, "invite", student=self.friend, minutes=15)
        self.did = self.do(self.friend, "state")["parcels"][0]["delegation"]
        return self.do(self.friend, "state")["parcels"][0]["expires"]

    def test_friend_bound_pass_and_revocation(self):
        code = self.do(self.owner, "pass")["code"]
        exp = self.invite()
        self.reject(self.desk, "verify", code=code)
        self.reject(self.owner, "pass")
        self.reject(self.friend, "pass")
        self.reject("ST103", "accept", delegation=self.did)
        self.do(self.friend, "accept", delegation=self.did)
        other = self.do(self.friend, "pass")["code"]
        self.assertEqual(
            self.do(self.desk, "verify", code=other)["student"], self.friend
        )
        self.do(self.owner, "revoke", delegation=self.did)
        self.reject(self.desk, "collect", code=other, student=self.friend, checked=True)
        self.assertNotEqual(self.do(self.owner, "pass")["code"], code)

    def test_expiry(self):
        exp = self.invite()
        self.do(self.friend, "accept", delegation=self.did)
        with patch.object(server, "now", return_value=exp - 10):
            r = self.do(self.friend, "pass")
            self.assertEqual(r["valid"], exp)
        with patch.object(server, "now", return_value=exp):
            self.reject(self.desk, "verify", code=r["code"])
            self.reject(self.friend, "pass")
            self.do(self.owner, "pass")

    def test_duplicate_scan_and_wrong_id(self):
        code = self.do(self.owner, "pass")["code"]
        self.reject(self.desk, "collect", student=self.friend, code=code, checked=True)
        self.reject(self.desk, "collect", student=self.owner, code=code, checked=False)

        def attempt(n):
            try:
                self.do(
                    self.desk, "collect", student=self.owner, code=code, checked=True
                )
                return 1
            except HTTPException as e:
                self.assertEqual(e.status_code, 409)
                return 0

        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(attempt, range(4))), 1)
        self.reject(self.owner, "pass")

    def test_privacy_and_roles(self):
        self.reject("ST103", "pass")
        self.assertEqual(self.do("ST103", "state")["parcels"], [])
        self.reject(self.owner, "register")
        self.reject(self.desk, "pass")
        self.reject(self.friend, "invite", student="ST103", minutes=30)
        self.do(self.owner, "pass")
        for row in self.do(self.desk, "state")["parcels"]:
            self.assertNotIn("code", row)

    def test_registration_duplicate_and_dispute(self):
        data = dict(
            student=self.owner,
            carrier="Courier",
            tracking="CD0012",
            point="Main Gate",
            shelf="A2",
        )
        pid = self.do(self.desk, "register", **data)["pid"]
        self.reject(self.desk, "register", **data)
        self.do(self.owner, "report", id=pid, issue="Missing")
        self.reject(self.desk, "resolve", id=pid, resolution="Found")
        self.do("ADM01", "resolve", id=pid, resolution="Found")

    def test_slots_and_queue(self):
        t = (server.now() // 900 + 2) * 900
        self.do(self.owner, "book", slot=t)
        self.do(self.owner, "join")
        self.assertEqual(self.do(self.owner, "state")["queues"]["Main Gate"], 1)
        with patch.object(server, "now", return_value=server.now() + 1801):
            server.tick()
            self.assertEqual(self.do(self.owner, "state")["queues"]["Main Gate"], 0)
        self.do(self.owner, "book", slot=0)

    def test_logout(self):
        self.do(self.owner, "logout")
        self.reject(self.owner, "state")

    def test_password_mode(self):
        with patch.object(server, "DEMO", False):
            self.assertFalse(server.config()["accounts"])
            with server.transaction() as db:
                db.execute(
                    "UPDATE users SET password=? WHERE id=?",
                    (server.password("test passphrase"), self.owner),
                )
            with self.assertRaises(HTTPException):
                server.login({"id": self.owner})
            self.assertIn(
                "token", server.login({"id": self.owner, "password": "test passphrase"})
            )

    def request_override(self, who="ST101"):
        self.do(
            self.desk,
            "override",
            student=who,
            reason="Phone battery empty",
            checked=True,
        )
        return self.do("ADM01", "state")["parcels"][0]["override_id"]

    def test_manual_vs_qr_race(self):
        code = self.do(self.owner, "pass")["code"]
        oid = self.request_override()
        self.reject(self.desk, "approve", override_id=oid)
        self.reject(
            self.desk, "manual", override_id=oid, student=self.owner, checked=True
        )
        self.do("ADM01", "approve", override_id=oid)

        def compete(action):
            try:
                self.do(
                    self.desk,
                    action,
                    code=code,
                    student=self.owner,
                    checked=True,
                    override_id=oid,
                )
                return 1
            except HTTPException as err:
                self.assertEqual(err.status_code, 409)
                return 0

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(compete, ["manual", "collect"])), 1)
        with server.transaction() as db:
            self.assertEqual(
                db.one("SELECT COUNT(*) n FROM collections WHERE pid=4")["n"], 1
            )
            self.assertTrue(
                db.one("SELECT 1 FROM audit_logs WHERE action='manual request'")
            )

    def test_override_revoked_before_handoff(self):
        self.invite()
        self.do(self.friend, "accept", delegation=self.did)
        oid = self.request_override(self.friend)
        self.do("ADM01", "approve", override_id=oid)
        self.do(self.owner, "revoke", delegation=self.did)
        self.reject(
            self.desk, "manual", override_id=oid, student=self.friend, checked=True
        )
        self.do(self.owner, "pass")

    def test_rejection_and_expired_approval(self):
        oid = self.request_override()
        self.do("ADM01", "reject", override_id=oid)
        self.reject(
            self.desk, "manual", override_id=oid, student=self.owner, checked=True
        )
        oid = self.request_override()
        self.do("ADM01", "approve", override_id=oid)
        with patch.object(server, "now", return_value=server.now() + 601):
            self.reject(
                self.desk, "manual", override_id=oid, student=self.owner, checked=True
            )

    def test_escalation_and_return(self):
        t = server.now()
        for delta in [86400, 172800]:
            with patch.object(server, "now", return_value=t + delta):
                server.tick()
                server.tick()
        with server.transaction() as db:
            self.assertEqual(
                db.one("SELECT COUNT(*) n FROM events WHERE actor='System' AND pid=4")[
                    "n"
                ],
                2,
            )
            self.assertEqual(
                db.one("SELECT status FROM parcels WHERE id=4")["status"], "ESCALATED"
            )
        self.reject(self.owner, "pass")
        self.do("ADM01", "return", reason="Confirmed return", checked=True)
        self.reject("ADM01", "release", reason="Late", checked=True)
        self.reject(self.owner, "pass")

    def test_unknown_correction_and_hold(self):
        pid = self.do(
            self.desk,
            "register",
            unknown=True,
            carrier="Local",
            tracking="UNKNOWN99",
            point="Main Gate",
            shelf="X",
        )["pid"]
        self.reject(self.owner, "pass", id=pid)
        self.do("ADM01", "correct", id=pid, student=self.owner, reason="Matched ID")
        self.reject(self.owner, "pass", id=pid)
        self.do("ADM01", "release", id=pid, checked=True, reason="Desk checked")
        code = self.do(self.owner, "pass", id=pid)["code"]
        self.do(self.owner, "report", id=pid, issue="Not mine")
        self.reject(self.desk, "verify", code=code)
        self.reject("ADM01", "release", id=pid, checked=True, reason="Issue pending")
        self.do("ADM01", "resolve", id=pid, resolution="Closed")
        self.do("ADM01", "release", id=pid, checked=True, reason="Resolved")
        self.reject(self.desk, "verify", code=code)

    def test_credentials_and_audit(self):
        code = self.do(self.owner, "pass")["code"]
        self.reject(self.desk, "verify", code="wrong")
        logs = self.do("ADM01", "audit")["logs"]
        self.assertTrue(any(x["action"] == "denied verify" for x in logs))
        self.assertNotIn(code, str(logs))
        self.reject(self.owner, "audit")
        with server.transaction() as db:
            self.assertNotEqual(
                code, db.one("SELECT digest FROM pickup_tokens WHERE pid=4")["digest"]
            )
        self.do("ADM01", "toggle", student="ST103")
        self.reject("ST103", "state")

    def test_sixth_slot_is_rejected(self):
        t = (server.now() // 900 + 1) * 900
        for i in range(6):
            pid = self.do(
                self.desk,
                "register",
                student=self.owner,
                carrier="Local",
                tracking="BOX" + str(i),
                point="Main Gate",
                shelf="A",
            )["pid"]
            if i < 5:
                self.do(self.owner, "book", id=pid, slot=t)
            else:
                self.reject(self.owner, "book", id=pid, slot=t)

    def test_google_login(self):
        import httpx

        with server.transaction() as db:
            db.run(
                "UPDATE users SET email=? WHERE id=?", "member@example.org", self.owner
            )
        with patch.multiple(
            server,
            SUPA="https://example.org",
            GOOGLE=True,
            DOMAINS={"example.org"},
            DEMO=False,
        ), patch.dict(os.environ, SUPABASE_PUBLISHABLE_KEY="test"), patch.object(
            server.httpx, "post"
        ) as mock:
            data = {"auth_code": "one-use-code", "code_verifier": "x" * 64}
            mock.return_value = httpx.Response(
                200,
                json={
                    "user": {"email": "member@example.org", "email_confirmed_at": "yes"}
                },
            )
            key = server.login(data)["token"]
            self.assertEqual(server.api("state", {}, key)["user"]["id"], self.owner)
            self.assertTrue(mock.call_args.args[0].endswith("grant_type=pkce"))
            self.assertEqual(mock.call_args.kwargs["json"], data)
            with self.assertRaises(HTTPException):
                server.login({**data, "code_verifier": "short"})
            for email in ["wrong@example.org", "member@outsider.org"]:
                mock.return_value = httpx.Response(
                    200, json={"user": {"email": email, "email_confirmed_at": "yes"}}
                )
                with self.assertRaises(HTTPException):
                    server.login(data)
            mock.return_value = httpx.Response(400, json={})
            with self.assertRaises(HTTPException):
                server.login(data)

    def test_supabase_account_mapping(self):
        import httpx

        with server.transaction() as db:
            db.run(
                "UPDATE users SET email=? WHERE id=?", "demo@example.org", self.owner
            )
        with patch.object(server, "SUPA", "https://example.org"), patch.dict(
            os.environ, SUPABASE_PUBLISHABLE_KEY="test"
        ), patch.object(server.httpx, "post") as mock:
            mock.return_value = httpx.Response(
                200,
                json={
                    "user": {"email": "demo@example.org", "email_confirmed_at": "yes"}
                },
            )
            key = server.login({"id": "demo@example.org", "password": "test"})["token"]
            self.assertEqual(server.api("state", {}, key)["user"]["id"], self.owner)
            mock.return_value = httpx.Response(
                200, json={"user": {"email": "demo@example.org"}}
            )
            with self.assertRaises(HTTPException):
                server.login({"id": "demo@example.org"})

    def test_push_outbox(self):
        import tasks
        from unittest.mock import Mock

        with server.transaction() as db:
            db.run("INSERT INTO devices VALUES(?,?)", "fake", self.owner)
        with patch.object(
            tasks, "push_config", return_value={"id": "sample"}
        ), patch.object(
            tasks,
            "credentials",
            return_value=Mock(valid=True, token="x", project_id="test"),
        ), patch.object(
            tasks.httpx, "post", return_value=Mock(status_code=200, is_success=True)
        ) as send:
            tasks.deliver(server.DB)
            self.assertTrue(send.called)
            n = send.call_count
            tasks.deliver(server.DB)
            self.assertEqual(send.call_count, n)

    def test_public_push_settings(self):
        import json

        web = {
            k: "public"
            for k in ("apiKey", "projectId", "messagingSenderId", "appId", "vapidKey")
        }
        with patch.dict(
            os.environ,
            FCM_ACCOUNT_JSON="secret",
            FCM_WEB_JSON=json.dumps({**web, "private_key": "secret"}),
        ):
            self.assertEqual(server.config()["push"], web)

    def test_rest_api(self):
        from fastapi.testclient import TestClient

        client = TestClient(server.app)
        headers = {"Authorization": self.keys[self.owner]}
        admin = {"Authorization": self.keys["ADM01"]}
        self.assertEqual(client.get("/health").status_code, 200)
        self.assertEqual(
            client.get("/api/admin/analytics", headers=headers).status_code, 403
        )
        self.assertEqual(
            client.get("/api/auth/me", headers=headers).json()["id"], self.owner
        )
        self.assertEqual(client.get("/api/parcels/4", headers=headers).status_code, 200)
        self.assertEqual(
            client.post(
                "/api/disputes", headers=headers, json={"id": 4, "issue": "Missing"}
            ).status_code,
            200,
        )
        issue = client.get("/api/parcels/4", headers=admin).json()["dispute"]
        self.assertEqual(
            client.post(
                f"/api/disputes/{issue}/resolve",
                headers=admin,
                json={"resolution": "Located"},
            ).status_code,
            200,
        )
        self.assertEqual(client.get("/openapi.json").status_code, 200)
        client.close()
