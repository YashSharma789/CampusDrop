"""SQLAlchemy Core transactions. Only trusted application SQL goes into Store."""

from contextlib import contextmanager
from functools import lru_cache
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

PG_SCHEMA = "campusdrop"


@lru_cache(maxsize=8)
def engine(path):
    if path.startswith(("postgresql://", "postgres://", "postgresql+psycopg://")):
        url = "postgresql+psycopg://" + path.split("://", 1)[1]
        return create_engine(
            url,
            pool_pre_ping=True,
            hide_parameters=True,
            connect_args={"prepare_threshold": None},
        )
    return create_engine(
        "sqlite:///" + path,
        poolclass=NullPool,
        connect_args={"timeout": 10},
        hide_parameters=True,
    )


class Store:
    def __init__(self, conn):
        self.conn = conn
        self.pg = conn.dialect.name == "postgresql"
        self.lock = " FOR UPDATE" if self.pg else ""

    def execute(self, sql, values=()):
        parts = sql.split("?")
        assert len(parts) == len(values) + 1
        query = parts[0] + "".join(
            ":p" + str(i) + part for i, part in enumerate(parts[1:])
        )
        r = self.conn.execute(
            text(query), {"p" + str(i): x for i, x in enumerate(values)}
        )
        return r.mappings() if r.returns_rows else r

    def one(self, sql, *args):
        return self.execute(sql, args).first()

    def all(self, sql, *args):
        return [dict(row) for row in self.execute(sql, args)]

    def run(self, sql, *args):
        return self.execute(sql, args).rowcount

    def add(self, sql, *args):
        return self.one(sql + " RETURNING id", *args)["id"]


@contextmanager
def connect(path, setup=False):
    with engine(path).begin() as conn:
        db = Store(conn)
        if db.pg:
            # Keep campus records outside Supabase's exposed public schema.
            if setup:
                conn.exec_driver_sql("CREATE SCHEMA IF NOT EXISTS " + PG_SCHEMA)
            conn.exec_driver_sql("SET LOCAL search_path TO " + PG_SCHEMA)
        else:
            conn.exec_driver_sql("PRAGMA foreign_keys=ON")
            conn.exec_driver_sql("BEGIN IMMEDIATE")
        yield db


def schema(db, demo):
    from pathlib import Path

    sql = Path(__file__).with_name("schema.sql").read_text()
    for statement in sql.replace("AUTO_ID", "SERIAL" if db.pg else "INTEGER").split(
        ";"
    ):
        if statement.strip():
            db.execute(statement)
    mode = "demo" if demo else "campus"
    db.run("INSERT INTO instance(id,mode) VALUES(1,?) ON CONFLICT DO NOTHING", mode)
    if db.one("SELECT mode FROM instance WHERE id=1")["mode"] != mode:
        raise RuntimeError("Demo and campus data require separate databases.")
