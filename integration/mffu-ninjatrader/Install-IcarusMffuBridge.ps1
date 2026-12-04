[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$ServerUrl,
    [Parameter(Mandatory = $true)][string]$PairingCode,
    [Parameter(Mandatory = $true)][string]$AccountName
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
$documents = [Environment]::GetFolderPath([Environment+SpecialFolder]::MyDocuments)
$customDirectory = Join-Path $documents 'NinjaTrader 8\bin\Custom'
$source = Join-Path $PSScriptRoot 'IcarusMffuBridge.cs'
if (-not (Test-Path -LiteralPath $source -PathType Leaf)) { throw 'IcarusMffuBridge.cs was not found beside this installer.' }
New-Item -ItemType Directory -Path $customDirectory -Force | Out-Null
Copy-Item -LiteralPath $source -Destination (Join-Path $customDirectory 'IcarusMffuBridge.cs') -Force
$configPath = Join-Path $customDirectory 'IcarusMffuBridge.txt'
$config = @(
    '# Local ICARUS bridge only; MFFU credentials belong in NinjaTrader.',
    "server_url=$($uri.AbsoluteUri.TrimEnd('/'))",
    "pairing_code=$PairingCode",
    "account_name=$AccountName"
) -join "`r`n"
[System.IO.File]::WriteAllText($configPath, $config + "`r`n", [System.Text.UTF8Encoding]::new($false))
Write-Output "Installed ICARUS MFFU Simulation-only AddOn source and local pairing settings at $customDirectory"
Write-Output 'Next: compile the AddOn in NinjaTrader Desktop. Order dispatch remains compile-time disabled and broker arming remains off.'
