<#
.SYNOPSIS
    Image search via Bing Images + Edge.
.DESCRIPTION
    Forwards to bing-image-search.js which uses Playwright for browser automation.
    Playwright must be installed: npm install -g playwright
    Uses Microsoft Edge by default on Windows (no browser download needed).
.EXAMPLE
    pwsh search.ps1 "AI artwork"
    pwsh search.ps1 "nature wallpaper" --results 20 --headless
#>
param(
    [Parameter(ValueFromRemainingArguments=$true)]
    [string[]]$SearchArgs
)

$ErrorActionPreference = "Stop"

$scriptDir = $PSScriptRoot
$jsScript = Join-Path $scriptDir "bing-image-search.js"

# Find node - prefer managed install, fall back to system
$managedNode = Join-Path $env:USERPROFILE ".openclaw-node\node.exe"
if (Test-Path $managedNode) {
    $nodeExe = $managedNode
} else {
    $nodeExe = (Get-Command node -ErrorAction SilentlyContinue).Source
    if (-not $nodeExe) {
        Write-Error "node not found. Please install Node.js."
        exit 1
    }
}

# Set NODE_PATH so globally installed playwright is found
$npmRoot = & $nodeExe -e "console.log(require('child_process').execSync('npm root -g').toString().trim())" 2>$null
if ($npmRoot) {
    $env:NODE_PATH = $npmRoot
}

& $nodeExe $jsScript @SearchArgs
