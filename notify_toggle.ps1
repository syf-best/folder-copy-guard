# 触发提醒总开关：翻转同目录 notify.json 的 enabled（无 BOM UTF-8，兼容 python json）
$base = Split-Path -Parent $MyInvocation.MyCommand.Path
$p = Join-Path $base "notify.json"
if (-not (Test-Path $p)) {
    Copy-Item (Join-Path $base "notify.example.json") $p
}
$c = Get-Content $p -Raw -Encoding UTF8 | ConvertFrom-Json
$c.enabled = -not [bool]$c.enabled
$json = $c | ConvertTo-Json -Depth 8
[IO.File]::WriteAllText($p, $json, (New-Object System.Text.UTF8Encoding($false)))
if ($c.enabled) { Write-Host "Trigger notify: ON" } else { Write-Host "Trigger notify: OFF" }
Start-Sleep -Seconds 2