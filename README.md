# Lumieree

Multi-tenant point-of-sale and clinic-management web app for Traditional Chinese Medicine clinics: patients, visits
and prescriptions, front-desk dispensing queue, medicine inventory (with barcode scanning and CSV import),
appointments, bilingual (English / 中文) PDF receipts, and an admin dashboard.

Stack: Python 3.13 · Flask · PostgreSQL 16 · SQLAlchemy 2 / Alembic · Docker.

## Setup

### A. Clinic PC on its own Wi-Fi (no cloud, works offline)

One Windows PC runs Lumieree in Docker; iPads, iPhones, Android phones and tablets on the same Wi-Fi open it in a
browser.

1. Install **Docker Desktop** on the PC, open it once, accept its terms and wait until it is running. Sign in to
   Windows with the account the clinic will use every day. Internet is needed for this first run only (it downloads the
   database and Python images); afterwards everything works offline.
2. Copy this project folder to the PC (it includes the `.env` settings file, which holds the admin password and
   secrets).
3. Double-click **`Setup-Clinic-PC.bat`** and accept the administrator prompt. It:
   * uses the `.env` in the project folder (it only creates one with random secrets if the file is missing) and
     creates the backup folder `Downloads\Lumieree-backups`;
   * opens Windows Firewall for port 8080 (all network types, so the Wi-Fi may stay "Public");
   * turns off automatic sleep/hibernate while plugged in;
   * registers the sign-in task "Lumieree Start", which starts Docker Desktop and Lumieree every time someone signs in
     to the PC;
   * starts Lumieree and opens it in the browser at the PC's current address, e.g. `http://192.168.1.50:8080`.
4. On every tablet/phone connected to the same Wi-Fi, type **the address shown in the PC's browser** (it is also saved
   in `lumieree-address.txt`). Bookmark it or "Add to Home Screen".
5. Log in as `admin` with the `BOOTSTRAP_ADMIN_PASSWORD` from `.env`, then create the staff accounts.

