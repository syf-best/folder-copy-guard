# -*- coding: utf-8 -*-
# VaultCopyGuard 卸载脚本（需管理员权限）
# 用法：powershell -ExecutionPolicy Bypass -File scripts\uninstall.ps1
param(
    [string]$GuardDir = (Split-Path -Parent $PSScriptRoot)
)
$ErrorActionPreference = "SilentlyContinue"
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host "提示：建议以管理员身份运行。"
}

# 停止守护
$exe = Join-Path $GuardDir "vault_copy_guard.exe"
if (Test-Path $exe) {
    try { & $exe stop 2>$null | Out-Null } catch {}
}
Get-Process vault_copy_guard -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue

# 删除计划任务
Unregister-ScheduledTask -TaskName "VaultCopyGuard_Watchdog" -Confirm:$false -ErrorAction SilentlyContinue | Out-Null
Unregister-ScheduledTask -TaskName "VaultCopyGuard_LogCheck_Daily" -Confirm:$false -ErrorAction SilentlyContinue | Out-Null
# 清理 ETW 会话
try {
    $lines = & logman query -ets 2>$null
    foreach ($line in $lines) {
        $parts = "$line".Trim() -split '\s+'
        if ($parts.Count -gt 0 -and $parts[0] -like "VaultCopyGuard_ETW_*") {
            & logman stop $parts[0] -ets 2>$null | Out-Null
        }
    }
} catch {}
Write-Host "已停止守护并移除 VaultCopyGuard 计划任务。日志与配置保留在 $GuardDir，如需彻底删除请手动删除该目录。"