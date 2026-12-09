<#
    Start the console in background. Logs go to logs\server.out.log / logs\server.err.log
    Usage: powershell -ExecutionPolicy Bypass -File scripts\start_bg.ps1
#>
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
New-Item -ItemType Directory -Force -Path "logs" | Out-Null

$existing = Get-NetTCPConnection -LocalPort 8899 -State Listen -ErrorAction SilentlyContinue
if ($existing) {
    Write-Host "Port 8899 is already listening."
    exit 0
}

Start-Process -FilePath "python" `
    -ArgumentList "main.py" `
    -WorkingDirectory $root `
    -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $root "logs\server.out.log") `
    -RedirectStandardError (Join-Path $root "logs\server.err.log")

Write-Host "Started in background. Log: logs\server.out.log"
