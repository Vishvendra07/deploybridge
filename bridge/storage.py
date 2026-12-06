from contextlib import contextmanager
from pathlib import Path
import os
import sqlite3

SCHEMA = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")


class Store:
    def __init__(self, dsn=None):
        self.dsn = dsn or os.getenv("DATABASE_URL", "data/deploybridge.sqlite")
        self.postgres = self.dsn.startswith(("postgres://", "postgresql://"))
        if not self.postgres:
            Path(self.dsn).parent.mkdir(parents=True, exist_ok=True)
        with self.transaction(write=True) as tx:
            if self.postgres:
                tx.execute("SELECT pg_advisory_xact_lock(752601)")
            for statement in SCHEMA.split(";"):
                if statement.strip():
                    tx.execute(statement)
            if self.postgres:
                tx.execute("ALTER TABLE webhook_inbox ADD COLUMN IF NOT EXISTS received_at TEXT NOT NULL DEFAULT ''")
            elif "received_at" not in {row["name"] for row in tx.execute("PRAGMA table_info(webhook_inbox)")}:
                tx.execute("ALTER TABLE webhook_inbox ADD COLUMN received_at TEXT NOT NULL DEFAULT ''")

    @contextmanager
    def transaction(self, write=False):
        if self.postgres:
            import psycopg
            from psycopg.rows import dict_row

            db = psycopg.connect(self.dsn, row_factory=dict_row)
        else:
            db = sqlite3.connect(self.dsn, timeout=15)
            db.row_factory = sqlite3.Row
        try:
            with db:
                if write and not self.postgres:
                    db.execute("BEGIN IMMEDIATE")
                yield Transaction(db, self.postgres)
        finally:
            db.close()


class Transaction:
    def __init__(self, db, postgres):
        self.db = db
        self.postgres = postgres

    def execute(self, sql, values=()):
        return self.db.execute(sql.replace("?", "%s") if self.postgres else sql, values)

    def lock_tenant(self, tenant):
        self.execute("INSERT INTO bridges(tenant) VALUES (?) ON CONFLICT DO NOTHING", (tenant,))
        if self.postgres:
            self.execute("SELECT tenant FROM bridges WHERE tenant = ? FOR UPDATE", (tenant,)).fetchone()
