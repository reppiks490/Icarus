# Read-only preflight. Does not install, compile, pair or start NinjaTrader.
[CmdletBinding()]
param([string]$InstallRoot = (Join-Path $env:ProgramFiles 'NinjaTrader 8'),
      [string]$DocumentsRoot = [Environment]::GetFolderPath('MyDocuments'),
      [ValidatePattern('^[0-9a-fA-F]{64}$')][string]$ExpectedSourceSha256,
      [ValidatePattern('^[0-9a-fA-F]{64}$')][string]$ExpectedSpoolSha256)
$ErrorActionPreference = 'Stop'
$bin = Join-Path $InstallRoot 'bin'
$custom = Join-Path $DocumentsRoot 'NinjaTrader 8\bin\Custom'
$addonDirectory = Join-Path $custom 'AddOns'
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

function Test-PathContainsReparsePoint {
    param([Parameter(Mandatory = $true)][string]$Path)
    if ($null -eq ('IcarusMffu.ReparseTag' -as [type])) {
        Add-Type -TypeDefinition @'
using System;
using System.ComponentModel;
using System.Runtime.InteropServices;
namespace IcarusMffu {
    public static class ReparseTag {
        [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
        private struct WIN32_FIND_DATA {
            public uint FileAttributes;
            public uint CreationTimeLow, CreationTimeHigh;
            public uint LastAccessTimeLow, LastAccessTimeHigh;
            public uint LastWriteTimeLow, LastWriteTimeHigh;
            public uint FileSizeHigh, FileSizeLow;
            public uint ReparseTag, Reserved;
            [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 260)] public string FileName;
            [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 14)] public string AlternateFileName;
        }
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true, EntryPoint = "FindFirstFileW")]
        private static extern IntPtr FindFirstFile(string path, out WIN32_FIND_DATA data);
        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool FindClose(IntPtr handle);
        public static string GetTagHex(string path) {
            WIN32_FIND_DATA data;
            IntPtr handle = FindFirstFile(path, out data);
            if (handle == new IntPtr(-1)) throw new Win32Exception(Marshal.GetLastWin32Error());
            try { return data.ReparseTag.ToString("X8"); }
            finally { FindClose(handle); }
        }
    }
}
'@ -ErrorAction Stop | Out-Null
    }
    $current = [IO.Path]::GetFullPath($Path)
    while ($current) {
        $lookupErrors = @()
        $item = Get-Item -LiteralPath $current -Force -ErrorAction SilentlyContinue -ErrorVariable lookupErrors
        if ($null -ne $item) {
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
                try {
                    # Permit only the Microsoft Cloud Files tag family used by OneDrive placeholders.
                    $tag = [IcarusMffu.ReparseTag]::GetTagHex($current)
                    if ($tag -notmatch '^9000[0-9A-F]01A$') { return $true }
                } catch { return $true }
            }
        } elseif (@($lookupErrors | Where-Object { $_.CategoryInfo.Category -notin @('ObjectNotFound', 'PathNotFound') }).Count -gt 0) {
            return $true
        }
        $parent = [IO.Path]::GetDirectoryName($current)
        if ([string]::IsNullOrEmpty($parent) -or $parent -eq $current) { break }
        $current = $parent
    }
    return $false
}

function Get-InstalledSourceObservation {
    param([string]$Name, [string]$ExpectedHash)
    $path = Join-Path $addonDirectory $Name
    $redirected = Test-PathContainsReparsePoint -Path $path
    $exists = Test-Path -LiteralPath $path -PathType Leaf
    $hash = $null
    if ($exists -and -not $redirected) {
        try { $hash = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash }
        catch { $hash = $null }
    }
    $exact = $null
    if ($ExpectedHash) { $exact = $null -ne $hash -and $hash -eq $ExpectedHash }
    [pscustomobject]@{
        Present = $exists
        Redirected = $redirected
        Hash = $hash
        Exact = $exact
        Legacy = Test-Path -LiteralPath (Join-Path $custom $Name) -PathType Leaf
    }
}
$bridge = Get-InstalledSourceObservation 'IcarusMffuBridge.cs' $ExpectedSourceSha256
$spool = Get-InstalledSourceObservation 'MffuLifecycleSpool.cs' $ExpectedSpoolSha256
$conflict = $bridge.Legacy -or $spool.Legacy
$pinned = $PSBoundParameters.ContainsKey('ExpectedSourceSha256') -or $PSBoundParameters.ContainsKey('ExpectedSpoolSha256')
$setMatches = $null
if ($pinned) { $setMatches = $bridge.Exact -and $spool.Exact -and -not $conflict }
[ordered]@{
    schema='icarus.mffu-prerequisite-observation/5'
    windows=([Environment]::OSVersion.Platform -eq [PlatformID]::Win32NT)
    observed_at_utc=[DateTime]::UtcNow.ToString('o')
    ninja_assemblies=$assemblies
    custom_directory_present=(Test-Path -LiteralPath $custom -PathType Container)
    addon_source_present=$bridge.Present
    addon_source_sha256=$bridge.Hash
    addon_source_matches_expected=$bridge.Exact
    addon_source_path_redirected=$bridge.Redirected
    legacy_addon_source_present=$bridge.Legacy
    spool_source_present=$spool.Present
    spool_source_sha256=$spool.Hash
    spool_source_matches_expected=$spool.Exact
    spool_source_path_redirected=$spool.Redirected
    legacy_spool_source_present=$spool.Legacy
    addon_source_layout_conflict=$conflict
    source_set_matches_expected=$setMatches
    candidate_sdk_files_present=$present
    managed_assembly_metadata_present=$metadata
    actual_sdk_compile_verified=$false
    account_owner_simulation_verified=$false
    execution_authorized=$false
    next_step='Use the genuine NinjaTrader NinjaScript Editor on the account owner device. Assembly metadata and hashes are observations, not provenance, compilation or account qualification.'
} | ConvertTo-Json -Depth 5
if (-not $present -or -not $metadata -or $conflict -or $bridge.Redirected -or $spool.Redirected -or
    ($pinned -and -not $setMatches)) { exit 2 }
