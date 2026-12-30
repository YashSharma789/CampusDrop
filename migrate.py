"""One-way migration from a stopped CampusDrop v2 SQLite instance to empty PostgreSQL."""

import os, sqlite3, sys, time
from pathlib import Path
from storage import connect, schema

TABLES = [
    "users",
    "pickup_points",
    "parcels",
    "delegations",
    "pickup_tokens",
    "overrides",
    "collections",
    "disputes",
    "events",
    "audit_logs",
    "notifications",
]
SERIAL = set(TABLES) - {"users", "pickup_points", "collections"}


def migrate(source, url):
    if not url.startswith(("postgres://", "postgresql://", "postgresql+psycopg://")):
        raise ValueError("Set DATABASE_URL to an empty PostgreSQL database.")
    src = sqlite3.connect(Path(source).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        mode = src.execute("SELECT mode FROM instance").fetchone()[0]
        if mode != os.getenv("CAMPUS_MODE", "demo"):
            raise ValueError("CAMPUS_MODE must match the source.")
        with connect(url, True) as db:
            schema(db, mode == "demo")
            if any(db.one("SELECT 1 FROM " + t + " LIMIT 1") for t in TABLES):
                raise ValueError("Destination must be empty.")
            extra = ["reservations"]
            if src.execute(
                "SELECT 1 FROM sqlite_master WHERE name='expected_parcels'"
            ).fetchone():
                extra.append("expected_parcels")
            for table in TABLES + extra:
                rows = src.execute("SELECT * FROM " + table)
                cols = [c[0] for c in rows.description]
                values = ",".join("?" for _ in cols)
                for row in rows:
                    db.execute(
                        f"INSERT INTO {table} ({','.join(cols)}) VALUES({values})", row
                    )
                if table in SERIAL:
                    db.one(
                        f"SELECT setval(pg_get_serial_sequence('{table}','id'),COALESCE(MAX(id),1),MAX(id) IS NOT NULL) FROM {table}"
                    )
            t = int(time.time())
            db.run(
                "UPDATE pickup_tokens SET revoked=? WHERE used IS NULL AND revoked IS NULL",
                t,
            )
            db.run(
                "UPDATE overrides SET status='CANCELLED' WHERE status IN ('APPROVED','PENDING')"
            )
            db.run(
                "UPDATE delegations SET status='REVOKED',ended=? WHERE ended IS NULL", t
            )
            db.run("UPDATE users SET password=NULL WHERE password LIKE 'activate:%'")
            db.run("UPDATE notifications SET attempts=5 WHERE sent IS NULL")
            db.run(
                "INSERT INTO audit_logs(ts,actor,action,detail) VALUES(?,'System','migration','Reissue passes and delegations after migration')",
                t,
            )
    finally:
        src.close()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python migrate.py campus-v2.db")
    migrate(sys.argv[1], os.environ["DATABASE_URL"])
    print("Committed. Restart and sign in again.")
