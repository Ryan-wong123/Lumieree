# Lumieree – Product Requirements Document

> Living document. It describes the product **as implemented on this branch** plus the agreed roadmap. Any change to
> user-visible behaviour, roles, permissions, or data handling must update this file in the same change set
> (see `AGENTS.md`). Technical design lives in [`architecture.md`](architecture.md).

Status: Implemented = in the code today · Planned = not built yet · Last reviewed: 2026-12-18

## 1. Overview

**Lumieree** is a web-based point-of-sale and clinic-management system for Traditional Chinese Medicine (TCM)
clinics, originally built for a single Singapore clinic and now being prepared for **public, multi-clinic use**.
It replaces paper records and spreadsheets with one place to register patients, record consultations, prescribe
medicine and services, dispense at the front desk, keep inventory accurate, schedule appointments, and print receipts.

### 1.1 Problems it solves

* Prescriptions are written by the physician but dispensed and billed by front-desk staff: information gets lost.
* Medicine stock (many herbs, many batches, expiry dates) is hard to keep correct by hand.
* Receipts must be quick to produce and bilingual (English / Chinese).
* Patient data is sensitive and must not leak between clinics.

### 1.2 Goals

1. Fast daily workflow: patient → visit → prescription → dispense → receipt in a few clicks.
2. Correct stock: dispensing deducts inventory exactly once; voiding restores it.
3. Bilingual UI (English / 简体中文) and bilingual receipt header.
4. Safe to host publicly: strict tenant isolation, secure authentication, auditable deployment.
5. Operable: containerised, health probes, migrations, automatic daily backups, one-click set-up of the clinic PC.

### 1.3 Non-goals (for now)

Payment processing / e-invoicing, insurance claims, electronic medical-record interchange, patient-facing portal,
native mobile apps, multi-branch inventory transfers, multiple staff sharing one clinic's data (see §10).

## 2. Users and roles

| Role | Who | Can do |
| --- | --- | --- |
| `staff` | Clinic account used by physician / front desk | Everything in §4 except the audit log and account management (the dashboard and CSV exports included) |
| `admin` | Clinic owner / manager account | Same as `staff` (the dashboard and exports are no longer admin-only) |
| `super_admin` | Platform operator | Only the **Super Admin** (create / edit / disable / delete accounts), **Audit Log** and **Settings** pages and the language toggle; every clinic page (patients, inventory, front desk, appointments, dashboard) is unavailable and redirects to the account list. Created only through the CLI |

**Tenancy:** each account is its own tenant. Patients, visits, medicines, queue items and appointments are visible
only to the account that created them. Deleting an account deletes all of its data.

## 3. Key user journeys

1. **Consultation.** Physician opens a patient → *Visits* → records condition, adds medicines (autocomplete shows
   stock) and services (free text with price), writes notes / discharge advice → **Save draft** (restored
   next time) or **Confirm**. A confirmed visit with medicines is sent to the front-desk queue.
2. **Dispensing.** Front desk sees the waiting queue → **Mark completed** (stock is deducted once) → receipt page →
   tick the lines to bill (or enter a custom line) → **Generate PDF receipt**. **Void** returns the order to waiting
   and restores stock.
3. **Inventory.** Add medicines/batches, edit, adjust stock, import a CSV, scan or type a barcode.
4. **Scheduling.** Pick a date on the calendar, fill the hourly grid (10:00–20:00), save; colours show how busy each day is.
5. **Management.** Clinic staff review the dashboard (visits and completed orders in a date range, low stock) and exports CSVs.
6. **Platform operations.** Super admin creates clinic accounts with a temporary password; the clinic sees a warning
   recommending a new password until they change it, but can use every page meanwhile.

## 4. Functional requirements

### 4.1 Accounts and access (Implemented)

