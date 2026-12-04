# Read-only preflight. Does not install, compile, pair or start NinjaTrader.
[CmdletBinding()]
param([string]$InstallRoot = (Join-Path $env:ProgramFiles 'NinjaTrader 8'),
      [string]$DocumentsRoot = [Environment]::GetFolderPath('MyDocuments'),
      [ValidatePattern('^[0-9a-fA-F]{64}$')][string]$ExpectedSourceSha256)
$ErrorActionPreference = 'Stop'
$bin = Join-Path $InstallRoot 'bin'
$custom = Join-Path $DocumentsRoot 'NinjaTrader 8\bin\Custom'
$required = @('NinjaTrader.Core.dll','NinjaTrader.Gui.dll')
$assemblies = @($required | ForEach-Object {
    $name = $_
    $p = Join-Path $bin $name
    $row = [ordered]@{name=$name;present=(Test-Path -LiteralPath $p -PathType Leaf);
        sha256=$null;file_version=$null;managed_name=$null;managed_version=$null;metadata_readable=$false}
    if ($row.present) {
        try {
            $row.sha256=(Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash
            $row.file_version=[System.Diagnostics.FileVersionInfo]::GetVersionInfo($p).FileVersion
            # Read assembly metadata without loading/executing the assembly.
            $assembly=[System.Reflection.AssemblyName]::GetAssemblyName($p)
            $row.managed_name=$assembly.Name
            $row.managed_version=$assembly.Version.ToString()
            $row.metadata_readable=($assembly.Name -eq [IO.Path]::GetFileNameWithoutExtension($name))
        } catch {
            $row.metadata_readable=$false
        }
    }
    $row
})
$present = @($assemblies | Where-Object { -not $_.present }).Count -eq 0
$metadata = @($assemblies | Where-Object { -not $_.metadata_readable }).Count -eq 0
$source = Join-Path $custom 'AddOns\IcarusMffuBridge.cs'
$sourcePresent=Test-Path -LiteralPath $source -PathType Leaf
$sourceHash=$null
if ($sourcePresent) {
    try { $sourceHash=(Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash }
    catch { $sourceHash=$null }
}
$matches=$null
if ($ExpectedSourceSha256) {
    $matches=($null -ne $sourceHash -and $sourceHash -eq $ExpectedSourceSha256)
}
[ordered]@{
    schema='icarus.mffu-prerequisite-observation/2'
    windows=($env:OS -eq 'Windows_NT')
    observed_at_utc=[DateTime]::UtcNow.ToString('o')
    ninja_assemblies=$assemblies
    custom_directory_present=(Test-Path -LiteralPath $custom -PathType Container)
    addon_source_present=$sourcePresent
    addon_source_sha256=$sourceHash
    addon_source_matches_expected=$matches
    candidate_sdk_files_present=$present
    managed_assembly_metadata_present=$metadata
    actual_sdk_compile_verified=$false
    account_owner_simulation_verified=$false
    execution_authorized=$false
    next_step='Use the genuine NinjaTrader NinjaScript Editor on the account owner device. Assembly metadata and hashes are observations, not provenance, compilation or account qualification.'
} | ConvertTo-Json -Depth 5
if (-not $present -or -not $metadata -or ($ExpectedSourceSha256 -and -not $matches)) { exit 2 }
