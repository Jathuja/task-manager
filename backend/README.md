# PlanNex Backend

Production-hardened FastAPI + MongoDB backend for PlanNex, a cross-platform task and project management platform (React web + Flutter mobile).

## Architecture & Directory Structure

```text
backend/
├── main.py                      # FastAPI app factory, lifespan, middleware, router wiring
├── core/
│   ├── config.py                # Validated Pydantic BaseSettings configuration
│   ├── database.py              # PyMongo AsyncMongoClient lifecycle, indexes, transaction helper
│   ├── exceptions.py            # Global FastAPI exception handlers preserving `detail`
│   ├── logging.py               # Structured logging, X-Request-ID correlation, secret redaction
│   ├── rate_limit.py            # Sliding-window (memory) & atomic MongoDB rate limiter
│   └── security.py              # Argon2id + legacy bcrypt hashing, JWT claims, session auth deps
├── schemas/                     # Request/response Pydantic models with strict validation
├── services/                    # Email (SMTP), avatar storage, auth, alerts/scheduler, activity, WS
├── routers/                     # HTTP & WebSocket routers (health, auth, users, tasks, projects, milestones, activity, alerts, analytics, ws)
├── migrations/
│   └── runner.py                # Idempotent legacy data migration & conflict detection CLI
├── scripts/
│   └── dev_seed.py              # Explicitly invoked local dev inspection script
├── tests/
│   ├── conftest.py              # Isolated test settings, fake email, real MongoDB fixtures
│   ├── unit/                    # Pure unit tests
│   └── integration/             # Real MongoDB & HTTP/WebSocket integration tests
├── Dockerfile
├── .dockerignore
├── .env.example
├── pyproject.toml
├── requirements.txt
└── requirements-dev.txt
```

## Prerequisites

- Python 3.13+
- MongoDB 7.0+ (local `mongod`, Docker Compose replica set `rs0`, or MongoDB Atlas)
- Docker & Docker Compose (for containerized dev/testing with MongoDB replica set + Mailpit)

## Environment Variables

Copy `backend/.env.example` to `backend/.env` and customize values (never commit `.env`).

Key variables:
- `APP_ENV`: `development`, `testing`, or `production`
- `DATABASE_URL`: MongoDB URI (required in `production`)
- `DATABASE_NAME`: MongoDB database name (default `task_manager`)
- `MONGODB_TLS`: optional boolean override (`true`/`false`); auto-enabled for `mongodb+srv://` or `tls=true`
- `JWT_SECRET_KEY`: CSPRNG secret (`>= 32` chars required in `production`; generate with `openssl rand -hex 32`)
- `ACCESS_TOKEN_EXPIRE_MINUTES` / `REFRESH_TOKEN_EXPIRE_DAYS`
- `PASSWORD_RESET_TOKEN_EXPIRE_MINUTES` / `EMAIL_VERIFICATION_TOKEN_EXPIRE_HOURS`
- `PUBLIC_BASE_URL` / `FRONTEND_URL` / `CORS_ALLOWED_ORIGINS` (comma-separated explicit origins; `*` is forbidden)
- `COOKIE_SAMESITE` (`lax` | `strict` | `none`) and `COOKIE_SECURE` (optional boolean override; auto-enabled in production or when `SameSite=None`)
- `WS_SESSION_RECHECK_SECONDS` (active-traffic session revocation recheck cadence in seconds)
- `GOOGLE_OAUTH_ENABLED`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`, `GOOGLE_MOBILE_CLIENT_IDS`
- `EMAIL_ENABLED`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_USE_TLS`, `SMTP_STARTTLS`, `SMTP_FROM_EMAIL`
- `UPLOAD_DIR`, `MAX_UPLOAD_SIZE_BYTES`, `MAX_IMAGE_WIDTH`, `MAX_IMAGE_HEIGHT`, `MAX_IMAGE_PIXELS`
- `DEADLINE_TIMEZONE` (IANA timezone name, e.g. `UTC`, `Asia/Kolkata`)
- `ALERT_SCHEDULER_ENABLED`, `ALERT_SCHEDULER_INTERVAL_SECONDS`
- `RATE_LIMIT_ENABLED`, `RATE_LIMIT_BACKEND` (`memory` or `mongodb`), `TRUST_PROXY_HEADERS`

## Local Development Setup

