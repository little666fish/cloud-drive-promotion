<#
    Stop the process listening on port 8899.
    Usage: powershell -ExecutionPolicy Bypass -File scripts\stop_bg.ps1
#>
$ErrorActionPreference = "SilentlyContinue"
$conn = Get-NetTCPConnection -LocalPort 8899 -State Listen
if (-not $conn) {
    Write-Host "No process is listening on 8899."
    exit 0
}
$pids = $conn.OwningProcess | Sort-Object -Unique
foreach ($id in $pids) {
    $proc = Get-Process -Id $id
    Write-Host ("Stopping PID {0} ({1})" -f $id, $proc.ProcessName)
    Stop-Process -Id $id -Force
}
Write-Host "Stopped."
