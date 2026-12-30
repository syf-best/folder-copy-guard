# -*- coding: utf-8 -*-
# 构建单文件 exe：powershell -ExecutionPolicy Bypass -File scripts\build.ps1
param(
    [string]$GuardDir = (Split-Path -Parent $PSScriptRoot)
)
$ErrorActionPreference = "Stop"
$py = (Get-Command python.exe -ErrorAction SilentlyContinue)
if (-not $py) { throw "未找到 python.exe" }
$src = Join-Path $GuardDir "src\vault_copy_guard.py"
$build = Join-Path $GuardDir "build"
New-Item -ItemType Directory -Force -Path $build | Out-Null
& $py.Source -m PyInstaller --onefile --noconsole --clean --name vault_copy_guard --distpath $GuardDir --workpath $build --specpath $build $src
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 构建失败" }
Write-Host "构建完成：$GuardDir\vault_copy_guard.exe"