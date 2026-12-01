import os
import secrets
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field

from database import fetch_all, get_db, init_db

# an incident opens after this many high readings in a row
READINGS_TO_OPEN = 3
LIMITS = {"cpu": 90, "memory": 90, "disk": 90}
OFFLINE_AFTER = 30  # seconds without any report


class Metrics(BaseModel):
    server: str = Field(min_length=1, max_length=50, pattern=r"^[A-Za-z0-9_-]+$")
    cpu: float = Field(ge=0, le=1000)  # load can go above 100%
    memory: float = Field(ge=0, le=100)
    disk: float = Field(ge=0, le=100)


api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def check_api_key(key: str = Depends(api_key_header)):
    expected = os.getenv("API_KEY")
    if not expected or not key or not secrets.compare_digest(key.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Invalid API key")


@asynccontextmanager
async def lifespan(app):
    if not os.getenv("API_KEY"):
        raise RuntimeError("Set API_KEY before starting the app")
    init_db()
    yield


app = FastAPI(title="ServerWatch", lifespan=lifespan)
protected = [Depends(check_api_key)]


def update_incident(db, server, metric, now):
    limit = LIMITS[metric]
    # 'metric' only comes from LIMITS, never from the user, so the f-string is safe
    rows = db.execute(
        f"SELECT {metric} FROM metrics WHERE server = ? ORDER BY id DESC LIMIT ?",
        (server, READINGS_TO_OPEN),
    ).fetchall()
    values = [row[0] for row in rows]
    latest = values[0]

    if latest <= limit:
        db.execute(
            "UPDATE incidents SET resolved_at = ? "
            "WHERE server = ? AND metric = ? AND resolved_at IS NULL",
            (now, server, metric),
        )
    elif len(values) == READINGS_TO_OPEN and all(v > limit for v in values):
        # OR IGNORE: do nothing if this incident is already open
        db.execute(
            "INSERT OR IGNORE INTO incidents (server, metric, value, opened_at) "
            "VALUES (?, ?, ?, ?)",
            (server, metric, latest, now),
        )


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/metrics", status_code=201, dependencies=protected)
def add_metrics(data: Metrics, db=Depends(get_db)):
    now = int(time.time())

    # add the server the first time, update last_seen after that
    db.execute(
        "INSERT INTO servers (name, last_seen) VALUES (?, ?) "
        "ON CONFLICT(name) DO UPDATE SET last_seen = excluded.last_seen",
        (data.server, now),
    )
    db.execute(
        "INSERT INTO metrics (server, cpu, memory, disk, created_at) VALUES (?, ?, ?, ?, ?)",
        (data.server, data.cpu, data.memory, data.disk, now),
    )
    for metric in LIMITS:
        update_incident(db, data.server, metric, now)

    db.commit()  # everything above is saved together
    return {"message": "saved"}


@app.get("/servers", dependencies=protected)
def list_servers(db=Depends(get_db)):
    servers = fetch_all(db, "SELECT name, last_seen FROM servers ORDER BY name")
    now = int(time.time())

    for server in servers:
        silent_for = now - server["last_seen"]
        server["status"] = "online" if silent_for <= OFFLINE_AFTER else "offline"
    return servers


@app.get("/servers/{name}/metrics", dependencies=protected)
def server_history(name: str, limit: int = Query(20, ge=1, le=100), db=Depends(get_db)):
    if not db.execute("SELECT 1 FROM servers WHERE name = ?", (name,)).fetchone():
        raise HTTPException(status_code=404, detail="Server not found")

    return fetch_all(
        db,
        "SELECT cpu, memory, disk, created_at FROM metrics "
        "WHERE server = ? ORDER BY id DESC LIMIT ?",
        (name, limit),
    )


@app.get("/incidents", dependencies=protected)
def list_incidents(open_only: bool = False, db=Depends(get_db)):
    sql = "SELECT * FROM incidents"
    if open_only:
        sql += " WHERE resolved_at IS NULL"
    return fetch_all(db, sql + " ORDER BY id DESC LIMIT 100")


@app.get("/report", dependencies=protected)
def report(db=Depends(get_db)):
    # averages cover all saved readings
    return fetch_all(
        db,
        """
        SELECT server,
               COUNT(*) AS readings,
               ROUND(AVG(cpu), 2) AS avg_cpu,
               ROUND(AVG(memory), 2) AS avg_memory,
               MAX(disk) AS max_disk,
               (SELECT COUNT(*) FROM incidents i WHERE i.server = m.server) AS incidents
        FROM metrics m
        GROUP BY server
        ORDER BY server
        """,
    )
