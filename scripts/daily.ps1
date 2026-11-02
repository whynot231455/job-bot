# Daily run: fetch jobs, score new ones, tailor resumes for strong matches.
# Schedule with Task Scheduler (action: powershell.exe -File <this file>).
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
& .\.venv\Scripts\jobbot.exe fetch
& .\.venv\Scripts\jobbot.exe rank --limit 40 --tailor
