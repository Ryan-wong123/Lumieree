# Lumieree – Architecture

> Living document. It describes the code **as it is on this branch**. Any change to the structure, data model,
> configuration, dependencies, or deployment must update this file in the same change set (see `AGENTS.md`).
> `tests/test_docs.py` fails if a route, table, or environment variable is missing from the sections below.

Last reviewed: 2026-12-18 · Product requirements: [`PRD.md`](PRD.md)

## 1. System context

Lumieree is a multi-tenant point-of-sale web application for Traditional Chinese Medicine (TCM) clinics: patient
records, visits, prescriptions, a front-desk dispensing queue, medicine inventory, appointments, receipts (PDF) and a
simple dashboard. It is a server-rendered Flask application backed by PostgreSQL.

```mermaid
flowchart LR
    B[Tablet / phone / PC browser<br/>Bootstrap 5 + small inline JS] -->|HTTP :8080| W[web container<br/>gunicorn + Flask]
    W -->|SQL, psycopg 3| P[(PostgreSQL 16 container)]
    M[migrate container<br/>flask db upgrade] --> P
    K[backup container<br/>daily pg_dump] --> P
    S[(static/vendor<br/>Bootstrap, FullCalendar, html5-qrcode)] -.->|same-origin assets| B
```

There is no separate API tier and no JavaScript framework. A handful of JSON endpoints (`/api/medicines`,
`/appointments/json`, `/appointments/event_counts`) support autocomplete and the calendar.

**Tenancy model.** A *tenant* is a user account: every business row carries `owner_id` referencing `users.id`, and
every query is scoped to the logged-in account. Super admins manage accounts but their own data is separate too.

## 2. Technology stack

| Concern | Choice |
| --- | --- |
| Language / framework | Python 3.13, Flask 3.1 (application factory + blueprints) |
| Database | PostgreSQL 16 via SQLAlchemy 2.1 (`Mapped[]` style) and psycopg 3; Flask-SQLAlchemy 3.1 |
| Migrations | Alembic through Flask-Migrate (`migrations/`) |
| Auth | Server-side accounts in PostgreSQL, Werkzeug scrypt password hashes, signed cookie session, optional TOTP two-factor (RFC 6238, stdlib; QR codes via `segno`) |
| CSRF / rate limiting | Flask-WTF `CSRFProtect`; Flask-Limiter (in-memory storage) |
| PDF receipts | ReportLab (CJK via bundled CID font `STSong-Light`, or Noto Sans CJK when `FONT_DIR` provides it) |
| Front end | Jinja2 templates, Bootstrap 5.3, Bootstrap Icons, FullCalendar 6, html5-qrcode (all vendored under `static/vendor/`, no CDN) |
| Serving | gunicorn (3 workers × 2 threads by default), non-root container, port 8080 |
| Packaging / deploy | Docker multi-stage image, docker-compose (the clinic PC on its own Wi-Fi) |
| Quality | pytest (SQLite by default, PostgreSQL in CI), ruff, GitHub Actions (actions pinned to commit SHAs), Trivy scans, Dependabot |

## 3. Repository layout

```
wsgi.py                      WSGI entrypoint (gunicorn wsgi:app, flask --app wsgi)
lumieree/
  __init__.py                create_app(): config, proxy fix, extensions, blueprints, CSP nonce + headers, error handlers
  config.py                  Environment-driven Config / TestingConfig and production safety checks
  extensions.py              db, migrate, csrf, limiter singletons (timestamptz type map)
  models.py                  SQLAlchemy models + tenant-scoping helpers
  patient_pdf.py             build_patient_pdf(): readable PDF of one patient's record and visits (ReportLab platypus)
  auth.py                    Login (+ second factor), logout, settings, MFA setup/disable, session loading, role decorators, user creation/validation
  audit.py                   record(): append-only audit trail (who, what, which record, from which IP)
  mfa.py                     TOTP (RFC 6238) and single-use recovery codes, standard library only
  i18n.py, translations.py   en/zh language switch, t() helper, UI strings, service catalog
  utils.py                   Parsing/validation helpers, CSV formula guard, safe-redirect check
  cli.py                     flask create-super-admin | ensure-super-admin
  blueprints/
    health.py                /healthz, /readyz
    inventory.py             Medicines CRUD, stock adjustment, CSV import
    patients.py              Patients CRUD, visits (drafts, confirmation, queue hand-off), per-patient PDF export
    front_desk.py            Dispensing queue: complete (deduct stock) / void (restore stock)
    receipts.py              Receipt page and server-priced PDF
    appointments.py          Day-by-day appointment grid and calendar counts
    admin.py                 Dashboard, CSV exports, audit log viewer, super-admin user management (incl. 2FA reset)
templates/                   Jinja2 pages (layout.html + one template per page, error.html)
migrations/                  Alembic environment and versions/
tests/                       pytest suite (auth, authorization, tenant isolation, features, security hardening, docs)
scripts/backup-loop.sh     Daily `pg_dump` loop run by the compose `backup` service (own-Wi-Fi deployment)
scripts/setup-clinic-pc.ps1, scripts/start-lumieree.ps1, Setup-Clinic-PC.bat  One-click Windows host set-up (firewall, power, sign-in task, `.env`) and the sign-in start-up script
scripts/uninstall-clinic-pc.ps1, Uninstall-Clinic-PC.bat  Reverts the set-up: removes the sign-in task and firewall rule, runs `docker compose down`, restores the saved sleep timeouts (never deletes data)
static/vendor/               Self-hosted third-party front-end files (versions pinned; SHA-384 equal to the former CDN SRI hashes)
scripts/check_docs_updated.py  Docs-sync gate used by CI, git hook and the Claude Code Stop hook
.github/workflows/ci.yml     Lint, tests (PostgreSQL), migration round-trip, docs gate, Trivy (repo + image), image build
.github/dependabot.yml       Weekly update PRs for pip, GitHub Actions and Docker base images
Dockerfile, docker-compose.yml, .dockerignore
```

