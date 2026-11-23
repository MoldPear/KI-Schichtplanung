param([string]$Start = '2026-11-16')
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot
$env:PYTHONPATH = Join-Path $projectRoot 'src'
& (Join-Path $projectRoot '.venv/Scripts/python.exe') -m restaurant_planning.optimization.service --start $Start
if ($LASTEXITCODE -ne 0) { throw 'Planungslauf technisch fehlgeschlagen.' }
