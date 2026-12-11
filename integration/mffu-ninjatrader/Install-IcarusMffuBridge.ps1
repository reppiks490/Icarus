[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$ServerUrl,
    [Parameter(Mandatory = $true)][string]$PairingCode,
    [Parameter(Mandatory = $true)][string]$AccountName,
    [Parameter()][string]$DocumentsRoot = [Environment]::GetFolderPath([Environment+SpecialFolder]::MyDocuments)
)

$ErrorActionPreference = 'Stop'
$uri = [Uri]$ServerUrl
if ($uri.Scheme -ne 'http' -or $uri.Host -notin @('127.0.0.1', 'localhost') -or
    $uri.Port -lt 1 -or $uri.Port -gt 65535 -or $uri.AbsolutePath -ne '/' -or
    -not [string]::IsNullOrEmpty($uri.Query) -or -not [string]::IsNullOrEmpty($uri.Fragment) -or
    $ServerUrl -notmatch '^http://(127\.0\.0\.1|localhost):[0-9]{1,5}/?$') {
    throw 'ServerUrl must be an HTTP loopback URL with an explicit port, the default port is http://127.0.0.1:8791.'
}
if ($PairingCode.Length -lt 20 -or $PairingCode.Length -gt 100 -or $PairingCode -match '[\r\n=]') {
    throw 'PairingCode has an invalid format.'
}
if ([string]::IsNullOrWhiteSpace($AccountName) -or $AccountName.Length -gt 128 -or $AccountName -match '[\r\n=]') {
    throw 'AccountName must match the NinjaTrader account name and contain no line breaks.'
}

function Assert-NoReparsePointPath {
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
                # Permit only the Microsoft Cloud Files tag family used by OneDrive placeholders.
                $tag = [IcarusMffu.ReparseTag]::GetTagHex($current)
                if ($tag -notmatch '^9000[0-9A-F]01A$') {
                    throw "Refusing a redirected filesystem path: $Path"
                }
            }
        } elseif (@($lookupErrors | Where-Object { $_.CategoryInfo.Category -notin @('ObjectNotFound', 'PathNotFound') }).Count -gt 0) {
            throw "Unable to verify that filesystem path has no redirection: $Path"
        }
        $parent = [IO.Path]::GetDirectoryName($current)
        if ([string]::IsNullOrEmpty($parent) -or $parent -eq $current) { break }
        $current = $parent
    }
}

function New-StagePath {
    param([Parameter(Mandatory = $true)][string]$Destination)
    $directory = [IO.Path]::GetDirectoryName($Destination)
    $name = [IO.Path]::GetFileName($Destination)
    Join-Path $directory "$name.stage-$([Guid]::NewGuid().ToString('N')).tmp"
}

function Get-BackupPath {
    param([Parameter(Mandatory = $true)][string]$Path, [Parameter(Mandatory = $true)][string]$Suffix, [Parameter(Mandatory = $true)][string]$Hash)
    $stamp = [DateTime]::UtcNow.ToString("yyyyMMdd'T'HHmmssfff'Z'")
    "$Path.$Suffix-$stamp-$($Hash.Substring(0, 12))-$([Guid]::NewGuid().ToString('N').Substring(0, 8)).bak"
}