## 4. Request lifecycle

1. **ProxyFix** (only when `TRUSTED_PROXY_COUNT > 0`) restores client IP / scheme / host from `X-Forwarded-*`.
2. `i18n._set_language` stores `g.lang` from the session.
3. `auth._load_user` reads `uid` and `sv` from the signed session, loads the `User` row **on every request** and
   accepts it only if the account is `active` and `users.session_version == session["sv"]`. Anything else clears the
   session. Endpoints outside `OPEN_ENDPOINTS` redirect to `/login`; accounts flagged `must_change_password` are
   only shown a warning banner (`layout.html`) until they change their password. If an account has two-factor on, a correct password only parks the login
   (`mfa_uid`, 5-minute expiry, 5 tries) until `/login/mfa` accepts a TOTP or recovery code; only then is `uid` set.
4. **CSRF** (Flask-WTF) validates the token on every non-safe method. Forms carry `csrf_token`; `fetch` calls send
   `X-CSRFToken` read from `<meta name="csrf-token">`.
5. **Rate limiting** applies to `POST /login`, `POST /login/mfa` and the MFA enable/disable routes (`LOGIN_RATE_LIMIT`).
6. The view runs. Role checks use `@super_admin_required`; a super admin session is confined to `SUPER_ADMIN_ENDPOINTS` (other pages redirect to `/admin/users`); data access always goes through
   `Model.owned_by(owner_id)` / `Model.get_owned(owner_id, id)`.
7. `after_request` adds security headers (CSP with a per-request nonce, `X-Frame-Options: DENY`, `nosniff`,
   `Referrer-Policy`, `Permissions-Policy`, HSTS in production, `Cache-Control: no-store` for non-static responses).
   A first `before_request` hook creates the nonce; templates put it on every inline `<script nonce="{{ csp_nonce }}">`.
8. Error handlers render `error.html` (or JSON for `/api/*` and the appointment JSON endpoints); unhandled
   exceptions are logged and return a generic 500 without internals.

## 5. Route inventory

All routes except those marked *public* require a logged-in, active account. `POST` routes require a CSRF token.

| Route | Methods | Access | Purpose |
| --- | --- | --- | --- |
| `/` | GET | user | Redirect to the patient list |
| `/login` | GET, POST | public | Sign in (rate limited, generic error message; audited) |
| `/login/mfa` | GET, POST | public | Second step for accounts with two-factor: TOTP or one-time recovery code (needs a pending password step) |
| `/logout` | GET | user | Clear the session (a signed-out visitor is redirected to `/login`) |
| `/settings` | GET, POST | user | Change own username / password (no current-password prompt); two-factor status and set-up |
| `/settings/mfa/start` | POST | user | Begin two-factor set-up (new secret kept in the session until confirmed) |
| `/settings/mfa/enable` | POST | user | Confirm with a code, turn two-factor on, show recovery codes once |
| `/settings/mfa/disable` | POST | user | Turn two-factor off (needs current password and a code) |
| `/switch_language` | POST | public | Toggle English / Chinese; `next` must be a relative path |
| `/healthz` | GET | public | Liveness probe |
| `/readyz` | GET | public | Readiness probe (checks the database) |
| `/patients` | GET | user | List / search patients (name, contact, NRIC) |
| `/patients/add` | GET, POST | user | Create patient |
| `/patients/edit/<int:patient_id>` | GET, POST | user | Edit patient (whitelisted fields) |
| `/patients/delete/<int:patient_id>` | POST | user | Erase patient and their visits (audited) |
| `/patients/<int:patient_id>/visits/<int:visit_id>/delete` | POST | user | Delete one past visit (audited `visit.delete`); its waiting queue entry is deleted, a completed one is kept with a snapshot of the visit's charges |
| `/patients/<int:patient_id>/export.pdf` | GET | user | Download everything held about one patient (record + visits, drafts marked) as a readable PDF named after the patient (audited) |
| `/patients/<int:patient_id>/visits` | GET, POST | user | Visit history (view is audited); save draft / confirm visit; `?edit=<id>` / `visit_id` edits a confirmed past visit |
| `/inventory` | GET | user | List / search medicines |
| `/inventory/add` | GET, POST | user | Create medicine |
| `/inventory/edit/<int:medicine_id>` | GET, POST | user | Edit medicine |
| `/inventory/delete/<int:medicine_id>` | POST | user | Delete medicine |
| `/inventory/adjust/<int:medicine_id>/increase` | POST | user | +1 stock |
| `/inventory/adjust/<int:medicine_id>/set` | POST | user | Set stock |
| `/inventory/scan-combined` | POST | user | Adjust stock by barcode |
| `/inventory/import_csv` | POST | user | Bulk create/update medicines from CSV |
| `/api/medicines` | GET | user | JSON medicine list for the visit autocomplete |
| `/front_desk` | GET | user | Waiting / completed prescription queue |
| `/front_desk/update/<int:queue_id>/<status>` | POST | user | `completed` (deduct stock once) or `void` (restore) |
| `/receipt/queue/<int:queue_id>` | GET | user | Receipt page for a queue item |
| `/generate_receipt_pdf` | POST | user | PDF built from server-side prices |
| `/appointments` | GET | user | Appointment grid for a date + calendar |
| `/appointments/save` | POST | user | Replace a day's appointments |
| `/appointments/delete` | POST | user | Cancel one patient's appointment (204) |
| `/appointments/json` | GET | user | JSON for one day |
| `/appointments/event_counts` | GET | user | JSON booking counts for the calendar |
| `/admin/dashboard` | GET | user | Counts, visits and completed orders in a date range (Singapore days; latest 5 per list shown, rest behind a View all button), low stock |
| `/admin/export/visits.csv` | GET | user | Visits export (formula-safe) |
| `/admin/export/queue.csv` | GET | user | Queue export (formula-safe) |
| `/admin/audit` | GET | super admin | Audit log of all accounts, newest first, filter by event prefix, paged |
| `/admin/users` | GET | super admin | Account list |
| `/admin/users/create` | GET, POST | super admin | Create `staff`/`admin` account (temporary password) |
| `/admin/users/<int:uid>/edit` | GET, POST | super admin | Role, active flag, username, reset password, reset two-factor |
| `/admin/users/<int:uid>/delete` | POST | super admin | Delete account and all of its data |
| `/static/<path:filename>` | GET | public | Static files |

