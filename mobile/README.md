# PlanNex Mobile

PlanNex Mobile is the Flutter client for the existing FastAPI service. It uses
Provider for application state, Flutter Secure Storage for refresh credentials,
and the shared backend API for account, task, project, and profile data.

## Requirements

- Flutter 3.47.2 or a compatible stable release
- Dart 3.13 or later
- A reachable PlanNex backend

Install dependencies and run the app:

```sh
flutter pub get
flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000
```

`10.0.2.2` is the Android emulator route to the host machine. For a physical
device, set `API_BASE_URL` to a host address reachable from that device. The
default Android emulator URL is `http://10.0.2.2:8000`; the default web and
other-platform development URL is `http://127.0.0.1:8000`.

Release builds reject non-HTTPS API URLs. Set the production endpoint at build
time, for example:

```sh
flutter build apk --release \
	--dart-define=API_BASE_URL=https://api.example.com
```

Do not disable TLS validation or ship production secrets in Dart defines.

## Authentication And Provider Setup

Native username/password login uses the backend's form-encoded `/login`
contract. The client stores only the rotating refresh token in secure storage;
access tokens remain in memory. New registrations remain on the verification
screen until the user confirms the emailed link. Password recovery and email
verification require an explicit confirmation in the app.

Google login and account linking use `POST /auth/google/mobile` and
`POST /auth/google/link`. Configure the backend's authorized mobile audience and
Google Cloud OAuth clients. Android OAuth registration must use the exact
application ID and authorized debug/release signing fingerprints. No Google
client secret belongs in this repository. For iOS, set the public
`GOOGLE_IOS_CLIENT_ID` Dart define and configure the reversed client ID in the
Runner build settings. Live provider sign-in requires those external OAuth
settings.

The app handles `verify-email` and `reset-password` links and validates tokens
with the backend. The Android debug build accepts the local `plannex://auth/`
scheme. Production Android App Links and iOS Universal Links additionally need
the authorized HTTPS host, Digital Asset Links file, Associated Domains
entitlement, and Apple association file. These domain-specific artifacts must
be supplied for the deployed domain; a custom URI alone is not proof of
authorization.

## Current Client Coverage

Implemented mobile flows include secure session restoration and refresh-token
rotation, current-device logout, email verification, password recovery, native
Google authentication hooks and account linking, profile and verified email
updates, profile-picture upload/removal, task descriptions, task status,
priority and due dates, projects, calendar, and local appearance preferences.

The following larger product capabilities are not yet implemented in this
client: shared workspaces and invitations, collaborative comments and mentions,
recurrence, task attachments, task dependencies, offline mutation
synchronization, mobile push delivery, and biometric app unlocking. Do not treat
cached or local UI state as authorization for shared resources.

## Validation

```sh
flutter pub get
dart format --output=none --set-exit-if-changed lib test
flutter analyze
flutter test
flutter build apk --debug
```

The `Flutter Mobile CI` workflow runs formatting, analysis, tests, and an Android
debug build. iOS builds and live Google/Firebase/APNs delivery require the
corresponding macOS toolchain and authorized provider settings.
