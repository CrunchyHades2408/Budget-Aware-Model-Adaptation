# Opens the read-only dashboard of Version 1 in the browser. Local only; it starts no experiment and changes no file.
#   powershell -ExecutionPolicy Bypass -File scripts\start_dashboard.ps1 [-Results FOLDER]
param([string]$Results = '')
$Root = Split-Path $PSScriptRoot -Parent
if ($Results -eq '') {
    $found = @(Get-ChildItem -LiteralPath (Join-Path $Root 'results') -Directory -Filter 'v1_*' -ErrorAction SilentlyContinue | Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'aggregates\version1\current.json') } | Sort-Object LastWriteTime)
    if ($found.Count -eq 0) { Write-Host 'No results with tables were found under results\v1_*.'; exit 1 }
    $Results = $found[-1].FullName
}
$env:BAMA_RESULTS = $Results
Write-Host "Results: $Results"
Write-Host 'Close this window or press Ctrl+C to stop the dashboard.'
& (Join-Path $Root '.venv-dash\Scripts\python.exe') -m streamlit run (Join-Path $Root 'dashboard\app.py') --server.address 127.0.0.1 --server.headless false --browser.gatherUsageStats false