CLI commands (`flask …`): `create-super-admin`, `ensure-super-admin` (idempotent bootstrap from
`BOOTSTRAP_ADMIN_*`), `reset-mfa` (break-glass: turn off one account's two-factor, audited), and the
Flask-Migrate group `db`.

## 6. Data model

```mermaid
erDiagram
    users ||--o{ patients : owns
    users ||--o{ medicines : owns
    users ||--o{ visits : owns
    users ||--o{ front_desk_queue : owns
    users ||--o{ appointments : owns
    users |o--o{ users : created_by
    users |o--o{ audit_log : "actor / owner, SET NULL on delete"
    patients ||--o{ visits : has
    patients |o--o{ front_desk_queue : "SET NULL on delete"
    visits |o--o{ front_desk_queue : "SET NULL on delete"
```

| Table | Key columns / notes |
| --- | --- |
| `users` | `username` (unique, lower-case), `email` (unique, optional), `password_hash` (scrypt), `role` ∈ {`staff`,`admin`,`super_admin`}, `active`, `must_change_password`, `session_version`, `created_by_id`, `last_login_at`, `totp_secret`, `mfa_enabled`, `mfa_last_step` (blocks code re-use), `mfa_backup_codes` (JSONB list of SHA-256 hashes) |
| `audit_log` | Append-only: `created_at`, `actor_id` and `owner_id` (both SET NULL on user delete), `actor_username`, `action` (e.g. `auth.login`, `patient.view`, `patient.export`), `target_type`, `target_id`, `detail`, `ip`; indexes `(owner_id, created_at)`, `created_at`, `action`. The app never updates or deletes rows |
| `patients` | `owner_id`, `name`, `nric`, `dob`, `gender`, `contact`, `email`, `address`, `conditions` (JSONB: condition → Yes/No), `taking_western_medicine`, `western_medicine_duration`, `other_conditions`, `drug_allergies`, `last_visit_at`; index `(owner_id, name)`, `(owner_id, nric)` |
| `visits` | `owner_id`, `patient_id` (CASCADE), `date`, `condition`, `notes`, `discharge_advice`, `status` ∈ {`draft`,`confirmed`}, `prescribed_meds` (JSONB snapshot), `services` (JSONB snapshot of name + amount), `consultation_fee` (Numeric(10,2), default 0, set from the visit form), `created_at`; indexes `(owner_id, date)`, `(patient_id)` |
| `medicines` | `owner_id`, `sku_id` (unique per owner: `uq_medicines_owner_sku`), `name`, `english_name`, `company`, `type` (`pills`/`grams`/`bottle`/legacy values), `barcode`, `price` NUMERIC(10,2) ≥ 0, `stock` ≥ 0, `expiry_date`; indexes `(owner_id, name)`, `(owner_id, barcode)`; one row per batch |
| `front_desk_queue` | `owner_id`, `patient_id` and `visit_id` (SET NULL), `items` (JSONB snapshot), `status` ∈ {`waiting`,`completed`}, `stock_deducted`, `visit_snapshot` (JSONB, nullable: services + consultation fee copied when the visit of a completed entry is deleted), `created_at`; index `(owner_id, status, created_at)` |
| `appointments` | `owner_id`, `date`, `patient_name`, `contact`, `slots` (JSONB hour → text, hours 10–20); index `(owner_id, date)` |

Rules:

* All `owner_id` foreign keys use `ON DELETE CASCADE`, so deleting an account removes its data in one statement.
* Timestamps are `timestamptz` stored in UTC; `utils.SGT` / `now_sgt()` / `today()` / `to_sgt()` and the `sgt` Jinja filter turn them into Singapore time (UTC+8, a fixed offset, no tz database needed) for date boundaries and display; money is `NUMERIC`; check constraints enforce non-negative price/stock and the
  status/role vocabularies.
* Prescription lines and services are **snapshots** (JSONB) so historical visits and receipts do not change when the
  catalogue changes. Receipt *prices*, however, are recomputed from current medicine prices at print time.

## 7. Security architecture

| Threat | Control |
| --- | --- |
| Cross-tenant access (IDOR) | `owner_id` on every row; `owned_by` / `get_owned` helpers; foreign ids in visit payloads are dropped; covered by `tests/test_tenant_isolation.py` |
| Session forgery | `SECRET_KEY` required (≥ 32 chars) in production, app refuses to start otherwise; cookies are `HttpOnly`, `SameSite=Lax`, `Secure` in production, 8 h lifetime |
| Stale privileges | User row re-read each request; `session_version` bumped on password/role/active change |
| Brute force | Login rate limit (per worker, in memory), generic error, dummy hash for unknown users, scrypt hashing, password length ≥ 12 |
| CSRF | Flask-WTF on all unsafe methods; state-changing GET routes were converted to POST |
| XSS | Jinja autoescape; DOM APIs instead of string-built HTML in the appointments page; CSP `script-src` has no `'unsafe-inline'`: inline scripts need the per-request nonce and inline event handlers are not used (`data-*` attributes instead); `font-src` also allows `data:` because FullCalendar embeds its prev/next icon font that way; `tests/test_security_hardening.py` scans templates for violations |
| Tampered third-party assets | No CDN at runtime: libraries are vendored in `static/vendor/` and served same-origin, so the CSP allows no external hosts; the CI test still fails if any template loads an external `<script>` / `<link>` without a Subresource Integrity hash |
| Stolen password | TOTP second factor, **optional for every account** (a user turns it on in Settings; an operator can force it for administrators with `REQUIRE_MFA_FOR_ADMINS`, which is off unless `APP_ENV=production`) (30 s step, ±1 step drift, each code usable once), 8 single-use recovery codes stored as hashes, 5-minute / 5-try pending login, rate limits, super-admin reset path and the `flask reset-mfa` break-glass command; enabling or disabling signs out other browsers |
| No accountability / forensics | `audit_log` records sign-ins (success, failure, 2FA), password / username / 2FA changes, patient view / create / update / export / erase, visit create / update / delete, receipts, CSV exports and user management with actor, tenant and IP; the viewer is tenant-scoped |
| Compromised CI / supply chain | Branch protection on `main` (pull request + passing checks) makes "merged" mean "reviewed and green"; Trivy and actions pinned to commit SHAs limit what CI itself runs; CI holds no cloud credentials and does not deploy |
| Data-subject requests | `/patients/<id>/export.pdf` (access) and `/patients/delete/<id>` (erasure incl. visits), both audited |
| Mass assignment | Explicit field whitelists per form (`_patient_from_form`, `_medicine_from_form`) |
| Open redirect | `is_safe_next()` for `next` parameters |
| CSV / formula injection | `csv_safe()` on exports; import limited to 2 MB / 5000 rows; import headers matched case-insensitively, text after a `/` ignored |
| Price tampering | PDF totals recomputed server-side from the queue item and visit |
| Double dispensing | Row lock (`SELECT … FOR UPDATE`) plus `stock_deducted` flag; atomic `UPDATE` clamped at zero |
| Information leakage | Generic error pages, no stack traces, no debug mode, `Cache-Control: no-store` |
| Secrets | `.env` (admin password, `SECRET_KEY`, database password) is **deliberately committed** so a new PC needs no hand-made file; anyone with the repository can read it, so the repository must stay private and the admin password should be changed in the app after first login; key files stay git-ignored |
| Container | Non-root UID 10001, Debian security updates applied, pip / setuptools removed from the runtime image |

Known gaps (tracked in PRD §10): `style-src` still allows `'unsafe-inline'` (templates use style attributes); the
TOTP secret is stored unencrypted in PostgreSQL (encrypting the column would
tie it to a key that must survive `SECRET_KEY` rotation); the audit log has no retention policy or off-database copy;
erasing a patient removes appointment entries by name (and contact number when both sides have one), which is a
heuristic because appointments are free text not linked to patients;
there is no per-IP lock-out; no per-clinic multi-user tenancy.

## 8. Configuration reference

Environment variables read by the application (defaults in `lumieree/config.py`):

| Variable | Default | Purpose |
| --- | --- | --- |
| `APP_ENV` | `development` | `production` enables safety checks and secure cookies |
| `SECRET_KEY` | – | Session/CSRF signing key (required in production) |
| `DATABASE_URL` | local dev URL | PostgreSQL URL; `postgres://` and `postgresql://` are rewritten to the psycopg 3 driver |
| `SESSION_COOKIE_SECURE` | `true` in production | Send the cookie over HTTPS only |
| `SESSION_LIFETIME_SECONDS` | `28800` | Session lifetime |
| `MAX_UPLOAD_BYTES` | `2097152` | Request size limit (CSV import) |
| `RATELIMIT_ENABLED` | `true` | Toggle rate limiting |
| `LOGIN_RATE_LIMIT` | `10 per minute;60 per hour` | Limit on `POST /login` per client IP |
| `TRUSTED_PROXY_COUNT` | `0` | Number of reverse proxies in front of the app |
| `MIN_PASSWORD_LENGTH` | `12` | Password policy |
| `REQUIRE_MFA_FOR_ADMINS` | `true` in production, else `false` | Force two-factor for administrators (`admin`, `super_admin`); when off, two-factor is optional and only active once a user enables it in Settings |
| `CLINIC_NAME`, `CLINIC_NAME_ZH`, `CLINIC_REG_NO`, `CLINIC_ADDRESS` | Harmony TCM values | Receipt header text |
| `FONT_DIR` | – | Directory with `NotoSansCJKsc-Regular.otf` / `-Bold.otf` (optional) |
| `LOG_LEVEL` | `INFO` | Root log level |
| `BOOTSTRAP_ADMIN_USERNAME`, `BOOTSTRAP_ADMIN_PASSWORD`, `BOOTSTRAP_ADMIN_EMAIL` | – | Used by `flask ensure-super-admin` |
| `BACKUP_HOUR_SGT`, `BACKUP_DIR` | `18`, `./backups` | Compose `backup` service (`scripts/backup-loop.sh`): hour of the daily dump in Singapore time (UTC+8, no DST) and the host folder it is written to (`scripts/start-lumieree.ps1` sets it to `Downloads\Lumieree-backups` of the signed-in user at every start; not stored in `.env`); dumps are never deleted |
| `PORT`, `WEB_CONCURRENCY` | `8080`, `3` | Used by the container start command (gunicorn) |
| `TEST_DATABASE_URL` | `sqlite://` | Database for pytest (CI uses PostgreSQL) |

## 9. Deployment architecture

The primary deployment is Docker Compose on one PC (see the README for the one-click Windows set-up). An optional hosted deployment on Railway (README §C) runs the same image with a managed PostgreSQL: `APP_ENV=production`, `SECRET_KEY`, `DATABASE_URL` and `TRUSTED_PROXY_COUNT=1` set as service variables, and `sh -c "flask db upgrade && flask ensure-super-admin"` as the pre-deploy command in place of the `migrate` service (no start command is set: the image's `CMD` runs gunicorn on `$PORT`); the compose `backup` service is not used there.

* **Image**: multi-stage `Dockerfile` (builder venv built without pip → slim runtime), non-root, `HEALTHCHECK` on
  `/healthz`. The runtime stage applies Debian security updates (`apt-get upgrade`) and removes pip / setuptools / wheel,
  which the app never uses at run time (they only add attack surface and scanner findings).
  gunicorn runs without the control socket and with `/dev/shm` worker temp files so the root FS can be read-only.
* **Local**: `docker compose up --build` starts PostgreSQL, a one-shot `migrate` service (also bootstraps the first
  super admin from `BOOTSTRAP_ADMIN_*`), then the web service on port 8080, published on all interfaces so devices on the same Wi-Fi can reach `http://<host-ip>:8080`; `db`, `web` and `backup` use `restart: unless-stopped`; the `backup` service writes a gzipped `pg_dump` to `BACKUP_DIR` every day at `BACKUP_HOUR_SGT`:00 Singapore time (plus a catch-up dump at start-up if the most recent 18:00 passed without one) and never deletes old files. `Setup-Clinic-PC.bat` runs `scripts/setup-clinic-pc.ps1` (administrator): uses the `.env` in the project folder (creating one with random secrets only if it is missing), opens the firewall for port 8080 on every network profile (Public, Private, Domain), turns off AC sleep/hibernate and registers the `Lumieree Start` sign-in task that runs `scripts/start-lumieree.ps1` (sets `BACKUP_DIR` to the signed-in user's `Downloads\Lumieree-backups` in the process environment, so the committed `.env` holds no machine-specific path; starts Docker Desktop, runs `docker compose up -d --build`, waits for `/healthz`, then opens the default browser at `http://<current-LAN-IP>:8080` and saves that URL to `lumieree-address.txt`; no router changes needed). The set-up first saves the original AC sleep/hibernate timeouts to `clinic-pc-original-settings.json` (git-ignored); `Uninstall-Clinic-PC.bat` (administrator) undoes the task, firewall rule and power changes and stops the containers, because their `restart: unless-stopped` policy would otherwise bring them back with Docker Desktop.
* **Migrations** run in the separate `migrate` service before the web service starts (never at web start-up);
  schema changes must stay backward compatible for one release (expand → deploy → contract).
* **Secrets**: `.env` (committed to the repo on purpose; the set-up script only generates one when it is missing) holds `SECRET_KEY`,
  `POSTGRES_PASSWORD` and the bootstrap admin credentials.
* **Operations**: updating means `docker compose up -d --build` (done automatically at every sign-in by the
  `Lumieree Start` task); the own-Wi-Fi set-up and restore steps are in the README. There is no cluster
  deployment, and CI does not deploy (the Railway option is set up by hand in Railway).

## 10. Observability

Structured-enough text logs to stdout (`LOG_LEVEL`), including login success/failure with username and client IP,
gunicorn access logs, and stack traces for unhandled exceptions. Probes: `/healthz` (process), `/readyz` (database).
Security-relevant events and access to patient records are also stored in the `audit_log` table (viewer at
`/admin/audit`). There is no metrics
endpoint or tracing yet (PRD §10).

## 11. Testing and CI

* `pytest` runs against SQLite by default and PostgreSQL when `TEST_DATABASE_URL` is set (CI). The suite covers
  authentication, authorization, tenant isolation (IDOR, mass assignment), dispensing/stock invariants, receipts,
  CSV import/export safety, XSS escaping, rate limiting, two-factor login (replay, lock-out, recovery codes, reset),
  the audit log, CSP nonce / SRI, patient export and erasure, and docs/code consistency.
* CI (`.github/workflows/ci.yml`): `ruff check` + `ruff format --check`, `pytest` on PostgreSQL, a migration
  round-trip (`upgrade` → `check` → `downgrade base` → `upgrade`), the docs-sync gate on pull requests, a Trivy
  filesystem scan (dependencies, secrets, Dockerfile misconfiguration; fails on fixable HIGH/CRITICAL),
  and a container image build with a Trivy image scan (nothing is published). GitHub Actions are pinned to commit SHAs and the Dockerfile and CI
  PostgreSQL base images to digests; `.github/dependabot.yml` opens weekly update PRs (one grouped PR for all pip packages, Actions, Docker; the Docker rule ignores Python minor/major version bumps so the image stays on `python:3.13-slim`).
* CI only tests and scans (code, dependencies, secrets, Dockerfile and the built image); it publishes and deploys nothing.

## 12. Decision log

| Decision | Rationale |
| --- | --- |
| Keep server-rendered Flask + Jinja | Smallest change that satisfies the product; no SPA rewrite needed |
| Tenant = user account (`owner_id`) | Preserves the existing data model; multi-user clinics are future work |
| JSONB snapshots for visit meds/services and queue items | Matches the original document shape; histories stay immutable |
| Roles: user management and the audit log need `super_admin`; the dashboard/exports are open to clinic accounts; a super admin cannot open clinic pages | The platform operator should not browse clinic patient data; the dashboard is a clinic feature (`admin` and `staff` are now equivalent apart from the optional two-factor switch) |
| Removed the unreachable `/prescriptions/create` and `/receipt/<prescription_id>` routes | Template never existed; flow replaced by visits → front desk queue |
| TOTP implemented with the standard library; QR codes via `segno` | RFC 6238 is ~40 lines and avoids a heavy dependency; `segno` is pure Python with no dependencies |
| TOTP secrets stored unencrypted in the database | An encryption key would have to survive `SECRET_KEY` rotation and live next to the database credentials anyway; revisit with a managed key |
| Two-factor optional per account | Avoids locking out users; it is only active once a user enables it in Settings. A locked-out user can be reset by a super admin or with the `flask reset-mfa` break-glass command. Forcing it for administrators is possible through `REQUIRE_MFA_FOR_ADMINS` (off unless `APP_ENV=production`) |
| Audit log in PostgreSQL, append-only by convention, `SET NULL` foreign keys | Survives user deletion without a separate service; the attempted name of an unknown user is never stored |
| CSP nonces instead of extracting all inline scripts | Smallest change that removes `'unsafe-inline'` from `script-src`; inline handlers replaced by `data-*` attributes |
| Appointment entries are erased by name (+ contact) | Appointments are free text with no link to patients; matching on name, and on the contact number when both sides have one, avoids deleting a different person's booking while still removing the erased patient's |

## 13. Change log

| Date | Change |
| --- | --- |
| 2026-12-19 | §9: README Railway variable table now lists every variable set on the deployed service (clinic receipt fields split out, `POSTGRES_PASSWORD` and `BACKUP_HOUR_SGT` noted as not used by the app on Railway); no code change |
| 2026-12-19 | §9: the Railway pre-deploy command is wrapped in `sh -c` (verified on a real deployment: with the bare `&&` form the bootstrap admin was never created); README §C explains how to check the deploy log |
| 2026-12-19 | Dockerfile: removed the optional `pip_ca` build-secret mount (it was unused by compose and Railway's Dockerfile validation rejects secret mounts); the builder stage is now a plain `RUN` |
| 2026-12-19 | §9: documented the optional Railway deployment (README §C): variables, pre-deploy migration command, no backup service; no code change |
| 2026-12-19 | Singapore time everywhere: `utils.SGT`, `now_sgt()`, `to_sgt()`, `sgt` template filter; `today()`, the visit form's default date, receipt / patient-PDF dates, CSV and audit times and the dashboard periods use it; audit column label now `Time (SGT)`; dashboard lists show 5 rows with a View all / Show less toggle |
| 2026-12-19 | `/admin/dashboard` filters completed queue items by `created_at` within the selected days and no longer limits them to five; `/patients/<id>/export.pdf` downloads as `<patient name>.pdf` (invalid filename characters replaced) |
| 2026-12-19 | Patient export is now a readable PDF: route renamed `/patients/<id>/export.json` -> `/patients/<id>/export.pdf`, new module `lumieree/patient_pdf.py` (CJK-safe fonts shared with the receipt) |
| 2026-12-19 | `/admin/users/create` no longer reads or stores an e-mail (new accounts have none) |
| 2026-12-19 | Access: super admin limited to `SUPER_ADMIN_ENDPOINTS` (auth.py); `/admin/audit` is super-admin only and shows all accounts; `/admin/dashboard` and the CSV exports lose `@admin_required` (every clinic account); `admin_required` removed; nav shows the Admin tab to clinic users and Audit Log only to the super admin |
| 2026-12-19 | `must_change_password` no longer confines the user to `/settings` (`auth._load_user`); `layout.html` shows a warning banner while it is set |
| 2026-12-18 | `/admin/users/<uid>/edit` changes the username (unique, lower-case; recorded in the `admin.user_update` detail) instead of the e-mail |
| 2026-12-18 | `/settings` no longer requires the current password for username / password changes (`/settings/mfa/disable` still does) |
| 2026-12-18 | `/settings` changes the username (unique, lower-case, current password required) instead of the e-mail; audit event `auth.username_changed` |
| 2026-12-18 | Docs audit: SQLAlchemy 2.1; `/logout` access is `user`; index lists completed; removed the `.trivyignore.yaml` and "legacy import" statements; two-factor described as optional (`REQUIRE_MFA_FOR_ADMINS` is only an operator switch); removed the failed-login e-mail and encrypted-volume statements and the Session Manager / KMS wording; audit events list visit create / update / delete; section numbering fixed (decision log §12, change log §13) |
| 2026-12-18 | Visit form: Services Rendered name is a text input (the `SERVICE_CATALOG` list is still passed to the template but no longer used there) |
| 2026-12-18 | Visit form: each medicine table shows its own live subtotal (client-side only) |
| 2026-12-18 | Visit form: three medicine tables (pills / grams / bottle) each post `med_*` rows with a hidden `med_dosage`; no server change |
| 2026-12-18 | §6: `front_desk_queue.visit_snapshot` (migration `0004_queue_snapshot`); deleting a visit deletes its waiting queue entry and snapshots charges onto a completed one so its receipt is unchanged; past-visits table uses fixed column widths, wrapped text and bulleted medicine/service lists |
| 2026-12-18 | New route `/patients/<id>/visits/<visit_id>/delete`; waiting queue entry is kept (empty items) when an edit removes all medicines |
| 2026-12-18 | `/patients/<id>/visits` accepts `?edit=<visit_id>` (GET, loads a confirmed visit into the form) and a hidden `visit_id` on POST (updates that visit in place, audited as `visit.update`; its waiting queue item is synced and kept even when no medicines remain, a completed one is not touched); both scoped to owner and patient. Other charges post as `other_name`/`other_amount` and are stored in `services` with `"other": true` |
| 2026-12-18 | §6: `visits.consultation_fee` column (migration `0003_consultation_fee`); the visit form posts `consultation_fee`, the receipt page and PDF list it as a selectable "Consultation Fee" line |
| 2026-12-18 | CSV import header matching (`inventory._get`) also compares the part before `/`, so bilingual headers like `name/名字` are accepted |
| 2026-12-17 | Removed the Redis option: `redis` dependency, `tests/test_ratelimit_redis.py`, the CI Redis service and `TEST_REDIS_URL`, the Dependabot redis rule and the `RATELIMIT_STORAGE_URI` environment variable (the limiter is fixed to in-memory storage; with 3 gunicorn workers the effective login limit is per worker, accepted for a single clinic) |
| 2026-12-17 | CI stripped back to tests and scans: the image job still builds and Trivy-scans the image but no longer logs in to or pushes to GHCR (no `packages: write`, no image tags); nothing is published or deployed |
| 2026-12-17 | Removed Kubernetes: the whole `k8s/` tree (base, production and in-cluster-postgres overlays, cert-manager issuer), `tests/test_k8s_config.py` and the `k8s/` references in `.gitignore`, `.dockerignore`, the docs-sync trigger list and comments. Docker Compose on one PC is the only deployment; the Redis-backed rate-limit option stays in the application code |
| 2026-12-17 | Removed all AWS deployment material: `deploy/` (deploy script, SSM document, rollback drill, `site.env`), `k8s/overlays/aws-k3s` (S3 backup, alert CronJob, extra NetworkPolicies), the CI `deploy` job (OIDC role, SSM), the ZAP baseline workflow, `tests/test_deploy_config.py` (kept the two still-relevant checks in `tests/test_k8s_config.py`) and the `alert` rule in the PostgreSQL NetworkPolicy; the failed-login e-mail alert no longer exists. CI now stops after publishing the image |
| 2026-12-17 | Removed `docs/deployment.md` and `docs/local-network.md` (the AWS runbook and the own-Wi-Fi runbook) and every live reference to them in docs, scripts and manifests; older change-log rows still name them as history |
| 2026-12-17 | README: full setup guide (clinic PC on own Wi-Fi, developer Docker, no Docker) |
| 2026-12-18 | Dependency updates (replacing Dependabot PRs 40-43): psycopg 3.3.10, SQLAlchemy 2.1.10, ruff 0.17.7, reportlab 5.1.3. Dependabot now groups all pip updates into one PR and ignores Python minor/major image bumps; PR 38 (python 3.13 -> 3.15) was declined because the project, its docs and CI target Python 3.13 |
| 2026-12-18 | Dependency updates (replacing Dependabot PRs 32-38): gunicorn 26.2.0 -> 27.0.1 (image built and booted with the Dockerfile flags, `/healthz` 200), psycopg 3.3.8 -> 3.3.9, SQLAlchemy 2.1.8 -> 2.1.9, ruff 0.17.4 -> 0.17.5, new `python:3.13-slim` base-image digest; the two PRs for `aws-actions/configure-aws-credentials` and `docker/login-action` were closed because those actions no longer exist in CI |
| 2026-12-18 | `Uninstall-Clinic-PC.bat` no longer asks whether to stop the containers: it always runs `docker compose down` (the only prompt left is the administrator permission) |
| 2026-12-18 | Added `Uninstall-Clinic-PC.bat` / `scripts/uninstall-clinic-pc.ps1` to revert the clinic-PC set-up (task, firewall rule, containers, power settings); the set-up now records the original sleep timeouts in `clinic-pc-original-settings.json` so they can be restored exactly |
| 2026-12-18 | Set-up simplified: the automatic Windows sign-in prompt and the BIOS recommendation are removed (someone always signs in each morning); the set-up script uses the project's `.env` (committed to the repo on purpose so installs need no hand-made file; trade-off: the same admin password and secrets on every install, so keep the repository private and change the admin password in the app) and `BACKUP_DIR` is computed per PC by `scripts/start-lumieree.ps1` instead of being written into `.env` |
| 2026-12-17 | Backup catch-up rule: at start-up the `backup` service dumps immediately when the most recent scheduled time (18:00 SGT) has no backup newer than it, so a PC that is off at 18:00 still gets one backup per day when it is next started; BIOS power-on setting is now only an optional recommendation in the set-up output |
| 2026-12-17 | Set-up script can enable Windows auto sign-in (opt-in). Trade-off: Windows stores the password unencrypted in `HKLM\...\Winlogon\DefaultPassword`, so it is only for a PC in a locked room; the script warns, validates the password and documents how to undo it |
| 2026-12-17 | Own-Wi-Fi host scripts: firewall rule now `-Profile Any` (Wi-Fi may stay Public; no network-profile prompt), the start-up script opens the browser at the PC's current IP instead of printing it, router reservation is optional (documented trade-off: a changed DHCP address means the tablets need the new URL) |
| 2026-12-17 | Own-Wi-Fi host automation: `Setup-Clinic-PC.bat` / `scripts/setup-clinic-pc.ps1` / `scripts/start-lumieree.ps1`; backups now run daily at 18:00 Singapore time into `BACKUP_DIR` (default Downloads\Lumieree-backups via the set-up script) with no deletion (replaces `BACKUP_INTERVAL_HOURS` / `BACKUP_KEEP_DAYS`); `CLINIC_*` receipt settings passed through compose; `.env.example` removed (the set-up script and `docs/local-network.md` replace it) |
| 2026-12-17 | Fully offline front end: Bootstrap, Bootstrap Icons, FullCalendar and html5-qrcode vendored in `static/vendor/` (hashes verified against the old SRI values), templates use `url_for('static', ...)`, CSP no longer lists jsDelivr/unpkg, Dockerfile copies `static/`; compose `backup` service (daily gzipped `pg_dump`, 14-day retention) with `scripts/backup-loop.sh` |
| 2026-12-17 | Own-Wi-Fi deployment: `restart: unless-stopped` on `db`/`web` in compose, new runbook `docs/local-network.md` (firewall rule, fixed IP, plain-HTTP cookie settings) |
| 2026-12-17 | CSP `font-src` now allows `data:` so FullCalendar's embedded arrow icon font loads (calendar prev/next buttons showed empty boxes) |
| 2026-12-17 | Removed the one-off Firestore import (`import-firestore`, `legacy_import.py`, `requirements-migrate.txt`, its tests) and every Firebase reference |
| 2026-11-09 | `failed-login-alert` waits for PostgreSQL (`pg_isready` loop) before querying: on k3s the NetworkPolicy allow rules arrive a few seconds after pod start, so the first connection was refused (same cause as the earlier backup-job fix); found by triggering the job against the live cluster |
| 2026-11-09 | Round-two hardening: `REQUIRE_MFA_FOR_ADMINS` (administrators confined to two-factor set-up, cannot turn it off) and `flask reset-mfa`; `failed-login-alert` CronJob (+ `alert` NetworkPolicy, SNS publish via the instance role); erasing a patient also removes matching appointment entries; PostgreSQL pod read-only root filesystem (tested on a throwaway pod; Trivy exception removed); `deploy/rollback-drill.sh` run and passed; hostname moved to `deploy/site.env` |
| 2026-11-08 | CI deploy job: `aws-actions/configure-aws-credentials` updated 5.1.1 → 6.3.0 (still pinned to a commit SHA; same OIDC role, region and inputs) |
| 2026-11-09 | CI actions updated (still pinned to commit SHAs): checkout 7.0.1, setup-python 7.1.0, docker login 4.7.0, build-push 7.4.0, setup-buildx 4.4.1 (applied as one grouped change instead of five Dependabot PRs that would conflict and deploy five times) |
| 2026-11-09 | Python libraries updated: Flask-Limiter 4.1.1, SQLAlchemy 2.1.8, redis 7.4.1 (Dependabot's redis 8.1.0 rejected: outside the range `limits` supports), firebase-admin >=7.7.0 for the one-off import; CI gains a Redis service and a real-Redis rate-limit test; Dependabot ignores redis major updates |
| 2026-11-08 | SSM deploy document uses `sh`-compatible `set -eu` (the first automatic deploy attempt failed on `set -o pipefail` before changing anything; fixed in AWS and in `deploy/ssm-document.json`, with a test); first automatic deploy of `1f688e2` succeeded |
| 2026-11-08 | Continuous deployment: `deploy` job in `ci.yml` (OIDC role `lumieree-github-deploy`, SSM document `lumieree-deploy`), `deploy/deploy.sh` (migrate, roll out, verify image, smoke test, automatic rollback), post-deploy smoke test from the runner, `tests/test_deploy_config.py`; runbook §13 / §17 |
| 2026-11-08 | Fixed the `images:` override in `overlays/production` and `overlays/aws-k3s` (it matched `lumieree`, which the base had already renamed, so the pinned tag was ignored and pods ran `:latest`); runbook verifies the running image |
| 2026-11-08 | Security hardening: optional TOTP two-factor (`/login/mfa`, `/settings/mfa/*`, users columns), `audit_log` table + `/admin/audit`, per-patient export (`/patients/<id>/export.json`), CSP nonce without `'unsafe-inline'` scripts, SRI on CDN assets (dead FullCalendar CSS/locales URLs fixed), Trivy + Dependabot + pinned Actions/base images in CI (Trivy found and the Dockerfile now fixes fixable `zlib1g` and pip-tooling findings in the image), manual ZAP baseline workflow, `segno` dependency, migration `0002_mfa_audit`; AWS: k3s secrets encryption, Session Manager with port 22 closed, daily EBS snapshots, CloudTrail, uptime alarm |
| 2026-11-07 | S3 backup job waits for PostgreSQL (`pg_isready` loop) before `pg_dump`: k3s programs NetworkPolicy allow rules a few seconds after pod start, so the first connection was refused; runbook marked as executed end to end with tested notes (Free-plan instance type, full-SHA image tag) |
| 2026-11-07 | CI image job lower-cases the GitHub owner in the GHCR image name (mixed-case owners made the build fail) |
| 2026-11-07 | Added the AWS reference deployment: `k8s/overlays/aws-k3s` (S3 backup CronJob, extra NetworkPolicies), `k8s/addons/cluster-issuer.yaml`, and a full EC2 + k3s + S3 + DuckDNS runbook in `docs/deployment.md` |
| 2026-11-06 | Migrated from Firebase to PostgreSQL; restructured into an application factory with blueprints; added CSRF, RBAC, rate limiting, security headers, tests, Docker, Kubernetes manifests, CI, and the docs-sync tooling |