| ID | Requirement |
| --- | --- |
| AUTH-1 | Sign in with username + password; one generic error for wrong password, unknown user or disabled account |
| AUTH-2 | Passwords ≥ 12 characters, stored as salted scrypt hashes; users may change their username (login name, unique, stored lower-case) and password in Settings (no current-password prompt); the e-mail is no longer editable there (a super admin can still edit it) |
| AUTH-3 | Login attempts are rate limited per client IP |
| AUTH-4 | Sessions last 8 hours; deactivation, role change or password change takes effect immediately |
| AUTH-5 | Accounts created by a super admin, or whose password a super admin reset, show a warning banner on every page recommending a password change in Settings until the user changes it; the warning does not block any page |
| AUTH-6 | Super admin can create (`staff`/`admin`), edit role / username / active flag, reset passwords and delete accounts; cannot disable, demote or delete themselves or the last active super admin |
| AUTH-7 | The first super admin is created from the CLI (`create-super-admin`) or the idempotent bootstrap (`ensure-super-admin`) |
| AUTH-8 | `/admin/dashboard` and CSV exports are available to `staff` and `admin` accounts; account management and the audit log require `super_admin`; a `super_admin` can reach only those pages and Settings |
| AUTH-9 | Any user can turn on two-factor authentication in Settings: scan a QR code (or type the key) into an authenticator app and confirm with a 6-digit code. Sign-in then needs the password **and** a code |
| AUTH-10 | Each code works once; the second step must be completed within 5 minutes and 5 tries, and is rate limited |
| AUTH-11 | Turning two-factor on shows 8 one-time recovery codes exactly once; each works once. Turning it off needs the current password and a code (or a recovery code) |
| AUTH-12 | A super admin can reset another user's two-factor (lost device and codes); the user's other sessions are signed out |
| AUTH-13 | Two-factor is **optional for every account**, administrators included: it is only active once the user turns it on in Settings (and can turn it off there). An operator may force it for `admin` / `super_admin` accounts with `REQUIRE_MFA_FOR_ADMINS`; that switch is off unless `APP_ENV=production` |
| AUTH-14 | Break-glass: an operator can turn off one account's two-factor with `flask reset-mfa --username <name>` (audited; the user is signed out and, if their role requires it, must set it up again) |

### 4.2 Patients (Implemented)

| ID | Requirement |
| --- | --- |
| PAT-1 | Create / edit / delete patients: name (required), NRIC/ID, date of birth, gender, contact, e-mail, address |
| PAT-2 | Medical history: yes/no for diabetes, hypertension, heart disease, asthma, stroke, kidney disease, high cholesterol; taking western medicine (+ duration); other conditions; drug allergies. Every yes/no answer is optional (left blank = not recorded); only the western-medicine duration is required when "Yes" is chosen |
| PAT-3 | Search by name, contact or NRIC (case-insensitive; wildcard characters are treated literally) |
| PAT-4 | The list shows each patient's confirmed-visit count |
| PAT-5 | Deleting a patient deletes their visits; queue history is kept and shown as "Unknown (Deleted)" |
| PAT-6 | **Export data** on the patient list downloads (as `<patient name>.pdf`) everything held about one patient (record and all visits, including drafts) as a readable PDF (personal details, medical history, each visit with medications, services, fee, notes and advice), for access requests |
| PAT-7 | Deleting a patient is the erasure path for deletion requests. It also deletes that clinic's appointment entries for the patient, matched by name (case-insensitive) and, when both the patient and the entry have a contact number, by that number; the number of entries removed is shown and audited |

### 4.2a Audit log (Implemented)

| ID | Requirement |
| --- | --- |
| AUD-1 | The system records sign-ins (success, failure, second-factor failure, recovery-code use), logouts, password / username / two-factor changes, patient view / create / update / export / erase, visit create / update / delete, receipt views and PDFs, CSV exports, and account management, each with who, when, which record and the client IP |
| AUD-2 | The super admin reads the log at **Audit Log** (newest first, filter by event prefix, paged), covering every account; clinic accounts cannot open it |
| AUD-3 | Entries cannot be edited or deleted through the application and survive deletion of the user who caused them. The name typed for an unknown user is never stored |

### 4.3 Visits and prescriptions (Implemented)

| ID | Requirement |
| --- | --- |
| VIS-1 | A visit records date, condition, prescribed medicines (name and quantity, entered in separate Pills, Grams and Bottle sections that set the unit), services with prices, notes and discharge advice |
| VIS-2 | **Save draft** keeps one draft per patient, replacing any earlier one, and pre-fills the form next time; **Confirm** stores the visit and removes the draft |
| VIS-3 | Confirming a visit that has medicines creates a front-desk queue item |
| VIS-4 | Medicine autocomplete lists only medicines that are in stock, with their live stock; running totals for each medicine unit (pills, grams, bottle), medicines overall, services and grand total |
| VIS-5 | Past visits are listed oldest → newest and can be filtered by date range |
| VIS-6 | A visit has a Consultation Fee input (between the other-charges subtotal and the grand total); the grand total updates live as it is typed and the fee is stored with the visit |
| VIS-7 | Each past visit has an Edit button that loads it into the visit form; saving updates that visit in place (no new visit). A still-waiting front-desk queue item for the visit is updated with the new medicines (kept even if none remain, since it is also used for the receipt; created if the visit had none); a completed one is left untouched. A Delete button (with confirmation) removes the visit: its waiting front-desk entry is removed too, a completed one stays with all its data (including charges on the receipt). The past-visits table wraps long text vertically and lists medicines and services as bullets. Services and other charges reload into their own sections |

