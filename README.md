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
