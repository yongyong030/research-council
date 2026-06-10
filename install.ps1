<#
install.ps1 — assemble the research council into a target project's .claude/ directory.

The repo keeps the engine and domain packs SEPARATE (core/ + domains/<name>/).
Claude Code only discovers a flat .claude/agents|commands/, so install MERGES
core + the domain packs you choose into <target>/.claude/.

Usage:
    # core only (domain-neutral council)
    ./install.ps1 -Target "C:\path\to\my-research-project"

    # core + physics reference pack
    ./install.ps1 -Target "C:\path\to\my-research-project" -Domains physics

    # core + several packs
    ./install.ps1 -Target "..." -Domains physics,chemistry

Re-run to add/update packs. Agents are prefixed `council-`; scripts land in <target>/scripts/.
#>
param(
    [Parameter(Mandatory = $true)][string]$Target,
    [string[]]$Domains = @()
)

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot

$agentsDst   = Join-Path $Target ".claude\agents"
$commandsDst = Join-Path $Target ".claude\commands"
$scriptsDst  = Join-Path $Target "scripts"
foreach ($d in @($agentsDst, $commandsDst, $scriptsDst)) {
    New-Item -ItemType Directory -Force -Path $d | Out-Null
}

function Copy-Tree($srcDir, $dstDir) {
    if (Test-Path $srcDir) {
        Copy-Item -Path (Join-Path $srcDir '*') -Destination $dstDir -Recurse -Force
    }
}

# 1) core
Write-Host "[install] core ->" $Target
Copy-Tree (Join-Path $root "core\agents")   $agentsDst
Copy-Tree (Join-Path $root "core\commands") $commandsDst
Copy-Tree (Join-Path $root "core\scripts")  $scriptsDst

# 2) domain packs
foreach ($dom in $Domains) {
    $packDir = Join-Path $root "domains\$dom"
    if (-not (Test-Path $packDir)) {
        Write-Warning "domain pack not found: $dom (skipped)"
        continue
    }
    Write-Host "[install] domain '$dom' ->" $Target
    Copy-Tree (Join-Path $packDir "agents")   $agentsDst
    Copy-Tree (Join-Path $packDir "commands") $commandsDst
    Copy-Tree (Join-Path $packDir "scripts")  $scriptsDst
}

$agentCount = (Get-ChildItem $agentsDst -Filter *.md -ErrorAction SilentlyContinue).Count
Write-Host ""
Write-Host "[install] done. $agentCount agents in $agentsDst"
Write-Host "  Domains installed: $(if ($Domains) { $Domains -join ', ' } else { '(core only)' })"
Write-Host "  Next: set up the vector DB (see README -> RAG setup), then run /council in $Target"
