# PlanNex Backend-to-Client Integration Guide

This document details the backend API contracts preserved for React (`frontend/`) and Flutter (`mobile/`), new capabilities added, and **security-related changes that require future React and Flutter client updates**.

> Note: The React web frontend (`frontend/`) has now been fully integrated with these hardened API contracts on `feature/frontend-completion-and-integration`. The Flutter client (`mobile/`) remains untouched and still requires the mobile updates listed below.

---

## 1. Security-Breaking Changes Requiring Client Updates

The following security fixes intentionally reject insecure legacy flows and **will require corresponding frontend/mobile updates** before those flows work end-to-end:

### 1.1 Email Verification Required Before Login (New Accounts)
- **Backend behavior:** `POST /register` creates accounts with `email_verified: false` and sends a verification email containing `{FRONTEND_URL}/verify-email?token=<token>`. `POST /login` returns `403 Forbidden` until email ownership is verified via `POST /auth/verify-email`. `GET /auth/verify-email?token=...` safely redirects to `{FRONTEND_URL}/verify-email?token=...` **without** consuming the single-use token so automated email link scanners/prefetchers cannot burn verification links.
- *(Existing legacy users migrated with `legacy_unverified: true` can still log in without lockout while `email_verified` remains `false`.)*
- **Required React changes:**
  - Add `/verify-email` route handling `token` query param and requiring an interactive `POST /auth/verify-email` confirmation with `{ token }`.
  - Update `Register.tsx` to instruct the user to check their email (instead of immediately expecting login to succeed) and add a "Resend verification email" UI calling `POST /auth/resend-verification` (`{ email }`).
- **Required Flutter changes:**
  - Update `AuthProvider.register()` (`mobile/lib/providers/auth_provider.dart`) so it does **not** immediately call `login(username, password)` after `register()`; instead navigate to a verification-pending screen with resend support (`POST /auth/resend-verification`).

### 1.2 Password Complexity Policy
- **Backend behavior:** Registration, password reset, and password updates require 8–128 characters containing at least one letter and one digit (and not containing the username or email local-part).
- **Required Flutter changes:** Update `RegisterScreen` hint/validator (`Minimum 6 characters` -> minimum 8 characters with at least one letter and one number).

### 1.3 Google OAuth Flow & Removal of Unauthenticated Config/Demo Endpoints
- **Removed insecure endpoints:**
  - `POST /auth/google/configure` (previously wrote secrets directly to `.env` without auth) — **removed**.
  - `GET /auth/google/demo` (previously allowed unauthenticated login) — **removed**.
- **Updated web OAuth callback contract:**
  - `GET /auth/google/login` sets an `HttpOnly` `plannex_oauth_tx` transaction cookie (`path=/auth/google`) and binds `state` + handoff `code` to that browser session.
  - `GET /auth/google/callback` no longer exposes JWTs in redirect URLs (`?token=...`). It validates `plannex_oauth_tx` and redirects to `{FRONTEND_URL}/auth/callback?code=<single_use_handoff_code>` (or `{FRONTEND_URL}/login?error=...`).
- **Required React changes:**
  - Remove `GoogleConfigModal.tsx` and `/auth/google/configure` / `/auth/google/demo` calls in `Login.tsx` and `Register.tsx`.
  - Update `AuthCallback.tsx` to read `code` from query params and `POST /auth/google/exchange` with `{ code }` (sending credentials/`withCredentials: true` and `X-Auth-Transport: cookie` so `plannex_oauth_tx` and `plannex_refresh_token` cookies apply cleanly and `refresh_token` stays out of JSON responses).
- **Required Flutter changes:**
  - Integrate `google_sign_in` on mobile and send the resulting Google ID token to `POST /auth/google/mobile` (`{ "id_token": "<google_id_token>" }`) with `GOOGLE_MOBILE_CLIENT_IDS` configured on the backend.

### 1.4 Authenticated WebSockets (Ticket-Based Handshake)
- **Backend behavior:** `WS /ws/notifications/{user_id}` rejects unauthenticated connections (`1008`), rejects `?token=<jwt>` in URL query strings (`1008`), validates `Origin` against `CORS_ALLOWED_ORIGINS` (`1008`), and rejects user impersonation (`1008`).
- **Required React changes:**
  - Update `NotificationContext.tsx` to first call `POST /api/v1/alerts/ws-ticket` (with `Authorization: Bearer <access_token>`) to obtain `{ ticket }`, then connect to `${WS_URL}/ws/notifications/${username}?ticket=${ticket}` (and reconnect on ticket refresh if closed).
- **Required Flutter changes:**
  - If adding WebSocket support in Flutter, either fetch a ticket via `POST /api/v1/alerts/ws-ticket` or pass `Authorization: Bearer <access_token>` header during WebSocket upgrade.

