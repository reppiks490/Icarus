param([string]$BridgeResponseDirectory)

$ErrorActionPreference = 'Stop'
$testProjectDirectory = Split-Path -Parent $MyInvocation.MyCommand.Path
$testsDirectory = Split-Path -Parent $testProjectDirectory
$integrationDirectory = Split-Path -Parent $testsDirectory
$installerPath = Join-Path $integrationDirectory 'Install-IcarusMffuBridge.ps1'
$spoolSource = Join-Path $integrationDirectory 'MffuLifecycleSpool.cs'
$testsSource = Join-Path $testProjectDirectory 'MffuLifecycleSpoolTests.cs'
foreach ($path in @($installerPath, $MyInvocation.MyCommand.Path)) {
    $tokens = $null
    $parseErrors = $null
    [System.Management.Automation.Language.Parser]::ParseFile($path, [ref]$tokens, [ref]$parseErrors) | Out-Null
    if ($parseErrors.Count -gt 0) { throw "PowerShell parse failure in $($path): $($parseErrors[0].Message)" }
}
if (-not (Test-Path -LiteralPath $spoolSource -PathType Leaf)) { throw 'MffuLifecycleSpool.cs is missing.' }
if (-not (Test-Path -LiteralPath $testsSource -PathType Leaf)) { throw 'MffuLifecycleSpoolTests.cs is missing.' }
Add-Type -Path @($spoolSource, $testsSource)
[NinjaTrader.NinjaScript.AddOns.Tests.MffuLifecycleSpoolTests]::RunAll()
if ($BridgeResponseDirectory) {
    [NinjaTrader.NinjaScript.AddOns.Tests.MffuLifecycleSpoolTests]::RunBridgeResponses($BridgeResponseDirectory)
}
