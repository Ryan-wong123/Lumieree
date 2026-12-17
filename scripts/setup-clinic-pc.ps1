# One-time setup of the PC that hosts Lumieree on the clinic's own Wi-Fi.
# Double-click Setup-Clinic-PC.bat (or run this file). It asks for administrator permission, then:
#   1. uses the .env in the project folder (creates one with random secrets only if it is missing) and creates the backup folder
#   2. opens Windows Firewall for port 8080 on every network type (Public, Private, Domain)
#   3. turns off automatic sleep / hibernate while plugged in
#   4. registers a sign-in task that starts Docker Desktop and Lumieree automatically
#   5. starts Lumieree and opens it in the browser at this PC's current address (type that same address on the tablets)
# It is safe to run again. ASCII only on purpose (Windows PowerShell 5.1 reads scripts as ANSI).
param(
    [string]$TargetUser = "$env:USERDOMAIN\$env:USERNAME",
    [string]$TargetProfile = $env:USERPROFILE
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot

$principal = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host 'Windows will now ask for administrator permission...'
    Start-Process powershell.exe -Verb RunAs -ArgumentList @(
        '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"",
        '-TargetUser', "`"$TargetUser`"", '-TargetProfile', "`"$TargetProfile`"")
    exit
}

function Step($t) { Write-Host ''; Write-Host "== $t" -ForegroundColor Cyan }
function New-Secret([int]$n) {
    $chars = [char[]]'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789'
    $bytes = New-Object byte[] $n
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    -join ($bytes | ForEach-Object { $chars[$_ % $chars.Length] })
}
function Get-AcTimeout([string]$setting) {
    $m = powercfg /query SCHEME_CURRENT SUB_SLEEP $setting | Select-String 'Current AC Power Setting Index:\s*0x([0-9a-fA-F]+)'
    if ($m) { return [Convert]::ToInt32($m.Matches[0].Groups[1].Value, 16) }
    return $null
}
function Write-Utf8([string]$path, [string]$text) {
    [IO.File]::WriteAllText($path, $text, (New-Object Text.UTF8Encoding($false)))
}

try {
    Step 'Checking Docker'
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw 'Docker is not installed. Install Docker Desktop first (https://www.docker.com/products/docker-desktop/), then run this again.'
    }
    Write-Host 'Docker found.'

    Step 'Settings file (.env) and backup folder'
    $downloads = Join-Path $TargetProfile 'Downloads'
    $backupDir = Join-Path $downloads 'Lumieree-backups'
    New-Item -ItemType Directory -Force -Path $backupDir | Out-Null
    $envPath = Join-Path $root '.env'
    if (-not (Test-Path $envPath)) {
        $text = @"
# Local settings for docker compose. Never share this file.
BOOTSTRAP_ADMIN_USERNAME=admin
BOOTSTRAP_ADMIN_PASSWORD=$(New-Secret 20)
SECRET_KEY=$(New-Secret 64)
POSTGRES_PASSWORD=$(New-Secret 24)
# Daily backup hour, Singapore time (24h clock). Backups are never deleted.
BACKUP_HOUR_SGT=18
"@
        Write-Utf8 $envPath ($text -replace "`r`n", "`n")
        Write-Host "No .env found: created $envPath with random secrets. The admin password is inside that file."
    } else {
        Write-Host "Using the existing .env in the project folder."
    }
    Write-Host "Backups will be saved in: $backupDir"

    Step 'Firewall: allow port 8080 on all network types'
    $ruleName = 'Lumieree 8080'
    if (Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue) {
        Set-NetFirewallRule -DisplayName $ruleName -Profile Any
        Write-Host 'Rule already existed; now applies to every network type.'
    } else {
        New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Protocol TCP -LocalPort 8080 -Action Allow -Profile Any | Out-Null
        Write-Host 'Rule created.'
    }

    Step 'Power: never sleep or hibernate while plugged in'
    # Remember the original timeouts (once) so Uninstall-Clinic-PC.bat can put them back exactly.
    $savedPower = Join-Path $root 'clinic-pc-original-settings.json'
    if (-not (Test-Path $savedPower)) {
        $orig = @{ standby_ac_seconds = (Get-AcTimeout 'STANDBYIDLE'); hibernate_ac_seconds = (Get-AcTimeout 'HIBERNATEIDLE') }
        Write-Utf8 $savedPower ($orig | ConvertTo-Json)
        Write-Host "Saved your original sleep settings to $savedPower"
    }
    powercfg /change standby-timeout-ac 0
    powercfg /change hibernate-timeout-ac 0
    Write-Host 'Done.'

    Step 'Start Lumieree automatically at every sign-in'
    $startScript = Join-Path $PSScriptRoot 'start-lumieree.ps1'
    $action = New-ScheduledTaskAction -Execute 'powershell.exe' -WorkingDirectory $root `
        -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$startScript`""
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $TargetUser
    $taskPrincipal = New-ScheduledTaskPrincipal -UserId $TargetUser -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -ExecutionTimeLimit (New-TimeSpan -Hours 1)
    Register-ScheduledTask -TaskName 'Lumieree Start' -Action $action -Trigger $trigger -Principal $taskPrincipal `
        -Settings $settings -Force | Out-Null
    Write-Host "Task 'Lumieree Start' registered for $TargetUser."

    Step 'Starting Lumieree now (the first build can take a few minutes; the browser opens when it is ready)'
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $startScript
    if ($LASTEXITCODE -ne 0) { Write-Warning "Start-up reported a problem. See $root\start-lumieree.log" }
    else {
        $url = (Get-Content (Join-Path $root 'lumieree-address.txt') -ErrorAction SilentlyContinue | Select-Object -First 1)
        Write-Host "Lumieree is open in your browser. On the tablets and phones, type the same address: $url" -ForegroundColor Green
    }

    Write-Host ''
    Write-Host 'Each time someone signs in to this PC, Lumieree starts and the browser opens at the PC''s current address.'
    Write-Host 'Type that same address on the tablets and phones. If the router ever gives the PC a different address,'
    Write-Host 'the browser shows the new one (a router address reservation prevents this but is optional).'
} catch {
    Write-Host ''
    Write-Host "Setup stopped: $($_.Exception.Message)" -ForegroundColor Red
}
Write-Host ''
Read-Host 'Press Enter to close this window'