### 1.5 Password Reset & Email Verification Links
- **Backend behavior:** `POST /forgot-password` emails `{FRONTEND_URL}/reset-password?token=<raw_token>` and `POST /reset-password` enforces single-use atomic consumption + revokes all sessions.
- **Required React changes:**
  - Add `/reset-password` route in `App.tsx` with a `ResetPassword` page submitting `{ token, new_password }` to `POST /reset-password`.
- **Required Flutter changes:**
  - Add Forgot Password & Reset Password screens / deep-link handling if password reset is exposed in mobile.

### 1.6 Email Change & Profile Update Rules
- **Backend behavior:**
  - `PUT /users/update`: changing `email` to a *different* address requires `old_password` (for password accounts) and sets `pending_email` until verified via `POST /auth/verify-email` (sending the unchanged current email remains accepted as a no-op for `SettingsPage.tsx`).
  - `PUT /users/update`: rejects arbitrary external `profile_picture_url` values (must be `null`, unchanged, or the user's own uploaded file) and rejects `username` changes (`400`).
  - `PUT /users/update`: changing password revokes all active sessions (client should re-login or refresh).
- **Required React / Flutter changes:**
  - Prompt for `old_password` when changing email, display `pending_email` verification notice from `UserResponse`, and handle `401` after password change by signing in again.
  - Wire Flutter `ProfileScreen` `_showEditProfile` and `_showChangePassword` sheets (currently placeholders that don't submit to `AuthService.updateProfile`) and display `user.profilePictureUrl`.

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
| `GET/POST /api/v1/tasks`, `GET/PUT/DELETE /api/v1/tasks/{task_id}` | Preserved paths; now supports both `int` and `str` `task_id`, preserves omitted fields (including `milestone_id` for Flutter!), returns `milestone_id` & stored `created_at`. |
| `PUT /api/v1/tasks/reorder` | **New.** Batch Kanban order + status update (`{ items: [{ id, order, status? }] }`). |
| `GET /api/v1/tasks/progress/{project_id}` | Preserved shape `[{ _id, total, completed }]`; validates project ownership. |
| `GET/POST /api/v1/projects`, `GET/PUT/DELETE /api/v1/projects/{project_id}` | Added single-project `GET`; atomic/recoverable deletion of tasks, milestones, and alerts; omitted-field preservation on `PUT`. |
| `GET/POST /api/v1/milestones`, `PUT/DELETE /api/v1/milestones/{milestone_id}` | Added `PUT` and full user/project ownership enforcement; deleting milestone detaches `milestone_id` from tasks. |
| `GET /api/v1/activity` | Preserved list response with optional `project_id`, `limit`, `skip`; enforces project ownership. |
| `GET /api/v1/alerts`, `PUT /{id}/read`, `DELETE /clear`, `DELETE /{id}`, `POST /ws-ticket` | Added individual dismissal `DELETE /api/v1/alerts/{id}` and `POST /ws-ticket`; alerts persist across disconnects and do not regenerate after dismissal. |
| `GET /analytics/monthly-tasks` | Preserved `[{ name, task, month, year }]` response using exact calendar-month math. |
| `GET /healthz`, `GET /readyz` | **New.** Liveness & MongoDB readiness probes. |

---

## 3. Additional Future Client Improvements Recommended

- **Task status alignment (Flutter):** Update `AppConstants.statusInProgress` in `mobile/lib/core/constants/app_constants.dart` and `TaskModel.isInProgress` from `'inprogress'` to `'in-progress'` so mobile and web share canonical status strings (the backend already normalizes `'inprogress'` -> `'in-progress'`).
- **Task ordering (React):** Update `KanbanBoard.tsx` `onDragEnd` to compute column indices and call `PUT /api/v1/tasks/reorder` so drag-and-drop card ordering persists across reloads.
- **Refresh-token interceptor (React & Flutter):** Store `refresh_token` securely (`FlutterSecureStorage` on mobile; `HttpOnly` cookie or memory/refresh flow on web) and automatically retry once via `POST /auth/refresh` when receiving `401`.
- **Single-project detail & milestone support (React & Flutter):** `ProjectDetailsPage.tsx` can fetch `GET /api/v1/projects/${id}` directly; Flutter `TaskModel` can optionally include `milestone_id`.
- **Notification deletion (React):** Update `NotificationContext.tsx` `deleteNotif` to call `DELETE /api/v1/alerts/${id}` so dismissed notifications persist across refreshes.
- **Configurable API Base URL (React & Flutter):** Replace hardcoded `http://127.0.0.1:8000` in React with `process.env.REACT_APP_API_URL` (`ws://` / `wss://` derived dynamically) and use `--dart-define=API_BASE_URL=...` in Flutter.
