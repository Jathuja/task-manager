# PlanNex Web Frontend

React + TypeScript web application for PlanNex.

## Environment Variables

Copy `frontend/.env.example` to `frontend/.env.local` for local development:

- `REACT_APP_API_URL`: Base URL of the PlanNex FastAPI backend (default `http://localhost:8000`, without trailing slash).

Use matching hostnames between frontend and backend (e.g., `http://localhost:3000` and `http://localhost:8000`) so `SameSite=Lax` `HttpOnly` refresh and OAuth transaction cookies are sent on browser requests.

## Security & Authentication Design

- JWT access tokens are kept strictly **in memory** (`localStorage` and `sessionStorage` are never used for tokens).
- Refresh tokens are managed via `HttpOnly` cookies (`plannex_refresh_token`) using `withCredentials: true` and `X-Auth-Transport: cookie`.
- Concurrent `401` responses share a single-flight `/auth/refresh` request coordinated across tabs with `BroadcastChannel`, `storage` events, and the Web Locks API (`navigator.locks`).
- Email verification (`/verify-email`) requires explicit `POST /auth/verify-email` confirmation so link-prefetch scanners do not burn tokens.
- Google OAuth callback (`/auth/callback`) exchanges single-use `?code=` handoff codes via `POST /auth/google/exchange`.
- Real-time notifications fetch a short-lived single-use ticket (`POST /api/v1/alerts/ws-ticket`) before opening WebSockets.

## Scripts

- `npm start`: Start CRA development server on `http://localhost:3000`.
- `CI=true npm test -- --watchAll=false`: Run React Testing Library unit/component suites.
- `CI=true npm run build`: Run TypeScript check, ESLint (warnings fail build in CI mode), and production bundle.
- `npm run build` output includes `public/_redirects`, and `frontend/Dockerfile` + `frontend/nginx.conf` configure SPA fallback routing for deep links (`/verify-email`, `/reset-password`, `/projects/:id`, etc.).