function Move-AddonSourceToBackup {
    param([Parameter(Mandatory = $true)][string]$Path, [Parameter(Mandatory = $true)][string]$Suffix)
    Assert-NoReparsePointPath -Path $Path
    $item = Get-Item -LiteralPath $Path -Force -ErrorAction Stop
    if ($item.PSIsContainer) { throw "Refusing to move a non-file AddOn source at $Path." }
    $hash = (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash
    $backup = Get-BackupPath -Path $Path -Suffix $Suffix -Hash $hash
    try {
        [IO.File]::Move($Path, $backup)
        $backupHash = (Get-FileHash -LiteralPath $backup -Algorithm SHA256).Hash
        if ($backupHash -ne $hash) { throw "The AddOn backup hash did not match the original source at $Path." }
        return $backup
    } catch {
        if ((Test-Path -LiteralPath $backup -PathType Leaf) -and -not (Test-Path -LiteralPath $Path)) {
            [IO.File]::Move($backup, $Path)
        }
        throw
    }
}

$customDirectory = Join-Path $DocumentsRoot 'NinjaTrader 8\bin\Custom'
$addonDirectory = Join-Path $customDirectory 'AddOns'
$installedSource = Join-Path $addonDirectory 'IcarusMffuBridge.cs'
$legacySource = Join-Path $customDirectory 'IcarusMffuBridge.cs'
$configPath = Join-Path $customDirectory 'IcarusMffuBridge.txt'
$source = Join-Path $PSScriptRoot 'IcarusMffuBridge.cs'

foreach ($path in @($source, $DocumentsRoot, $customDirectory, $addonDirectory, $installedSource, $legacySource, $configPath)) {
    Assert-NoReparsePointPath -Path $path
}
if (-not (Test-Path -LiteralPath $source -PathType Leaf)) { throw 'IcarusMffuBridge.cs was not found beside this installer.' }
$sourceHash = (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash
foreach ($path in @($installedSource, $legacySource, $configPath)) {
    if (Test-Path -LiteralPath $path -PathType Container) { throw "Expected a regular file path, found a directory at $path." }
}

New-Item -ItemType Directory -Path $customDirectory -Force | Out-Null
New-Item -ItemType Directory -Path $addonDirectory -Force | Out-Null
foreach ($path in @($DocumentsRoot, $customDirectory, $addonDirectory, $installedSource, $legacySource, $configPath)) {
    Assert-NoReparsePointPath -Path $path
}

$config = @(
    '# Local ICARUS bridge only; MFFU credentials belong in NinjaTrader.',
    "server_url=$($uri.AbsoluteUri.TrimEnd('/'))",
    "pairing_code=$PairingCode",
    "account_name=$AccountName"
) -join "`r`n"
$configContent = $config + "`r`n"
$addonStage = $null
$configStage = $null
$legacyBackup = $null
$installedBackup = $null
$installedNew = $false
try {
    $addonStage = New-StagePath -Destination $installedSource
    [IO.File]::Copy($source, $addonStage, $false)
    $stageHash = (Get-FileHash -LiteralPath $addonStage -Algorithm SHA256).Hash
    if ($stageHash -ne $sourceHash) { throw 'The staged AddOn source hash does not match the package source.' }

    $configStage = New-StagePath -Destination $configPath
    [IO.File]::WriteAllText($configStage, $configContent, [System.Text.UTF8Encoding]::new($false))
    if ([IO.File]::ReadAllText($configStage) -cne $configContent) { throw 'The staged pairing settings did not verify.' }

    Assert-NoReparsePointPath -Path $installedSource
    if (Test-Path -LiteralPath $installedSource -PathType Leaf) {
        $installedHash = (Get-FileHash -LiteralPath $installedSource -Algorithm SHA256).Hash
        if ($installedHash -eq $sourceHash) {
            Remove-Item -LiteralPath $addonStage -Force
            $addonStage = $null
        } else {
            $installedBackup = Get-BackupPath -Path $installedSource -Suffix 'previous' -Hash $installedHash
            [IO.File]::Replace($addonStage, $installedSource, $installedBackup)
            $addonStage = $null
            if ((Get-FileHash -LiteralPath $installedBackup -Algorithm SHA256).Hash -ne $installedHash) {
                throw 'The archived AddOn source hash did not match the previous installed source.'
            }
        }
    } else {
        [IO.File]::Move($addonStage, $installedSource)
        $addonStage = $null
        $installedNew = $true
    }
    if ((Get-FileHash -LiteralPath $installedSource -Algorithm SHA256).Hash -ne $sourceHash) {
        throw 'The installed AddOn source hash does not match the package source.'
    }

    Assert-NoReparsePointPath -Path $legacySource
    if (Test-Path -LiteralPath $legacySource -PathType Leaf) {
        $legacyBackup = Move-AddonSourceToBackup -Path $legacySource -Suffix 'legacy'
    }

    Assert-NoReparsePointPath -Path $configPath
    if (Test-Path -LiteralPath $configPath -PathType Leaf) {
        [IO.File]::Replace($configStage, $configPath, [System.Management.Automation.Language.NullString]::Value)
        $configStage = $null
    } else {
        [IO.File]::Move($configStage, $configPath)
        $configStage = $null
    }
} catch {
    $installError = $_.Exception.Message
    $rollbackErrors = @()
    try {
        if ($installedBackup -and (Test-Path -LiteralPath $installedBackup -PathType Leaf)) {
            if (Test-Path -LiteralPath $installedSource -PathType Leaf) {
                [IO.File]::Replace($installedBackup, $installedSource, [System.Management.Automation.Language.NullString]::Value)
            } else {
                [IO.File]::Move($installedBackup, $installedSource)
            }
        } elseif ($installedNew -and (Test-Path -LiteralPath $installedSource -PathType Leaf) -and
                  (Get-FileHash -LiteralPath $installedSource -Algorithm SHA256).Hash -eq $sourceHash) {
            Remove-Item -LiteralPath $installedSource -Force
        }
    } catch { $rollbackErrors += 'AddOn source rollback failed.' }
    try {
        if ($legacyBackup -and (Test-Path -LiteralPath $legacyBackup -PathType Leaf) -and
            -not (Test-Path -LiteralPath $legacySource)) {
            [IO.File]::Move($legacyBackup, $legacySource)
        }
    } catch { $rollbackErrors += 'Legacy source restoration failed.' }
    foreach ($stage in @($addonStage, $configStage)) {
        if ($stage -and (Test-Path -LiteralPath $stage -PathType Leaf)) {
            Remove-Item -LiteralPath $stage -Force -ErrorAction SilentlyContinue
        }
    }
    if ($rollbackErrors.Count -gt 0) { throw "$installError Rollback needs attention: $($rollbackErrors -join ' ')" }
    throw
}

Write-Output "Installed ICARUS MFFU Simulation-only AddOn source at $installedSource (SHA-256 $sourceHash) and local pairing settings at $customDirectory"
Write-Output 'Next: compile the AddOn in NinjaTrader Desktop. Order dispatch remains compile-time disabled and broker arming remains off.'