```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
# Edit .env with local DATABASE_URL and strong JWT_SECRET_KEY
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

API docs when running locally:
- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`
- OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`
- Liveness / Readiness: `GET /healthz`, `GET /readyz`

## Docker Setup (MongoDB Replica Set + Mailpit + Backend)

From the repository root:

```bash
docker compose config
docker compose build
docker compose up -d
docker compose ps
docker compose logs -f backend
```

Services started:
- `mongo`: MongoDB 7.0 initialized as single-node replica set `rs0` (enables real MongoDB multi-document transactions; not exposed publicly on host interfaces)
- `mailpit`: Local SMTP capture server (`127.0.0.1:1025` internal, web UI at `http://127.0.0.1:8025`)
- `backend`: Non-root Uvicorn API container on `http://127.0.0.1:8000` with persistent `backend_uploads` volume

## Google OAuth & Email Setup

- **Google OAuth (Web & Mobile):**
  1. Create Web and/or Mobile OAuth 2.0 Client IDs in Google Cloud Console.
  2. Add `${PUBLIC_BASE_URL}/auth/google/callback` as an Authorized redirect URI.
  3. Set `GOOGLE_OAUTH_ENABLED=true`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`, and any Flutter client IDs in `GOOGLE_MOBILE_CLIENT_IDS`.
- **Transactional Email:**
  - Local dev/Docker: use Mailpit (`EMAIL_ENABLED=true`, `SMTP_HOST=mailpit`, `SMTP_PORT=1025`).
  - Production: configure your SMTP relay with `SMTP_STARTTLS=true` (port 587) or `SMTP_USE_TLS=true` (port 465).

## Database Migrations & Legacy Data

Always take a backup (`mongodump`) before running migrations against a live database.

1. Dry-run inspection (no database writes):
   ```bash
   cd backend
   python -m migrations.runner --dry-run
   ```
2. Apply migration and create indexes (aborts index creation if duplicate conflicts exist):
   ```bash
   python -m migrations.runner --ensure-indexes
   ```
3. Legacy upload artifacts:
   - User-uploaded avatars should live on persistent storage (`UPLOAD_DIR` / `backend_uploads` volume) and are ignored by Git (`backend/uploads/*`).
   - Before pulling commits that untrack legacy files under `backend/uploads/`, copy any needed existing image files into your backup/persistent volume.

## Automated Testing & Quality Checks

Automated tests never use production credentials or production MongoDB Atlas databases; integration tests use `TEST_MONGODB_URL` (default `mongodb://127.0.0.1:27017`) with an isolated per-test database dropped on teardown.

```bash
cd backend
./venv/bin/python -m pip check
./venv/bin/python -m compileall -q . -x venv
./venv/bin/ruff check .
./venv/bin/ruff format --check .
./venv/bin/python -m pytest -v --cov=. --cov-report=term-missing
./venv/bin/pip-audit -r requirements.txt
```

## Render / Production Deployment Notes

- Run a single Uvicorn worker (`uvicorn main:app --host 0.0.0.0 --port $PORT --workers 1`) while using the in-memory WebSocket connection manager; horizontal multi-worker fanout requires an external pub/sub broker.
- Set `APP_ENV=production`, `TRUST_PROXY_HEADERS=true` (behind Render's reverse proxy), explicit `CORS_ALLOWED_ORIGINS` (HTTPS frontend origin), `PUBLIC_BASE_URL` (HTTPS backend URL), `FRONTEND_URL`, strong 32+ char `JWT_SECRET_KEY`, MongoDB Atlas `DATABASE_URL`, and SMTP credentials.
- Configure persistent disk mounted at `UPLOAD_DIR` if local disk avatar uploads are used in production.

## Security Considerations & Troubleshooting

- **Password hashing:** New passwords use Argon2id; legacy bcrypt hashes are verified safely (including >72-byte safety) and upgraded transparently on login.
- **Sessions:** Refresh tokens are rotated on every `/auth/refresh` call with reuse/replay detection and server-side revocation on `/auth/logout`, `/reset-password`, and password change.
- **WebSockets:** Connections require a single-use short-lived ticket from `POST /api/v1/alerts/ws-ticket` (or `Authorization: Bearer` header for native clients) plus `Origin` validation for browser clients.
- **Troubleshooting startup failure in production:** Check startup logs for `ConfigurationError` (missing `DATABASE_URL`, weak/placeholder `JWT_SECRET_KEY`, or wildcard `*` in `CORS_ALLOWED_ORIGINS`).