### 4.4 Front desk and receipts (Implemented)

| ID | Requirement |
| --- | --- |
| FD-1 | Queue has *waiting* and *completed* tabs, newest first |
| FD-2 | Completing an item deducts stock for each line (by medicine id, falling back to name), never below zero, and **only once** even if clicked repeatedly |
| FD-3 | Voiding a completed item restores the deducted stock and returns it to waiting |
| FD-4 | Receipt page lists medicines (priced from the current inventory price) and the visit's services with checkboxes |
| FD-5 | The PDF receipt is built on the server from stored data; the browser only chooses which lines to include. A single custom line + total may be entered when nothing is selected |
| FD-6 | PDF header (clinic name in Chinese and English, registration number, address) comes from configuration |
| FD-7 | The visit's Consultation Fee appears on the receipt page as a selectable line (included in the total) and on the PDF as "Consultation Fee" |

### 4.5 Inventory (Implemented)

| ID | Requirement |
| --- | --- |
| INV-1 | A medicine record is one batch: name (Chinese), English name, company, type (pills / grams / bottle), price, stock, expiry date, optional barcode, generated SKU |
| INV-2 | Inventory page groups batches by medicine name; search by name, English name or barcode |
| INV-3 | Add, edit, delete; set stock; adjust by barcode (scan with the camera or type) |
| INV-4 | CSV import (≤ 2 MB, ≤ 5000 rows; headers matched case-insensitively; a bilingual header such as `name/名字` counts as `name`): creates or updates batches by SKU or by name + company + type + expiry |
| INV-5 | Invalid numbers, negative prices/stock and bad dates are rejected with a message (never a server error) |

### 4.6 Appointments (Implemented)

| ID | Requirement |
| --- | --- |
| APT-1 | Calendar with per-day booking counts coloured green (1–2), amber (3–5), red (6+) |
| APT-2 | Daily grid: patient name, contact and free text for each hour 10:00–20:00; saving replaces the day |
| APT-3 | Cancel a single patient's appointment from the grid |
| APT-4 | Names and notes are always displayed as text (no markup execution) |

### 4.7 Dashboard and exports (Implemented, staff and admin)

| ID | Requirement |
| --- | --- |
| DASH-1 | Totals: patients and dispensed/queued prescriptions; visits and completed orders in a chosen date range (default today), the latest 5 of each shown, with a **View all (N)** button at the top right of the section that expands the rest and collapses it again; low-stock list (stock ≤ 10) |
| DASH-2 | CSV exports of confirmed visits and of the queue; spreadsheet formula injection is neutralised |

### 4.8 Language (Implemented)

English and Simplified Chinese UI, switchable at any time, remembered for the session. Missing strings fall back to the key.

## 5. Non-functional requirements

