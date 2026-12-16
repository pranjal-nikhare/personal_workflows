# MI Server — Modular Multi-Workflow Backend

A modular FastAPI host designed to run multiple independent workflows under `workflows/`, mounted onto a single FastAPI entrypoint (`backend/main.py`).

The first workflow is **WFO / WFH Attendance** in `workflows/attendance/`, completely self-contained (API router, business logic, config, Postgres DB setup, tests, and standalone static frontend).

---

## Repository Structure

```text
.
├── backend/
│   ├── core/                     # Shared config, lazy DB registry, API key auth, workflow loader
│   └── main.py                   # FastAPI host entrypoint (mounts workflows/)
├── workflows/
│   ├── __init__.py               # Central workflow registry (register new workflows here)
│   └── attendance/               # Completely self-contained WFO/WFH attendance workflow
│       ├── __init__.py           # Exports WORKFLOW spec (/api/v1/attendance)
│       ├── config.py             # Attendance-specific settings
│       ├── enums.py
│       ├── models.py             # Isolated SQLAlchemy models (mi_attendance DB)
│       ├── schemas.py
│       ├── repository.py         # Local JSON + request-scoped Postgres repository
│       ├── service.py
│       ├── router.py
│       ├── init_db.py            # Standalone Postgres DB & table initializer
│       ├── frontend/             # Standalone static web UI (deployable anywhere)
│       └── tests/                # Attendance unit & HTTP ASGI tests
├── .env.example
└── pyproject.toml
```

---

## 1. Run the Backend

```bash
.venv/bin/uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

- Health check: `GET http://127.0.0.1:8000/health`
- Interactive API docs: `http://127.0.0.1:8000/docs`

---

## 2. Run the Attendance Frontend

```bash
python3 -m http.server 3000 -d workflows/attendance/frontend
```

Open `http://127.0.0.1:3000`. The `workflows/attendance/frontend/` folder has zero build steps and can be deployed independently to Vercel, Netlify, Cloudflare Pages, or any static host.

---

## 3. iPhone Shortcuts Setup

All Shortcut endpoints are zero-body `POST` requests on `/api/v1/attendance`:

- **Arrive at Office**: `POST http://<your-server-ip-or-domain>:8000/api/v1/attendance/check-in`
- **Leave Office**: `POST http://<your-server-ip-or-domain>:8000/api/v1/attendance/check-out`
- **One-Tap Toggle**: `POST http://<your-server-ip-or-domain>:8000/api/v1/attendance/toggle`

*(If `API_KEY` is set in `.env`, add header `X-API-Key: <your-api-key>`.)*

---

## 4. Attendance PostgreSQL Setup

To initialize the separate `mi_attendance` database and its tables (`attendance_days`, `office_sessions`):

```bash
.venv/bin/python -m workflows.attendance.init_db
```

Set `DB_ENABLED=true` in `.env` so the server uses PostgreSQL (`mi_attendance`); set `DB_ENABLED=false` to use local JSON storage (`.local_data/attendance.json`).

---

## 5. Run Attendance Tests

```bash
.venv/bin/python -m unittest discover -s workflows/attendance/tests -v
```

---

## 6. Adding Future Workflows

1. Create a new self-contained folder under `workflows/<workflow_name>/` with its own `router.py`, `service.py`, `models.py`, `config.py`, `frontend/` (if any), `tests/`, and `__init__.py` exporting a `WorkflowSpec` named `WORKFLOW`.
2. Add it to `get_workflows()` in `workflows/__init__.py`.
