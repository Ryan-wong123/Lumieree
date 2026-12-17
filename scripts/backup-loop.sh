#!/bin/sh
# Daily PostgreSQL backup loop for the docker-compose `backup` service (own-Wi-Fi deployment).
# Dumps once a day at BACKUP_HOUR_SGT:00 Singapore time (UTC+8, no daylight saving) into /backups as
# lumieree-YYYYmmdd-HHMMSS.sql.gz (timestamp in Singapore time). Old backups are never deleted.
# If the most recent scheduled time (18:00 SGT) passed without a backup (PC was off), one runs as soon as the service starts.
set -u
HOUR="${BACKUP_HOUR_SGT:-18}"
SGT=28800

stamp() { date -u -d "@$(($(date +%s) + SGT))" +%Y%m%d-%H%M%S; }

dump() {
  s="$(stamp)"
  tmp="/backups/.lumieree-$s.partial"
  if pg_dump -h db -U lumieree -d lumieree --no-owner | gzip > "$tmp" && [ -s "$tmp" ]; then
    mv "$tmp" "/backups/lumieree-$s.sql.gz"
    echo "backup ok: lumieree-$s.sql.gz"
  else
    rm -f "$tmp"
    echo "backup FAILED at $s" >&2
  fi
}

mkdir -p /backups
now="$(date +%s)"
target=$(( (HOUR * 3600 - SGT + 86400) % 86400 ))   # seconds after 00:00 UTC
since_slot=$(( (now % 86400 - target + 86400) % 86400 ))   # seconds since the last scheduled time
age_min=$(( since_slot / 60 + 1 ))
if [ -z "$(find /backups -maxdepth 1 -name 'lumieree-*.sql.gz' -mmin "-$age_min" 2>/dev/null)" ]; then
  echo "no backup since the last scheduled time: running catch-up backup"
  dump
fi
while true; do
  now="$(date +%s)"
  target=$(( (HOUR * 3600 - SGT + 86400) % 86400 ))   # seconds after 00:00 UTC
  wait=$(( (target - now % 86400 + 86400) % 86400 ))
  [ "$wait" -eq 0 ] && wait=86400
  echo "next backup in ${wait}s (daily at ${HOUR}:00 Singapore time)"
  sleep "$wait"
  dump
done
