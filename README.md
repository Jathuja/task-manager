# PlanNex — Personal Task & Project Management Platform

PlanNex is a cross-platform personal task, milestone, and project management application built with FastAPI, MongoDB, React + TypeScript, and Flutter.

## Architecture

- **Backend (`backend/`):** Python 3.13, FastAPI, Pydantic v2, PyMongo async driver, Argon2id/bcrypt password verification, short-lived JWT access tokens + rotating `HttpOnly` refresh cookies, PKCE Google OAuth 2.0 / OIDC with single-use handoff codes and browser transaction binding, SMTP email verification & password recovery, validated local avatar storage, deadline alert scheduler, and ticket-authenticated WebSockets.
- **Web Frontend (`frontend/`):** React 19, TypeScript, Tailwind CSS, Material UI, Axios (in-memory access tokens + single-flight `HttpOnly` cookie refresh + cross-tab Web Locks coordination), React Router v7, Recharts, React Big Calendar, and drag-and-drop Kanban.
- **Mobile App (`mobile/`):** Flutter & Dart (preserved unchanged; see [docs/CLIENT_INTEGRATION.md](docs/CLIENT_INTEGRATION.md) for remaining mobile sync items).

## Quick Start (Docker Compose)

Run MongoDB (single-node replica set `rs0`), Mailpit (local SMTP inbox), the FastAPI backend, and the Nginx-served React frontend:

```bash
docker compose config
docker compose up --build -d
```

- Web App: `http://127.0.0.1:3000`
- Backend API & Docs: `http://127.0.0.1:8000` / `http://127.0.0.1:8000/docs`
- Mailpit UI: `http://127.0.0.1:8025`

> Tip: When running locally outside Docker (`npm start` on `http://localhost:3000` + Uvicorn on `http://localhost:8000`), use matching hostnames (`localhost` for both or `127.0.0.1` for both) so `SameSite=Lax` auth cookies apply seamlessly.

## Local Development

### Backend

See [backend/README.md](backend/README.md) for full details.

```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
uvicorn main:app --reload --host localhost --port 8000
```

### Frontend

See [frontend/README.md](frontend/README.md) for full details.

```bash
cd frontend
cp .env.example .env.local
npm ci
npm start
```

## Automated Testing

- **Backend unit & MongoDB integration tests + lint:**
  ```bash
  cd backend
  ruff check . && ruff format --check .
  python -m pytest -v
  ```
- **Frontend unit & component tests + strict CI build:**
  ```bash
  cd frontend
  CI=true npm test -- --watchAll=false
  CI=true npm run build
  ```
- **Full-stack Playwright browser E2E suite:**
  ```bash
  python3 frontend/e2e/e2e_harness.py
  ```

## Additional Documentation

- [backend/README.md](backend/README.md) — Backend configuration, migrations, Docker, and deployment notes.
- [frontend/README.md](frontend/README.md) — Frontend environment, authentication model, and SPA deployment.
- [docs/CLIENT_INTEGRATION.md](docs/CLIENT_INTEGRATION.md) — API contracts and remaining Flutter integration notes.
