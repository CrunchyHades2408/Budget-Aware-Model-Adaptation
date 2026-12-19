<#
Phase 1 end-to-end run on Windows (Python 3.12). Run from anywhere:
    powershell -ExecutionPolicy Bypass -File scripts\phase1_run.ps1
Steps: create/refresh .venv from the pinned lock file -> run the test suite -> download the 10 stocks + NIFTY 50
from Yahoo -> build the dataset (all stages + reports) -> diagnostics. Nothing is deleted or overwritten: every
download and build gets a new ID. A transcript is written to data\logs\phase1_run_<UTC>.log.
Options: -SkipInstall  -SkipTests  -SkipDownload  -DownloadId <id>  (re-build from an earlier download)
#>
param([switch]$SkipInstall, [switch]$SkipTests, [switch]$SkipDownload, [string]$DownloadId = "")
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
if ($root -match "OneDrive") { throw "Repository is inside OneDrive ($root). A-03 requires it outside OneDrive." }
$stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
New-Item -ItemType Directory -Force -Path "data\logs" | Out-Null
Start-Transcript -Path "data\logs\phase1_run_$stamp.log" | Out-Null
function Run($exe, [string[]]$argv) {
    & $exe @argv
    if ($LASTEXITCODE -ne 0) { throw "command failed ($LASTEXITCODE): $exe $($argv -join ' ')" }
}
try {
    $py = Join-Path $root ".venv\Scripts\python.exe"
    if (-not $SkipInstall) {
        if (-not (Test-Path $py)) { Run "py" @("-3.12", "-m", "venv", ".venv") }
        Run $py @("-m", "pip", "install", "--require-hashes", "-r", "requirements\lock-py312-win_amd64.txt")
        Run $py @("-m", "pip", "install", "--no-deps", "-e", ".")
        & $py -m pip freeze | Out-File -Encoding utf8 "data\logs\pip_freeze_$stamp.txt"
    }
    Run $py @("-m", "budget_adaptation.data.cli", "doctor")
    if (-not $SkipTests) {
        Run $py @("-m", "pytest", "-q", "--junitxml", "data\logs\pytest_$stamp.xml")
    }
    if (-not $SkipDownload -and -not $DownloadId) {
        Run $py @("-m", "budget_adaptation.data.cli", "download")
    }
    $buildArgs = @("-m", "budget_adaptation.data.cli", "build")
    if ($DownloadId) { $buildArgs += @("--download-id", $DownloadId) }
    $out = & $py @buildArgs
    if ($LASTEXITCODE -ne 0) { throw "build failed" }
    $out | ForEach-Object { Write-Host $_ }
    $bid = ($out | Select-String -Pattern '^build_id: (.+)$').Matches[0].Groups[1].Value
    Run $py @("-m", "budget_adaptation.data.cli", "diagnostics", "--build-id", $bid)
    Run $py @("-m", "budget_adaptation.data.cli", "show", "--build-id", $bid)
    Write-Host ""
    Write-Host "DONE. Build: data\processed\$bid  (reports\ and diagnostics\ inside)." -ForegroundColor Green
    Write-Host "Transcript: data\logs\phase1_run_$stamp.log"
}
finally {
    Stop-Transcript | Out-Null
}
