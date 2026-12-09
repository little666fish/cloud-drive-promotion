<#
    停止占用 8899 端口的服务进程。
    用法： powershell -ExecutionPolicy Bypass -File scripts\stop_bg.ps1
#>
$ErrorActionPreference = "SilentlyContinue"
$conn = Get-NetTCPConnection -LocalPort 8899 -State Listen
if (-not $conn) {
    Write-Host "没有进程监听 8899。"
    exit 0
}
$pids = $conn.OwningProcess | Sort-Object -Unique
foreach ($id in $pids) {
    $proc = Get-Process -Id $id
    Write-Host ("停止 PID {0} ({1})" -f $id, $proc.ProcessName)
    Stop-Process -Id $id -Force
}
Write-Host "已停止。"
