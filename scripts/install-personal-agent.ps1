[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$repositoryRoot = Split-Path -Parent $PSScriptRoot
$promptFolder = Join-Path $env:APPDATA 'Code\User\prompts'
$skillFolder = Join-Path $HOME '.copilot\skills\aa360-bot-documentation'

New-Item -ItemType Directory -Path $promptFolder -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $skillFolder 'references') -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $skillFolder 'scripts') -Force | Out-Null

$repositoryAgent = Get-Content -LiteralPath (Join-Path $repositoryRoot '.github\agents\sherlock.agent.md') -Raw
$personalAgent = $repositoryAgent.Replace(
    '1. Load the repository skill at [AA360 bot documentation](../skills/aa360-bot-documentation/SKILL.md).',
    '1. Load and follow the personal `aa360-bot-documentation` skill.'
)
Set-Content -LiteralPath (Join-Path $promptFolder 'sherlock.agent.md') -Value $personalAgent -Encoding utf8

Copy-Item -LiteralPath (Join-Path $repositoryRoot '.github\skills\aa360-bot-documentation\SKILL.md') -Destination (Join-Path $skillFolder 'SKILL.md') -Force
$referenceDir = Join-Path $repositoryRoot '.github\skills\aa360-bot-documentation\references'
Get-ChildItem -LiteralPath $referenceDir -File | Copy-Item -Destination (Join-Path $skillFolder 'references') -Force
Copy-Item -LiteralPath (Join-Path $repositoryRoot 'src\sherlock_aa360\generator.py') -Destination (Join-Path $skillFolder 'scripts\generate_aa360_documentation.py') -Force

Write-Output "Installed Sherlock agent: $(Join-Path $promptFolder 'sherlock.agent.md')"
Write-Output "Installed AA360 skill: $skillFolder"
