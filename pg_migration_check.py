"""Run only against a disposable test database. Uses a unique schema."""

import os, tempfile, uuid
from pathlib import Path
from migrate import migrate
import storage

url = os.environ["PG_TEST_URL"]
os.environ.pop("DATABASE_URL", None)
with tempfile.TemporaryDirectory() as folder:
    os.environ.update(CAMPUS_DB=str(Path(folder) / "demo.db"), CAMPUS_MODE="demo")
    import app

    storage.PG_SCHEMA = "test_" + uuid.uuid4().hex
    migrate(app.DB, url)
    with storage.connect(url) as db:
        assert db.one("SELECT count(*) n FROM parcels")["n"] == 4
        assert (
            app.register(db, "SEC01", "ST101", "Post", "CHECK", "Main Gate", "C") == 5
        )
    print("Migration passed")
