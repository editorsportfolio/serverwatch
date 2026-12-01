# ServerWatch

A small server monitoring and incident management system.
A Python agent sends health readings over HTTP to a FastAPI backend, which stores them
in Turso (or local SQLite) and opens and resolves incidents.

```
agent.py  --HTTP-->  FastAPI (app.py)  --SQL-->  Turso / SQLite
```

## Features
- CPU load, memory and disk readings from Linux
- Incident opens after 3 high readings in a row (above 90%) and resolves on a normal one
- Database index allows only one open incident per server and metric
- Online / offline status (offline after 30 seconds of silence, checked when you ask)
- Per-server report using SQL aggregation
- API key on every endpoint except `/health`

## Run with Docker
1. Copy `.env.example` to `.env` and set `API_KEY` (letters and numbers is easiest).
2. `docker compose up --build`
3. Open http://127.0.0.1:8000/docs, click **Authorize** and paste the key.

`db-server` sends a fake disk value of 95, so a disk incident appears after about 15 seconds
(longer with a slow cloud database).
Try `docker compose stop web-server`, wait 30 seconds, then call `GET /servers`.

## Run without Docker
```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app:app
python agent.py                    # second terminal, same virtual environment
```
Both read `.env`. The agent reads real values only on Linux. On Windows or macOS,
set `FAKE_CPU`, `FAKE_MEMORY` and `FAKE_DISK` in `.env`.

## Turso
Put `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN` in `.env`.
Without them a local file is used. In Docker that data is lost when the container is removed.

## Tests
```bash
python -m unittest -v
```
Tests use a temporary SQLite file, never Turso.

## API
| Method | Path | Use |
|---|---|---|
| GET | `/health` | API is running |
| POST | `/metrics` | agent sends a reading |
| GET | `/servers` | servers and status |
| GET | `/servers/{name}/metrics` | recent history |
| GET | `/incidents?open_only=true` | latest 100 incidents |
| GET | `/report` | averages and incident counts |

## Limits
- One shared API key, so any key holder can send data for any server name
- Plain HTTP: keep it local, or add HTTPS before using it over a network
- No notifications, and going offline does not create an incident
- Old readings are never deleted
- Inside Docker, readings describe the container environment, not a separate physical server
- CPU value is load average based, not exact CPU usage