After this, nothing needs to be run again: each time someone signs in to the PC, Docker and Lumieree start and the
browser opens at the current address. If the router ever gives the PC a different address, the browser shows the new
one and the tablets need it (reserving the PC's address in the router prevents this but is optional). The PC does not
need any BIOS setting: someone switches it on and signs in each morning.

**To stop Lumieree starting automatically** (undo the set-up): make sure Docker Desktop is running, then double-click
**`Uninstall-Clinic-PC.bat`** and click Yes on the administrator prompt. Nothing else is asked. It:

* removes the "Lumieree Start" sign-in task;
* stops the site with `docker compose down` (this is needed because the containers would otherwise restart together
  with Docker Desktop);
* removes the "Lumieree 8080" firewall rule;
* restores the sleep/hibernate settings that the set-up saved.

It never deletes the database, the backups or `.env`. When the window says "Done", press Enter to close it. If Docker
Desktop was not running, the site could not be stopped: start Docker Desktop and run the file again.

Afterwards, to start the site by hand: open Docker Desktop and run `docker compose up -d` in the project folder. To set
everything up again, double-click `Setup-Clinic-PC.bat`.

**Daily backup**: every day at 18:00 Singapore time a gzipped database dump is saved to
`Downloads\Lumieree-backups`. Old backups are never deleted, and a missed one is made up when the PC is next started.
Copy the folder to a USB drive or another PC regularly. To restore a backup (replaces all current data; Git Bash or WSL):

```
docker compose down -v
docker compose up -d db
gunzip -c <backup folder>/lumieree-YYYYmmdd-HHMMSS.sql.gz | docker compose exec -T db psql -U lumieree -d lumieree
docker compose up -d
```

Wait a few seconds after the second command for the database to accept connections.

**Daily use**: sign in to the PC; the site starts by itself (allow a few minutes after sign-in). Stop with
`docker compose down` (keeps data); `docker compose down -v` deletes all data.

Security notes: use a strong Wi-Fi password (WPA2/WPA3), never forward port 8080 on the router, keep the PC in a locked
room, and use strong Lumieree passwords. Traffic is plain HTTP on the clinic network. The inventory camera scanner
needs HTTPS or `localhost`, so it does not work from other devices (typing the code still works).

### B. Developer machine with Docker

The repository ships a `.env` next to `docker-compose.yml`; edit it, or create one like this:

```
BOOTSTRAP_ADMIN_USERNAME=admin
BOOTSTRAP_ADMIN_PASSWORD=<12+ characters>
SECRET_KEY=<random, 32+ characters>
POSTGRES_PASSWORD=<random>
```

```bash
docker compose up -d --build     # PostgreSQL, migrations + first admin, web on :8080, daily backup service
# open http://localhost:8080 and sign in with the bootstrap admin
```
`POSTGRES_PASSWORD` only applies when the database is first created;
`docker compose down -v` resets it (and deletes all data).

### C. Railway (hosted, optional)

Railway can build the project from its `Dockerfile` and provides a managed PostgreSQL database. Only do this if clinic
staff must reach the site from outside the clinic network. The data then lives on a third-party server, so check your
data-protection obligations (e.g. Singapore PDPA) first. The repository must stay **private** (it contains `.env`), and
the values in that `.env` must not be reused: set your own in Railway.

1. Push the repository to GitHub (private).
2. In Railway: **New Project → Deploy from GitHub repo**. It detects the `Dockerfile` and builds it.
3. Add a database: **New → Database → PostgreSQL**.
4. On the web service, set these variables:

   | Variable | Value |
   | --- | --- |
   | `APP_ENV` | `production` |
   | `SECRET_KEY` | random string, at least 32 characters (the app refuses to start without it in production) |
   | `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` (reference to the database service; the app converts it to the psycopg 3 driver) |
   | `TRUSTED_PROXY_COUNT` | `1` (the client IP and HTTPS are read from Railway's proxy) |
   | `BOOTSTRAP_ADMIN_USERNAME` | username of your first super admin, e.g. `admin` |
   | `BOOTSTRAP_ADMIN_PASSWORD` | its password (12+ characters; pick a strong one, this is a public site) |
   | `REQUIRE_MFA_FOR_ADMINS` | `false` to keep two-factor optional (it is on by default when `APP_ENV=production`) |
   | `CLINIC_NAME` | clinic name on receipts, e.g. `Harmony TCM Healthcare` |
   | `CLINIC_NAME_ZH` | Chinese clinic name on receipts |
   | `CLINIC_REG_NO` | clinic registration number on receipts |
   | `CLINIC_ADDRESS` | address and phone line on receipts |
   | `POSTGRES_PASSWORD` | the database password. Railway's Postgres service creates it; the app does not read it (it uses `DATABASE_URL`), so it is optional on the web service |
   | `BACKUP_HOUR_SGT` | `18`. Only used by the compose `backup` service, which does not run on Railway, so it has no effect there |

5. In the web service settings, set the **pre-deploy command** to exactly
   `sh -c "flask db upgrade && flask ensure-super-admin"` (the same two steps the `migrate` service runs in Docker
   Compose; the `sh -c` wrapper makes sure both run), and the health check path to `/healthz`. Changing a setting does
   not re-run it: trigger a new deployment, and check that the deploy log shows "Super admin created: …" (or "A super
   admin already exists") right after the migration lines. If that line is missing, no account was created and every
   login fails with invalid credentials. Leave the
   **start command** empty: the image's own `CMD` starts gunicorn on Railway's `$PORT`.
6. Choose the Southeast Asia (Singapore) region if it is offered, then under **Networking** generate a domain (HTTPS is
   automatic) or attach your own.
7. Open the site and sign in with the bootstrap admin (the variables are only read while no super admin exists:
   changing `BOOTSTRAP_ADMIN_PASSWORD` later does not change the existing account's password). That account is a super admin and only sees the account pages:
   create the clinic's `staff` account on the **Super Admin** page and sign in with that to use the clinic pages.

Notes: the compose `backup` service does not run on Railway, so use Railway's database backups or schedule your own
`pg_dump`; to update, push to the connected branch and Railway rebuilds and runs the pre-deploy command; Railway bills
by usage (check its current pricing).
