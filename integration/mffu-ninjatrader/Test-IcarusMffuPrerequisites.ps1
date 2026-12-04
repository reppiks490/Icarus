# Read-only preflight. Does not install, compile, pair or start NinjaTrader.
[CmdletBinding()]
param([string]$InstallRoot = (Join-Path $env:ProgramFiles 'NinjaTrader 8'),
      [string]$DocumentsRoot = [Environment]::GetFolderPath('MyDocuments'))
$ErrorActionPreference = 'Stop'
$bin = Join-Path $InstallRoot 'bin'
$custom = Join-Path $DocumentsRoot 'NinjaTrader 8\bin\Custom'
$required = @('NinjaTrader.Core.dll','NinjaTrader.Gui.dll')
$assemblies = @($required | ForEach-Object {
    $p = Join-Path $bin $_
    [ordered]@{name=$_;present=(Test-Path -LiteralPath $p -PathType Leaf)}
})
$ready = @($assemblies | Where-Object { -not $_.present }).Count -eq 0
$source = Join-Path $custom 'AddOns\IcarusMffuBridge.cs'
[ordered]@{
    schema='icarus.mffu-prerequisite-observation/1'
    windows=($env:OS -eq 'Windows_NT')
    ninja_assemblies=$assemblies
    custom_directory_present=(Test-Path -LiteralPath $custom -PathType Container)
    addon_source_present=(Test-Path -LiteralPath $source -PathType Leaf)
    candidate_sdk_files_present=$ready
    actual_sdk_compile_verified=$false
    account_owner_simulation_verified=$false
    execution_authorized=$false
    next_step='Use the genuine NinjaTrader NinjaScript Editor on the account owner device. A file-presence check is not a successful compilation.'
} | ConvertTo-Json -Depth 5
if (-not $ready) { exit 2 }
