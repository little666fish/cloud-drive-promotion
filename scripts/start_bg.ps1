<#
    后台启动（不占用当前终端）。日志写到 logs\server.out.log / logs\server.err.log
    用法： powershell -ExecutionPolicy Bypass -File scripts\start_bg.ps1
#>
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
New-Item -ItemType Directory -Force -Path "logs" | Out-Null

$existing = Get-NetTCPConnection -LocalPort 8899 -State Listen -ErrorAction SilentlyContinue
if ($existing) {
    Write-Host "端口 8899 已在监听，服务应该已在运行。"
    exit 0
}

Start-Process -FilePath "python" `
    -ArgumentList "main.py" `
    -WorkingDirectory $root `
    -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $root "logs\server.out.log") `
    -RedirectStandardError (Join-Path $root "logs\server.err.log")

Write-Host "已后台启动，日志： logs\server.out.log"
