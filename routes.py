"""REST views over the same role-checked command handlers used by the dashboard."""

from fastapi import Header, HTTPException


def install(app, command):
    def endpoint(action, has_id):
        def plain(data: dict = {}, authorization: str = Header("")):
            return command(action, data, authorization)

        def by_id(id: int, data: dict = {}, authorization: str = Header("")):
            if action in (
                "accept",
                "decline",
                "revoke",
                "approve",
                "reject",
                "resolve",
            ):
                field = (
                    "dispute"
                    if action == "resolve"
                    else (
                        "delegation"
                        if action in ("accept", "decline", "revoke")
                        else "override_id"
                    )
                )
                row = next(
                    (
                        p
                        for p in command("state", {}, authorization)["parcels"]
                        if p.get(field) == id
                    ),
                    None,
                )
                if not row:
                    raise HTTPException(404, "Inactive request.")
                return command(
                    action, {**data, "id": row["id"], field: id}, authorization
                )
            return command(action, {**data, "id": id}, authorization)

        return by_id if has_id else plain

    for path, a in {
        "auth/logout": "logout",
        "parcels": "register",
        "delegations": "invite",
        "delegations/{id}/accept": "accept",
        "delegations/{id}/decline": "decline",
        "delegations/{id}/revoke": "revoke",
        "pickups/generate-qr": "pass",
        "pickups/verify": "verify",
        "pickups/collect": "collect",
        "pickups/override": "override",
        "overrides/{id}/approve": "approve",
        "overrides/{id}/reject": "reject",
        "pickups/manual": "manual",
        "disputes": "report",
        "disputes/{id}/resolve": "resolve",
    }.items():
        app.post("/api/" + path, name=a)(endpoint(a, "{" in path))

    def read(path):
        def get(authorization: str = Header("")):
            if path == "admin/audit-logs":
                return command("audit", {}, authorization)
            s = command("state", {}, authorization)
            if path.startswith("admin/") and s["user"]["role"] != "admin":
                raise HTTPException(403, "Admin only")
            rows = s["parcels"]
            if path == "auth/me":
                return s["user"]
            if path == "parcels":
                return rows
            if path == "parcels/history":
                return [p for p in rows if p["collected"] or p["returned"]]
            if path == "delegations/requests":
                return [p for p in rows if p["friend"]]
            if path == "admin/escalations":
                return [p for p in rows if p["status"] == "ESCALATED"]
            return {
                k: sum(p["status"] == k for p in rows)
                for k in ("READY", "HOLD", "ESCALATED", "COLLECTED", "RETURNED")
            }

        return get

    for path in [
        "auth/me",
        "parcels",
        "parcels/history",
        "delegations/requests",
        "admin/escalations",
        "admin/analytics",
        "admin/audit-logs",
    ]:
        app.get("/api/" + path, name=path)(read(path))

    @app.get("/api/parcels/{id}")
    def parcel(id: int, authorization: str = Header("")):
        for p in command("state", {}, authorization)["parcels"]:
            if p["id"] == id:
                return p
        raise HTTPException(404, "Unknown parcel")
