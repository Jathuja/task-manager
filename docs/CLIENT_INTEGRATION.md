# PlanNex Client Integration & Security Guide

This document records the backend API contracts and client security behavior for React (`frontend/`) and Flutter (`mobile/`).

> Status: React integration is present in `main`. Flutter's core authentication, profile, task-description, API configuration, and appearance work is implemented on `feature/plannex-advanced-enhancements` and is not yet merged. Google provider credentials and production app-link domains remain external configuration. Workspaces, offline synchronization, push delivery, and several other advanced product features are still outstanding.

## 1. Security Contracts

The following security fixes reject insecure legacy flows. React integration is present in `main`; Flutter status for the current unmerged mobile milestone is recorded in each subsection.

### 1.1 Email Verification Required Before Login (New Accounts)
- **Backend behavior:** `POST /register` creates accounts with `email_verified: false` and sends a verification email containing `{FRONTEND_URL}/verify-email?token=<token>`. `POST /login` returns `403 Forbidden` until email ownership is verified via `POST /auth/verify-email`. `GET /auth/verify-email?token=...` safely redirects to `{FRONTEND_URL}/verify-email?token=...` **without** consuming the single-use token so automated email link scanners/prefetchers cannot burn verification links.
- *(Existing legacy users migrated with `legacy_unverified: true` can still log in without lockout while `email_verified` remains `false`.)*
- **React status:** Verification routing, interactive confirmation, verification-pending registration, and resend support are implemented.
- **Flutter status:** Implemented on the enhancement branch. Registration stops at a verification-pending screen; resend and explicit token confirmation use the backend endpoints.

### 1.2 Password Complexity Policy
- **Backend behavior:** Registration, password reset, and password updates require 8–128 characters containing at least one letter and one digit (and not containing the username or email local-part).
- **Flutter status:** Implemented on the enhancement branch with 8-128 character, letter/digit, and username/email-local-part checks; the backend remains authoritative.

### 1.3 Google OAuth Flow & Removal of Unauthenticated Config/Demo Endpoints
- **Removed insecure endpoints:**
  - `POST /auth/google/configure` (previously wrote secrets directly to `.env` without auth) — **removed**.
  - `GET /auth/google/demo` (previously allowed unauthenticated login) — **removed**.
- **Updated web OAuth callback contract:**
  - `GET /auth/google/login` sets an `HttpOnly` `plannex_oauth_tx` transaction cookie (`path=/auth/google`) and binds `state` + handoff `code` to that browser session.
  - `GET /auth/google/callback` no longer exposes JWTs in redirect URLs (`?token=...`). It validates `plannex_oauth_tx` and redirects to `{FRONTEND_URL}/auth/callback?code=<single_use_handoff_code>` (or `{FRONTEND_URL}/login?error=...`).
- **React status:** The removed configure/demo calls and cookie-bound single-use handoff exchange are implemented.
- **Flutter status:** The `google_sign_in` SDK, native ID-token login, and explicit account-link flow are implemented on the enhancement branch. Live sign-in awaits authorized Google client IDs, Android signing fingerprints, and iOS URL-scheme configuration.

### 1.4 Authenticated WebSockets (Ticket-Based Handshake)
- **Backend behavior:** `WS /ws/notifications/{user_id}` rejects unauthenticated connections (`1008`), rejects `?token=<jwt>` in URL query strings (`1008`), validates `Origin` against `CORS_ALLOWED_ORIGINS` (`1008`), and rejects user impersonation (`1008`).
- **React status:** Notification WebSockets obtain short-lived tickets and reconnect using authenticated sessions rather than URL access tokens.
- **Flutter status:** Mobile WebSocket synchronization is not implemented. Any future client must use a short-lived ticket or an Authorization header; never put access tokens in query strings.

### 1.5 Password Reset & Email Verification Links
- **Backend behavior:** `POST /forgot-password` emails `{FRONTEND_URL}/reset-password?token=<raw_token>` and `POST /reset-password` enforces single-use atomic consumption + revokes all sessions.
- **React status:** Reset-password routing submits the single-use token and new password to the backend.
- **Flutter status:** Forgot-password and token-bound reset screens are implemented on the enhancement branch. Android debug custom-scheme handling is present; production Android App Links and iOS Universal Links await the deployed domain's association files and entitlements.

