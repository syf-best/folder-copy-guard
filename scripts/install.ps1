# -*- coding: utf-8 -*-
# VaultCopyGuard 安装脚本（需管理员权限）
# 用法：右键 PowerShell 以管理员身份运行：
#   powershell -ExecutionPolicy Bypass -File scripts\install.ps1
# 作用：注册看门狗计划任务（每分钟）和每日日志巡检（默认 15:00），并启动守护。
param(
    [string]$GuardDir = (Split-Path -Parent $PSScriptRoot),
    [string]$LogCheckTime = "15:00"
)
$ErrorActionPreference = "Stop"
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "请以管理员身份运行本脚本（ETW/logman 与计划任务需要管理员权限）。"
}

$config = Join-Path $GuardDir "config.json"
if (-not (Test-Path $config)) {
    Copy-Item (Join-Path $GuardDir "config.example.json") $config
    Write-Host "已生成 config.json（从 config.example.json 复制）。请先编辑 protected_roots 等字段，再重新运行本脚本。"
    Write-Host "config: $config"
    exit 1
}
$notify = Join-Path $GuardDir "notify.json"
if (-not (Test-Path $notify)) {
    Copy-Item (Join-Path $GuardDir "notify.example.json") $notify
}

$pyCmd = Get-Command python.exe -ErrorAction SilentlyContinue
if (-not $pyCmd) { throw "未找到 python.exe，请先安装 Python 3 并加入 PATH。" }
$pyw = Join-Path (Split-Path -Parent $pyCmd.Source) "pythonw.exe"
if (-not (Test-Path $pyw)) { $pyw = $pyCmd.Source }

# 看门狗：每分钟运行
$wdAction = New-ScheduledTaskAction -Execute $pyw -Argument "`"$GuardDir\wd.py`""
$wdTrigger = New-ScheduledTaskTrigger -Once -At ((Get-Date).AddMinutes(1)) -RepetitionInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName "VaultCopyGuard_Watchdog" -Action $wdAction -Trigger $wdTrigger -Force | Out-Null

# 每日日志巡检
$logAction = New-ScheduledTaskAction -Execute $pyw -Argument "`"$GuardDir\daily_log_check.py`""
$logTrigger = New-ScheduledTaskTrigger -Daily -At $LogCheckTime
Register-ScheduledTask -TaskName "VaultCopyGuard_LogCheck_Daily" -Action $logAction -Trigger $logTrigger -Force | Out-Null

# 启动守护
$exe = Join-Path $GuardDir "vault_copy_guard.exe"
if (Test-Path $exe) {
    Start-Process -FilePath $exe -ArgumentList @("--config", $config) -WorkingDirectory $GuardDir
} else {
    Start-Process -FilePath $pyw -ArgumentList @("`"$GuardDir\src\vault_copy_guard.py`"", "--config", "`"$config`"") -WorkingDirectory $GuardDir
}
Write-Host "已注册计划任务：VaultCopyGuard_Watchdog（每分钟）、VaultCopyGuard_LogCheck_Daily（$LogCheckTime）"
Write-Host "已尝试启动守护。查看日志：$GuardDir\guard.log"