# Image Search Skill - Setup Script
# Run this ONCE to install Node.js Playwright for the image-search skill

Write-Host "Setting up image-search skill for Edge + Bing Images..." -ForegroundColor Cyan
Write-Host ""

# Find node — prefer managed install
$managedNode = Join-Path $env:USERPROFILE ".openclaw-node\node.exe"
if (Test-Path $managedNode) {
    $nodeExe = $managedNode
    Write-Host "Node found: $managedNode" -ForegroundColor Green
} else {
    $nodeExe = (Get-Command node -ErrorAction SilentlyContinue).Source
    if ($nodeExe) {
        Write-Host "Node found: $nodeExe" -ForegroundColor Green
    } else {
        Write-Host "Node.js not found!" -ForegroundColor Red
        Write-Host "  Run the MicroClaw installer to set up Node automatically." -ForegroundColor Yellow
        exit 1
    }
}

$nodeVersion = & $nodeExe --version 2>&1
Write-Host "  Version: $nodeVersion" -ForegroundColor Gray
Write-Host ""

# Check if Playwright is already installed globally
Write-Host "Checking Playwright..." -ForegroundColor Yellow
$npmRoot = & $nodeExe -e "console.log(require('child_process').execSync('npm root -g').toString().trim())" 2>$null
if ($npmRoot) {
    $env:NODE_PATH = $npmRoot
}

$check = & $nodeExe -e "try { require('playwright'); console.log('ok'); } catch { console.log('missing'); }" 2>$null

if ($check -eq "ok") {
    Write-Host "Playwright already installed" -ForegroundColor Green
} else {
    Write-Host "Installing Playwright globally..." -ForegroundColor Yellow
    npm.cmd install -g playwright
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Failed to install Playwright" -ForegroundColor Red
        exit 1
    }
    Write-Host "Playwright installed" -ForegroundColor Green
}

Write-Host ""
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "Setup Complete!" -ForegroundColor Green
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "You can now search images:" -ForegroundColor White
Write-Host '  pwsh search.ps1 "your query"' -ForegroundColor Gray
Write-Host ""
Write-Host "Options:" -ForegroundColor White
Write-Host "  --results N      Number of results (1-50)" -ForegroundColor Gray
Write-Host "  --screenshot     Capture screenshot" -ForegroundColor Gray
Write-Host "  --output file    Save to JSON file" -ForegroundColor Gray
Write-Host "  --headless       Run without visible window" -ForegroundColor Gray
Write-Host "  --size small|medium|large|wallpaper" -ForegroundColor Gray
Write-Host "  --color color|bwn|red|blue|etc." -ForegroundColor Gray
Write-Host "  --type photo|clipart|line|gif" -ForegroundColor Gray
Write-Host ""
