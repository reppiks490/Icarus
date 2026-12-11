# Open the ICARUS order ticket from this checkout.
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
try {
    & python -m icarus_engine.nt_sim101_ticket
    if ($LASTEXITCODE -ne 0) { throw "Practice ticket exited with code $LASTEXITCODE." }
} finally {
    Pop-Location
}
