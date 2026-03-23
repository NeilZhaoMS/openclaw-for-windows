# Web Search Skill - Setup Script
# Run this ONCE to install Python dependencies for the web-search skill

Write-Host "🦞 Setting up web-search skill for Edge + Bing..." -ForegroundColor Cyan
Write-Host ""

# Check if Python is installed
Write-Host "Checking Python installation..." -ForegroundColor Yellow
try {
    $pythonVersion = python --version 2>&1
    Write-Host "✓ Python found: $pythonVersion" -ForegroundColor Green
} catch {
    Write-Host "✗ Python not found!" -ForegroundColor Red
    Write-Host ""
    Write-Host "Please install Python from:" -ForegroundColor Yellow
    Write-Host "  - Microsoft Store: Search for 'Python 3.12'" -ForegroundColor White
    Write-Host "  - Or download from: https://www.python.org/downloads/" -ForegroundColor White
    Write-Host ""
    Write-Host "After installing Python, run this script again." -ForegroundColor Cyan
    exit 1
}

Write-Host ""
Write-Host "Installing Playwright..." -ForegroundColor Yellow
try {
    pip install playwright
    Write-Host "✓ Playwright installed" -ForegroundColor Green
} catch {
    Write-Host "✗ Failed to install Playwright" -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "Installing browser drivers (this may take a few minutes)..." -ForegroundColor Yellow
try {
    playwright install
    Write-Host "✓ Browser drivers installed" -ForegroundColor Green
} catch {
    Write-Host "✗ Failed to install browser drivers" -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "🎉 Setup Complete!" -ForegroundColor Green
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "You can now use the web-search skill:" -ForegroundColor White
Write-Host '  python bing_search.py "your search query"' -ForegroundColor Gray
Write-Host ""
Write-Host "Options:" -ForegroundColor White
Write-Host "  --results N      Number of results (1-20)" -ForegroundColor Gray
Write-Host "  --screenshot     Capture screenshot" -ForegroundColor Gray
Write-Host "  --output file    Save to JSON file" -ForegroundColor Gray
Write-Host "  --headless       Run without visible window" -ForegroundColor Gray
Write-Host ""
