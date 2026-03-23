# Image Search Skill - Setup Script
# Run this ONCE to install Python dependencies

Write-Host "🖼️ Setting up image-search skill for Edge + Bing Images..." -ForegroundColor Cyan
Write-Host ""

# Check Python
Write-Host "Checking Python installation..." -ForegroundColor Yellow
try {
    $pythonVersion = python --version 2>&1
    Write-Host "✓ Python found: $pythonVersion" -ForegroundColor Green
} catch {
    Write-Host "✗ Python not found!" -ForegroundColor Red
    Write-Host ""
    Write-Host "Please install Python from:" -ForegroundColor Yellow
    Write-Host "  - Microsoft Store: Search for 'Python 3.12'" -ForegroundColor White
    Write-Host "  - Or: https://www.python.org/downloads/" -ForegroundColor White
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
Write-Host "Installing browser drivers..." -ForegroundColor Yellow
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
Write-Host "You can now search images:" -ForegroundColor White
Write-Host '  python bing_image_search.py "your query"' -ForegroundColor Gray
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
