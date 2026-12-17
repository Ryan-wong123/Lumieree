# Reverts what Setup-Clinic-PC.bat did, so Lumieree no longer starts by itself:
#   1. removes the "Lumieree Start" sign-in task
#   2. stops the containers (docker compose down, no question asked) so Docker Desktop does not bring them back on its own
#   3. removes the "Lumieree 8080" firewall rule
#   4. puts back the sleep / hibernate timeouts that were saved by the set-up
# It never deletes the database, the backups, the .env file or the project folder. ASCII only on purpose.
param(
    [string]$TargetProfile = $env:USERPROFILE
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot

$principal = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host 'Windows will now ask for administrator permission...'
    Start-Process powershell.exe -Verb RunAs -ArgumentList @(
        '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"", '-TargetProfile', "`"$TargetProfile`"")
    exit
}

function Step($t) { Write-Host ''; Write-Host "== $t" -ForegroundColor Cyan }

try {
    Step 'Remove the start-at-sign-in task'
    if (Get-ScheduledTask -TaskName 'Lumieree Start' -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName 'Lumieree Start' -Confirm:$false
        Write-Host "Task 'Lumieree Start' removed."
    } else { Write-Host 'No such task (already removed).' }

    Step 'Stop Lumieree'
    Write-Host 'The containers restart whenever Docker Desktop starts, so they are stopped as well.'
    Write-Host 'Your data is kept (patients, appointments and backups are not deleted).'
    if (Get-Command docker -ErrorAction SilentlyContinue) {
        Push-Location $root
        try {
            cmd /c "docker compose down 2>&1"
            if ($LASTEXITCODE -eq 0) { Write-Host 'Lumieree stopped.' }
            else { Write-Warning 'Could not stop it (is Docker Desktop running?). Start Docker Desktop and run this again.' }
        } finally { Pop-Location }
    } else { Write-Host 'Docker is not installed; nothing to stop.' }

    Step 'Remove the firewall rule'
    if (Get-NetFirewallRule -DisplayName 'Lumieree 8080' -ErrorAction SilentlyContinue) {
        Remove-NetFirewallRule -DisplayName 'Lumieree 8080'
        Write-Host "Rule 'Lumieree 8080' removed."
    } else { Write-Host 'No such rule (already removed).' }

    Step 'Restore the sleep and hibernate settings'
    $saved = Join-Path $root 'clinic-pc-original-settings.json'
    if (Test-Path $saved) {
        $o = Get-Content -Raw $saved | ConvertFrom-Json
        foreach ($pair in @(@('standby-timeout-ac', $o.standby_ac_seconds), @('hibernate-timeout-ac', $o.hibernate_ac_seconds))) {
            if ($null -ne $pair[1]) {
                $minutes = [int][Math]::Round($pair[1] / 60)
                powercfg /change $pair[0] $minutes
                Write-Host "$($pair[0]) back to $minutes minute(s) (0 = never)."
            }
        }
        Remove-Item $saved -Force
    } else {
        Write-Host 'No saved settings found (set-up was run before this feature or already reverted); sleep settings left as they are.'
        Write-Host 'Change them in Settings > System > Power if needed.'
    }

    Write-Host ''
    Write-Host 'Done. Lumieree will not start by itself any more.' -ForegroundColor Green
    Write-Host 'To start it by hand later: open Docker Desktop, then run "docker compose up -d" in the project folder.'
    Write-Host 'To set everything up again: double-click Setup-Clinic-PC.bat.'
} catch {
    Write-Host ''
    Write-Host "Revert stopped: $($_.Exception.Message)" -ForegroundColor Red
}
Write-Host ''
Read-Host 'Press Enter to close this window'
