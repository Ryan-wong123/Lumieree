# Starts Docker Desktop (if needed) and brings Lumieree up. Run by the "Lumieree Start" scheduled task at every
# sign-in; safe to run by hand at any time. Output is appended to start-lumieree.log in the project folder.
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$log = Join-Path $root 'start-lumieree.log'
function Log($m) { Add-Content -Path $log -Value ("{0}  {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $m) }

function Test-Docker { cmd /c "docker info >nul 2>&1"; return ($LASTEXITCODE -eq 0) }

Log 'start requested'
# Backups go to Downloads\Lumieree-backups of the signed-in user, whatever this PC's user name is. A value set in the
# environment overrides .env, so the repo's .env does not need a machine-specific path.
$backupDir = Join-Path (Join-Path $env:USERPROFILE 'Downloads') 'Lumieree-backups'
New-Item -ItemType Directory -Force -Path $backupDir | Out-Null
$env:BACKUP_DIR = $backupDir -replace '\\', '/'
Log "backups folder: $backupDir"
if (-not (Test-Docker)) {
    $exe = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
    if (Test-Path $exe) { Log 'starting Docker Desktop'; Start-Process $exe } else { Log 'Docker Desktop not found'; exit 1 }
    $deadline = (Get-Date).AddMinutes(10)
    while (-not (Test-Docker)) {
        if ((Get-Date) -gt $deadline) { Log 'Docker did not become ready within 10 minutes'; exit 1 }
        Start-Sleep -Seconds 5
    }
}
Log 'docker ready, running docker compose up'
$out = cmd /c "docker compose up -d --build 2>&1"
Add-Content -Path $log -Value $out
$code = $LASTEXITCODE
Log "done (exit $code)"
if ($code -ne 0) { exit $code }

# Wait until the site answers, then open it in the default browser at this PC's current Wi-Fi/LAN address, so the
# address bar shows exactly what to type on the tablets and phones.
$ready = $false
for ($i = 0; $i -lt 60 -and -not $ready; $i++) {
    try { Invoke-WebRequest -UseBasicParsing -Uri 'http://localhost:8080/healthz' -TimeoutSec 3 | Out-Null; $ready = $true }
    catch { Start-Sleep -Seconds 3 }
}
$ip = $null
for ($i = 0; $i -lt 40 -and -not $ip; $i++) {   # up to ~2 minutes for Wi-Fi to connect after sign-in
    $cfg = Get-NetIPConfiguration -ErrorAction SilentlyContinue |
        Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq 'Up' } | Select-Object -First 1
    if ($cfg) { $ip = $cfg.IPv4Address.IPAddress } else { Start-Sleep -Seconds 3 }
}
$hostName = if ($ip) { $ip } else { 'localhost' }
$url = "http://${hostName}:8080"
Set-Content -Path (Join-Path $root 'lumieree-address.txt') -Value $url
if ($ready) { Log "opening $url"; Start-Process $url } else { Log 'site did not answer on port 8080 in time' ; exit 1 }
exit 0