### 1.6 Email Change & Profile Update Rules
- **Backend behavior:**
  - `PUT /users/update`: changing `email` to a *different* address requires `old_password` (for password accounts) and sets `pending_email` until verified via `POST /auth/verify-email` (sending the unchanged current email remains accepted as a no-op for `SettingsPage.tsx`).
  - `PUT /users/update`: rejects arbitrary external `profile_picture_url` values (must be `null`, unchanged, or the user's own uploaded file) and rejects `username` changes (`400`).
  - `PUT /users/update`: changing password revokes all active sessions (client should re-login or refresh).
- **React status:** The web client implements these profile contracts.
- **Flutter status:** Profile name/department/email updates, current-password confirmation, pending-email resend, password change/session clearing, and validated profile-picture upload/removal are implemented on the enhancement branch.

---

## 2. Preserved & Newly Completed API Endpoints

| Endpoint | Compatibility & Changes |
|---|---|
| `POST /register` | Returns `201 Created` (compatible with Axios & Dart `2xx`). Duplicate username/email returns `409`. |
| `POST /login` | Form-encoded `username` & `password`. Sets `HttpOnly` `plannex_refresh_token` cookie & `Cache-Control: no-store`. Browser calls (`X-Auth-Transport: cookie` or `Origin` header) omit `refresh_token` from JSON; native/JSON callers receive `refresh_token` in JSON. |
| `POST /auth/refresh` | **New.** Accepts `HttpOnly` `plannex_refresh_token` cookie (with `Origin` validation) or `{ refresh_token }` (JSON/mobile) and rotates refresh token (capped reuse history). |
| `POST /auth/logout` | **New.** Revokes current session (or `revoke_all: true` for all devices) and clears refresh cookie. |
| `POST /auth/verify-email`, `GET /auth/verify-email` | **New.** `POST` consumes verification/pending-email token; `GET` redirects to frontend `/verify-email` without burning single-use tokens. |
| `POST /auth/resend-verification` | **New.** Rate-limited verification resend. |
| `GET /auth/google/status`, `/login`, `/callback` | Preserved paths; callback binds `plannex_oauth_tx` cookie and issues `?code=` handoff code instead of `?token=`. |
| `POST /auth/google/exchange`, `/mobile`, `/link` | **New.** Single-use web handoff exchange, native mobile Google ID-token login, and authenticated account linking. |
| `GET /users/me`, `PUT /users/update`, `POST /users/profile-picture` | Preserved paths; `GET /uploads/{filename}` serves validated JPEG/PNG/WEBP avatars using `PUBLIC_BASE_URL`. |
| `GET/POST /api/v1/tasks`, `GET/PUT/DELETE /api/v1/tasks/{task_id}` | Preserved paths; supports both `int` and `str` IDs, partial updates preserve omitted fields, and responses include description, milestone ID, and stored creation time. |
| `PUT /api/v1/tasks/reorder` | **New.** Batch Kanban order + status update (`{ items: [{ id, order, status? }] }`). |
| `GET /api/v1/tasks/progress/{project_id}` | Preserved shape `[{ _id, total, completed }]`; validates project ownership. |
| `GET/POST /api/v1/projects`, `GET/PUT/DELETE /api/v1/projects/{project_id}` | Added single-project `GET`; atomic/recoverable deletion of tasks, milestones, and alerts; omitted-field preservation on `PUT`. |
| `GET/POST /api/v1/milestones`, `PUT/DELETE /api/v1/milestones/{milestone_id}` | Added `PUT` and full user/project ownership enforcement; deleting milestone detaches `milestone_id` from tasks. |
| `GET /api/v1/activity` | Preserved list response with optional `project_id`, `limit`, `skip`; enforces project ownership. |
| `GET /api/v1/alerts`, `PUT /{id}/read`, `DELETE /clear`, `DELETE /{id}`, `POST /ws-ticket` | Added individual dismissal `DELETE /api/v1/alerts/{id}` and `POST /ws-ticket`; alerts persist across disconnects and do not regenerate after dismissal. |
| `GET /analytics/monthly-tasks` | Preserved `[{ name, task, month, year }]` response using exact calendar-month math. |
| `GET /healthz`, `GET /readyz` | **New.** Liveness & MongoDB readiness probes. |

---

## 3. Remaining Client Work

- **Task ordering (React):** Update `KanbanBoard.tsx` `onDragEnd` to compute column indices and call `PUT /api/v1/tasks/reorder` so drag-and-drop card ordering persists across reloads.
- **Flutter milestone UI:** The task model preserves `milestone_id`, but a mobile milestone-management workflow is not yet implemented.
- **Refresh behavior:** Flutter securely persists rotated refresh tokens and single-flights authenticated `GET` retries. Mutations are intentionally not retried automatically when their outcome may be uncertain.
- **Shared workspaces, collaboration, offline synchronization, mobile push, and biometric unlocking:** Not implemented in Flutter yet.
- **Notification deletion (React):** Update `NotificationContext.tsx` `deleteNotif` to call `DELETE /api/v1/alerts/${id}` so dismissed notifications persist across refreshes.
- **API base URL:** Flutter supports `--dart-define=API_BASE_URL=...` and enforces HTTPS in release builds. React reads `import.meta.env.VITE_API_URL || import.meta.env.REACT_APP_API_URL`.