| Area | Requirement | Status |
| --- | --- | --- |
| Security | Tenant isolation on every query; CSRF protection; CSP (no inline scripts without a per-request nonce) and security headers; all third-party front-end assets self-hosted (no external requests); optional two-factor; audit log; no secrets in the repository; production refuses to start with a weak `SECRET_KEY` | Implemented |
| Supply chain | CI scans dependencies, the repository and the container image (Trivy) and fails on fixable HIGH/CRITICAL findings; GitHub Actions and base images are pinned; Dependabot proposes weekly updates | Implemented |
| Privacy | Patient data may include NRIC and medical history. Operators must run the service under applicable law (e.g. Singapore PDPA): access limited to authorised accounts, the PC and its backups kept physically secure, deletion on request (account deletion removes all data). *This document is not legal advice.* | Partly implemented (see §10) |
| Availability | Containers restart automatically (compose restart policy) and the site starts at every Windows sign-in; readiness/liveness probes; single host, no high availability | Implemented |
| Performance | Typical page renders < 300 ms for a clinic-sized dataset (thousands of patients); list pages query only the owner's rows through indexes | Target |
| Scalability | Sized for one clinic on one PC; login rate-limit counters are kept in memory (per worker) | Implemented |
| Data durability | PostgreSQL with a daily logical backup at 18:00 Singapore time (never deleted); restore procedure in the README | Implemented |
| Time zone | All dates and times the clinic sees (today's date, report periods, dashboard / audit / CSV times, receipt and export dates) are Singapore time (UTC+8, no daylight saving); timestamps are stored in UTC | Implemented |
| Accessibility / browsers | Current Chrome, Edge, Safari, Firefox; mobile-friendly layout (Bootstrap) | Target |
| Maintainability | Application factory + blueprints, automated tests on PostgreSQL, linting, docs kept in sync by CI | Implemented |

## 6. Release and deployment requirements

* Single container image built from the `Dockerfile`; configuration only through environment variables (`.env`).
* **Delivery**: CI only tests and scans (it publishes and deploys nothing). The clinic PC rebuilds from the project folder at every sign-in.
* Database changes only through Alembic migrations, applied by the `migrate` service before the web service starts; backward-compatible for one release.
* First super admin created by a bootstrap step, never through the public UI.
* Optional hosted target: Railway (README §C) for access from outside the clinic network; needs a private repository, its own secrets, and a decision on data-protection obligations because patient data then sits on a third-party server.
* Primary target: run `docker compose` on one PC and let phones/tablets on the same
  Wi-Fi browse to `http://<pc-ip>:8080` (plain HTTP, works fully offline, daily automatic database backup at 18:00 Singapore time to the PC's Downloads folder, never deleted; one-click host set-up `Setup-Clinic-PC.bat`).

## 7. Success metrics

* 0 cross-tenant data exposures (guarded by automated isolation tests).
* Stock discrepancies after dispensing/void cycles: 0 in automated tests.
* Median time from "confirm visit" to "receipt PDF" < 1 minute for front-desk staff.
* Deployment frequency without downtime; mean time to restore from backup < 1 hour.

## 8. Dependencies and assumptions

* The camera scanner needs HTTPS (or `localhost`) and a camera, so it does not work over plain-HTTP LAN addresses; barcode entry by typing still works.
* One account = one clinic = one data set. Several people who must share data currently share one login.
* The receipt header is configured per deployment (single clinic identity), not per account.

## 9. Resolved decisions

| Decision | Outcome |
| --- | --- |
| Database | PostgreSQL |
| Authentication | Local accounts with hashed passwords |
| Hosting | Docker Compose on one PC on the clinic Wi-Fi |
| Roles | Dashboard/exports open to clinic accounts (`staff`, `admin`); user management and the audit log restricted to `super_admin`, who has no access to clinic pages |
| Dead features | The unreachable prescription-creation page and prescription receipt route were removed |
| Login identifier | Username (previously a Gmail address was synthesised from the typed name) |
| Two-factor | Optional per account (TOTP app + recovery codes), switched on by the user in Settings; an operator can force it for admins with `REQUIRE_MFA_FOR_ADMINS` (off by default) |

## 10. Known limitations and roadmap

| Item | Priority |
| --- | --- |
| Several users per clinic (shared tenant) with per-user roles (physician vs front desk) | High |
| Per-clinic receipt header and logo (currently per deployment) | High |
| Batch-aware dispensing (FEFO: first-expiry-first-out across batches, expiry warnings) | High |
| Encrypt stored TOTP secrets with a managed key | High |
| Audit log retention policy and an off-database copy; per-address lock-out after repeated failures | Medium |
| Password reset by e-mail | Medium |
| Remove `'unsafe-inline'` from `style-src` (move style attributes into the stylesheet) | Low |
| Metrics endpoint and tracing; alerting on low stock / expiring batches | Medium |
| Receipt numbering sequence and stored receipts (currently generated on demand, numbered by timestamp) | Medium |
| Pagination for very large patient / inventory lists | Low |

## 11. Open questions

1. Which jurisdictions will host clinics (data-residency and retention rules)?
2. Should receipts be immutable records (legal numbering) rather than generated on demand?
3. Is a shared-tenant model (clinic with several users) required before public launch?

## 12. Change log

| Date | Change |
| --- | --- |
| 2026-12-19 | §6: README Railway variable table completed; no requirement change |
| 2026-12-19 | §6: README Railway steps corrected (pre-deploy command wrapped in `sh -c`, how to confirm the first admin was created); no requirement change |
| 2026-12-19 | §6: Dockerfile no longer uses a build-secret mount so the image builds on Railway; no requirement change |
| 2026-12-19 | §6: documented the optional Railway deployment (README §C); no requirement change |
| 2026-12-19 | Everything is Singapore time (new NFR row); DASH-1: the dashboard shows the latest 5 visits and 5 completed orders per section with a View all / Show less button for the rest |
| 2026-12-19 | DASH-1: the dashboard lists every visit and every completed order in the selected period (completed orders were limited to the latest five and ignored the dates); section titles show the period; PAT-6: the export file is named after the patient |
| 2026-12-19 | PAT-6: Export data now downloads a readable PDF instead of a JSON file |
| 2026-12-19 | AUTH-6: the super-admin Create User page no longer has an e-mail field (username, temporary password, role only) |
| 2026-12-19 | Roles: the super admin sees only Audit Log, Settings, Super Admin and the language toggle (all clinic pages redirect to the account list); the Admin dashboard and exports move to staff and admin accounts; the Audit Log becomes super-admin only (AUTH-8, AUD-2, §2, §4.7, §9) |
| 2026-12-19 | AUTH-5: a password set by a super admin no longer forces the user to Settings; a warning banner recommends changing it and disappears once they do |
| 2026-12-18 | AUTH-6: the super-admin edit-user page shows and changes the username (unique, lower-case) instead of the e-mail; the e-mail line and field are removed |
| 2026-12-18 | AUTH-2: Settings no longer asks for the current password when changing username or password (turning two-factor off still does) |
| 2026-12-18 | AUTH-2, AUD-1: the Settings page edits the username instead of the e-mail (current password required); audit event `auth.username_changed` replaces `auth.email_changed` |
| 2026-12-18 | Docs audit: VIS-4 now says out-of-stock medicines are not suggested; AUD-1 lists visit create / update / delete; AUD-4 (already removed) row dropped; AUTH-13 and §9 now say two-factor is optional (enforcement only via `REQUIRE_MFA_FOR_ADMINS`); §5 Privacy no longer requires TLS or encrypted backups; requirement rows reordered |
| 2026-12-18 | VIS-1: the Services Rendered name is a free-text input instead of a dropdown of the service catalogue |
| 2026-12-18 | VIS-4: per-unit medicine subtotals under each of the pills / grams / bottle tables; the Subtotal (Medicines) line is their sum |
| 2026-12-18 | VIS-1: prescribed medicines are entered in three sections (pills, grams, bottle) instead of a per-row unit dropdown |
| 2026-12-18 | VIS-7: deleting a visit removes its waiting queue entry but keeps completed ones (with charges); past-visits table wraps long text and bullets medicines/services |
| 2026-12-18 | VIS-7: delete button on past visits; waiting queue entries are no longer deleted when all medicines are removed |
| 2026-12-18 | VIS-7: edit past visits; waiting queue items follow the edit, completed ones do not; other charges reload into their own section |
| 2026-12-18 | VIS-6, FD-7: Consultation Fee on visits and receipts |
| 2026-12-18 | APPT: appointment table is back to the calendar's width with no scrolling (supersedes the wider-table entries below); name, contact and time-slot cells are auto-growing text areas that get taller when the text is longer than the cell, and Enter does not add a line break; no requirement change |
| 2026-12-18 | APPT: new (unsaved) rows on the appointment page get a cancel button that removes the row from the form; rows are renumbered after any removal so later rows are still saved; no requirement change |
| 2026-12-18 | APPT: appointment table inputs have a minimum width (160 px name/contact, 110 px time slots) and the table extends beyond the calendar column to almost the full window width, with no inner scrollbar; no requirement change |
| 2026-12-18 | PAT-2: the medical-history yes/no radios on the add and edit patient pages are optional (no HTML `required`; the edit page no longer pre-selects "No" for western medicine) |
| 2026-12-18 | INV-4: CSV import accepts bilingual headers (`name/名字`, `selling price/卖价格`, …); only the part before `/` is matched |
| 2026-12-17 | Removed the Redis option for rate limiting (in-memory only; no requirement change) |
| 2026-12-17 | §6: CI reduced to tests and scans; the container image is no longer published to GHCR |
| 2026-12-17 | Removed Kubernetes (manifests and tests): Docker Compose on one PC is the only deployment; availability and scalability requirements reworded accordingly |
| 2026-12-17 | Removed all AWS deployment material (deploy scripts, AWS overlay, CD pipeline, ZAP workflow): no cloud deployment, no automatic deploy, AUD-4 (failed-login e-mail alert) removed, roadmap items GuardDuty / purchased domain dropped; the clinic PC on its own Wi-Fi is the primary target |
| 2026-12-17 | Removed `docs/deployment.md` (AWS runbook) and `docs/local-network.md`, and every reference to them; the clinic-PC setup and restore steps now live only in the README |
| 2026-12-17 | README rewritten with the full clinic-PC, developer and no-Docker setup |
| 2026-12-18 | §5/§6: second routine dependency update (psycopg, SQLAlchemy, ruff, reportlab patch releases); Python stays on 3.13; no requirement change |
| 2026-12-18 | §5/§6: routine dependency updates (gunicorn 27, psycopg 3.3.9, SQLAlchemy 2.1.9, ruff 0.17.5, Python base image); no requirement change |
| 2026-12-18 | §6: own-Wi-Fi option: one-click uninstall script that stops Lumieree starting automatically and restores the PC's settings, without deleting data |
| 2026-12-18 | §6: own-Wi-Fi option: no automatic-sign-in option and no BIOS step (someone signs in each morning); the set-up uses the `.env` shipped in the project folder |
| 2026-12-17 | §6: own-Wi-Fi option: a missed 18:00 backup is made up as soon as the PC is back |
| 2026-12-17 | §6: own-Wi-Fi option: set-up script can turn on automatic Windows sign-in (opt-in, with a plain-text-password warning) so the site returns after a restart or power cut |
| 2026-12-17 | §6: own-Wi-Fi option: firewall opened for all network types, the site opens in the browser at the PC's current address at every start-up, router address reservation optional |
| 2026-12-17 | §6: own-Wi-Fi option: backups at 18:00 SGT without deletion, saved to Downloads; one-click Windows set-up script (firewall, no sleep, start at sign-in) |
| 2026-12-17 | §5/§6/§10: third-party assets are now self-hosted (works offline); the own-Wi-Fi option gets an automatic daily backup; roadmap item "self-host CDN assets" done |
| 2026-12-17 | §6: documented the own-Wi-Fi (no cloud) deployment option for tablets and phones on the clinic network |
| 2026-12-17 | Fixed the appointment calendar's prev/next month buttons rendering as empty boxes (CSP blocked the icon font); no requirement change |
| 2026-12-17 | Removed all Firebase/Firestore code and references (legacy import command, §4.9 data migration) |
| 2026-11-09 | Round-two hardening: AUTH-13/14 (mandatory two-factor for administrators, break-glass reset), AUD-4 (failed-login e-mail alert), PAT-7 (erasure also removes appointment entries); PostgreSQL pod hardened; rollback drill passed; roadmap items done removed, custom-domain item added |
| 2026-11-09 | §5 Supply chain: CI tooling (GitHub Actions) updated to current major versions, still pinned |
| 2026-11-09 | §5 Supply chain: runtime libraries updated (Flask-Limiter 4, SQLAlchemy 2.1); the Redis client is kept on a version the rate limiter supports and CI now tests rate limiting against a real Redis |
| 2026-11-08 | §6: continuous delivery: merges to `main` deploy to production automatically (migrate first, verify, smoke test, automatic rollback), using a keyless AWS role limited to deploying a git SHA |
| 2026-11-08 | §6: releases now really run the pinned image tag (kustomize override fixed for the production and AWS overlays) |
| 2026-11-08 | Security hardening: added AUTH-9…12 (two-factor), PAT-6/7 (patient export and erasure), AUD-1…3 (audit log), supply-chain and CSP/SRI NFRs, AWS operations (Session Manager, snapshots, CloudTrail, uptime alarm); roadmap updated |
| 2026-11-07 | §6: nightly S3 backup job made reliable on k3s (waits for PostgreSQL before dumping); AWS runbook verified end to end |
| 2026-11-07 | §6: release image build now works for mixed-case GitHub owners (lower-cased registry path) |
| 2026-11-07 | §6: documented the AWS reference deployment (EC2 + k3s + S3 backups + DuckDNS) |
| 2026-11-06 | Initial PRD written from the codebase after the PostgreSQL / Kubernetes migration. Documents roles, journeys, requirements AUTH-1…DASH-2, NFRs and roadmap |
