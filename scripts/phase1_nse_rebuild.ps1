<#
Phase 1, after approvals A-24-A-27 (2026-12-19): re-run the NSE sample validation with tool 1.1.0 and rebuild the
research dataset with pipeline 1.1.0 from the EXISTING Yahoo download. Run from anywhere:
    powershell -ExecutionPolicy Bypass -File scripts\phase1_nse_rebuild.ps1
Nothing is downloaded, deleted or overwritten: the NSE report goes to a new folder
artifacts\nse_validation\reports\<UTC>\ and the build gets a new build ID. The script checks that the raw files,
the earlier NSE report and the earlier build are byte-identical before and after the run.
Options: -DownloadId <id> (default: the Phase 1 download)  -SkipTests
         -SkipValidate  (rebuild only; e.g. after the A-32 calendar change, which does not affect the NSE sample)
#>
param([string]$DownloadId = "yahoo-yfinance-20261219T050833Z", [switch]$SkipTests, [switch]$SkipValidate)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
if ($root -match "OneDrive") { throw "Repository is inside OneDrive ($root). A-03 requires it outside OneDrive." }
$stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
New-Item -ItemType Directory -Force -Path "data\logs" | Out-Null
Start-Transcript -Path "data\logs\phase1_nse_rebuild_$stamp.log" | Out-Null
function Run($exe, [string[]]$argv) {
    & $exe @argv
    if ($LASTEXITCODE -ne 0) { throw "command failed ($LASTEXITCODE): $exe $($argv -join ' ')" }
}
function Snapshot() {
    $paths = @("data\raw", "artifacts\nse_validation\reports", "data\processed") | Where-Object { Test-Path $_ }
    $h = @{}
    foreach ($p in $paths) {
        Get-ChildItem -Recurse -File $p | ForEach-Object { $h[$_.FullName] = (Get-FileHash -Algorithm SHA256 $_.FullName).Hash }
    }
    return $h
}
try {
    $branch = (& git rev-parse --abbrev-ref HEAD).Trim()
    $commit = (& git rev-parse --short HEAD).Trim()
    Write-Host "branch $branch at $commit"
    if (& git status --porcelain --untracked-files=no) { throw "tracked files are modified; commit or restore them first" }
    $py = Join-Path $root ".venv\Scripts\python.exe"
    if (-not (Test-Path $py)) { throw ".venv missing: run scripts\phase1_run.ps1 first" }
    Run $py @("-m", "pip", "install", "--no-deps", "-e", ".")          # same pinned dependencies (lock unchanged)
    if (-not $SkipTests) { Run $py @("-m", "pytest", "-q", "--junitxml", "data\logs\pytest_$stamp.xml") }
    $before = Snapshot
    Write-Host "snapshot: $($before.Count) existing files under data\raw, data\processed, artifacts\...\reports"
    Run $py @("-I", "tools\nse_validation\nse_validate.py", "selftest")
    if (-not $SkipValidate) { Run $py @("-I", "tools\nse_validation\nse_validate.py", "validate") }
    $out = & $py -m budget_adaptation.data.cli build --download-id $DownloadId
    if ($LASTEXITCODE -ne 0) { throw "build failed" }
    $out | ForEach-Object { Write-Host $_ }
    $bid = ($out | Select-String -Pattern '^build_id: (.+)$').Matches[0].Groups[1].Value
    Run $py @("-m", "budget_adaptation.data.cli", "diagnostics", "--build-id", $bid)
    Run $py @("-m", "budget_adaptation.data.cli", "show", "--build-id", $bid)
    $after = Snapshot
    $changed = @($before.Keys | Where-Object { -not $after.ContainsKey($_) -or $after[$_] -ne $before[$_] })
    if ($changed.Count -gt 0) { throw "PRESERVATION CHECK FAILED: $($changed.Count) earlier files changed or vanished: $($changed -join ', ')" }
    Write-Host "preservation check: all $($before.Count) earlier files unchanged" -ForegroundColor Green
    Write-Host ""
    if ($SkipValidate) { Write-Host "DONE. New build: data\processed\$bid (NSE validation not re-run)" -ForegroundColor Green }
    else { Write-Host "DONE. New NSE report: newest folder in artifacts\nse_validation\reports\ ; new build: data\processed\$bid" -ForegroundColor Green }
    Write-Host "Transcript: data\logs\phase1_nse_rebuild_$stamp.log"
}
finally {
    Stop-Transcript | Out-Null
}
