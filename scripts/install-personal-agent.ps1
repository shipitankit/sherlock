[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$repositoryRoot = Split-Path -Parent $PSScriptRoot
$sharedWorkspace = Split-Path -Parent $repositoryRoot
$promptFolder = Join-Path $env:APPDATA 'Code\User\prompts'
$skillFolder = Join-Path $HOME '.copilot\skills\aa360-bot-documentation'

function Resolve-SharedWorkspace([string]$Text, [string]$Name) {
    $placeholder = '--output-dir "<shared workspace>"'
    if (-not $Text.Contains($placeholder)) {
        throw "$Name does not contain the Sherlock command placeholder $placeholder."
    }
    return $Text.Replace($placeholder, "--output-dir `"$sharedWorkspace`"")
}

New-Item -ItemType Directory -Path $promptFolder -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $skillFolder 'references') -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $skillFolder 'scripts') -Force | Out-Null

$repositoryAgent = Get-Content -LiteralPath (Join-Path $repositoryRoot '.github\agents\sherlock.agent.md') -Raw -Encoding UTF8
$personalAgent = $repositoryAgent.Replace(
    '1. Load the repository skill at [AA360 bot documentation](../skills/aa360-bot-documentation/SKILL.md).',
    '1. Load and follow the personal `aa360-bot-documentation` skill.'
)
$personalAgent = Resolve-SharedWorkspace $personalAgent 'sherlock.agent.md'
Set-Content -LiteralPath (Join-Path $promptFolder 'sherlock.agent.md') -Value $personalAgent -Encoding utf8

$repositorySkill = Get-Content -LiteralPath (Join-Path $repositoryRoot '.github\skills\aa360-bot-documentation\SKILL.md') -Raw -Encoding UTF8
$personalSkill = Resolve-SharedWorkspace $repositorySkill 'SKILL.md'
# Skill frontmatter must start at the first byte, so write UTF-8 without a BOM.
[System.IO.File]::WriteAllText((Join-Path $skillFolder 'SKILL.md'), $personalSkill, (New-Object System.Text.UTF8Encoding($false)))
$referenceDir = Join-Path $repositoryRoot '.github\skills\aa360-bot-documentation\references'
Get-ChildItem -LiteralPath $referenceDir -File | Copy-Item -Destination (Join-Path $skillFolder 'references') -Force
Copy-Item -LiteralPath (Join-Path $repositoryRoot 'src\sherlock_aa360\generator.py') -Destination (Join-Path $skillFolder 'scripts\generate_aa360_documentation.py') -Force

Write-Output "Installed Sherlock agent: $(Join-Path $promptFolder 'sherlock.agent.md')"
Write-Output "Installed AA360 skill: $skillFolder"
Write-Output "Reports are written under: $sharedWorkspace"
