# run_pipeline.ps1 — Full pipeline runner for Windows (PowerShell).
# Runs the four required steps in order and stops on the first failure.
#
# Usage (from the repository root):
#   .\run_pipeline.ps1
#
# Equivalent to the Makefile sequence:
#   make ai && make scores && make pipeline && make predictions-check

$ErrorActionPreference = "Stop"
Set-Location "$PSScriptRoot\backend"

Write-Host ""
Write-Host "=== Step 1/4: AI anomaly detection, forecasting, and CSV export ===" -ForegroundColor Cyan
python -m pipeline.ai_run_all
if ($LASTEXITCODE -ne 0) { Write-Error "ai_run_all failed (exit $LASTEXITCODE). Aborting."; exit 1 }

Write-Host ""
Write-Host "=== Step 2/4: Export AI test-day scores ===" -ForegroundColor Cyan
python -m pipeline.export_scores
if ($LASTEXITCODE -ne 0) { Write-Error "export_scores failed (exit $LASTEXITCODE). Aborting."; exit 1 }

Write-Host ""
Write-Host "=== Step 3/4: Rebuild database and run engine ===" -ForegroundColor Cyan
python -m pipeline.run_all
if ($LASTEXITCODE -ne 0) { Write-Error "run_all failed (exit $LASTEXITCODE). Aborting."; exit 1 }

Write-Host ""
Write-Host "=== Step 4/4: Validate predictions output ===" -ForegroundColor Cyan
python -m pipeline.predictions --check
if ($LASTEXITCODE -ne 0) { Write-Error "predictions --check failed (exit $LASTEXITCODE). Aborting."; exit 1 }

Write-Host ""
Write-Host "Pipeline completed successfully." -ForegroundColor Green
