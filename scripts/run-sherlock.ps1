[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Source,

    [Parameter(Mandatory = $true)]
    [string]$ProcessName,

    [switch]$EvidenceBundle,

    [ValidateSet('strict', 'secrets')]
    [string]$BundleRedaction = 'strict',

    [ValidateSet('high-level', 'detailed')]
    [string]$ReportLevel = 'detailed'
)

$ErrorActionPreference = 'Stop'
$repositoryRoot = Split-Path -Parent $PSScriptRoot
$sharedWorkspace = Split-Path -Parent $repositoryRoot
$version = (Get-Content -LiteralPath (Join-Path $repositoryRoot 'VERSION') -Raw).Trim()
$date = Get-Date -Format 'yyyyMMdd'
$safeName = $ProcessName -replace '[^A-Za-z0-9._-]+', '_'
$modeSuffix = if ($ReportLevel -eq 'high-level') { 'High_Level' } else { 'Detailed' }
$outputFolder = Join-Path $sharedWorkspace "${safeName}_Documentation"
$outputFile = Join-Path $outputFolder "${safeName}_AA360_Documentation_${date}_v${version}_${modeSuffix}.docx"

New-Item -ItemType Directory -Path $outputFolder -Force | Out-Null
$arguments = @('-m', 'sherlock_aa360', $Source, '--output', $outputFile, '--report-level', $ReportLevel)
if ($EvidenceBundle) {
    $bundleFile = Join-Path $outputFolder "${safeName}_Evidence_${date}_v${version}_${modeSuffix}.json"
    $arguments += @('--evidence-bundle', $bundleFile, '--bundle-redaction', $BundleRedaction)
}
python @arguments
if ($LASTEXITCODE -ne 0) {
    throw "Sherlock generation failed with exit code $LASTEXITCODE"
}

Write-Output $outputFile
