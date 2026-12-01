import os
import sqlite3

from dotenv import load_dotenv

load_dotenv()

SCHEMA = """
CREATE TABLE IF NOT EXISTS servers (
    name      TEXT PRIMARY KEY,
    last_seen INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS metrics (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    server     TEXT NOT NULL,
    cpu        REAL NOT NULL,
    memory     REAL NOT NULL,
    disk       REAL NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS incidents (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    server      TEXT NOT NULL,
    metric      TEXT NOT NULL,
    value       REAL NOT NULL,
    opened_at   INTEGER NOT NULL,
    resolved_at INTEGER
);

CREATE INDEX IF NOT EXISTS idx_metrics_server ON metrics (server, id);

-- the database itself blocks a second open incident for the same problem
CREATE UNIQUE INDEX IF NOT EXISTS idx_one_open_incident
    ON incidents (server, metric) WHERE resolved_at IS NULL;
"""


def connect():
    url = os.getenv("TURSO_DATABASE_URL")

    if url:
        import turso_serverless

        return turso_serverless.connect(url, auth_token=os.getenv("TURSO_AUTH_TOKEN"))

    # no Turso URL set, so use a local SQLite file
    path = os.getenv("SQLITE_PATH", "serverwatch.db")
    return sqlite3.connect(path, check_same_thread=False)


def init_db():
    db = connect()
    try:
        db.executescript(SCHEMA)
        db.commit()
    finally:
        db.close()


def get_db():
    db = connect()
    try:
        yield db
    finally:
        db.close()


def fetch_all(db, sql, params=()):
    """Run a SELECT and return a list of dictionaries."""
    cursor = db.execute(sql, params)
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]
