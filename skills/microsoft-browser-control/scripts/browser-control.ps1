<#
.SYNOPSIS
    Browser control via Playwright.
.DESCRIPTION
    Launches a Playwright browser instance and executes the specified action.
    Called by the microsoft-browser-control skill.
.PARAMETER Action
    The action to perform: navigate, screenshot, extract, click, fill, evaluate
.PARAMETER Params
    JSON string of parameters for the action.
.EXAMPLE
    pwsh browser-control.ps1 navigate '{"url":"https://example.com"}'
    pwsh browser-control.ps1 screenshot '{"url":"https://example.com","output":"shot.png"}'
#>
param(
    [Parameter(Mandatory=$true, Position=0)]
    [ValidateSet("navigate", "screenshot", "extract", "click", "fill", "evaluate")]
    [string]$Action,

    [Parameter(Mandatory=$true, Position=1)]
    [string]$Params
)

$ErrorActionPreference = "Stop"

# Parse JSON params
$p = $Params | ConvertFrom-Json

# Resolve playwright CLI
$playwrightCmd = Get-Command npx -ErrorAction SilentlyContinue
if (-not $playwrightCmd) {
    Write-Error "npx not found. Please install Node.js and Playwright."
    exit 1
}

# Build the Node.js inline script based on action
$url = $p.url
$headless = if ($null -ne $p.headless) { $p.headless } else { $true }
$timeout = if ($null -ne $p.timeout) { $p.timeout } else { 30000 }

$nodeScript = @"
const { chromium } = require('playwright');
(async () => {
    const browser = await chromium.launch({ headless: $($headless.ToString().ToLower()) });
    const page = await browser.newPage();
    try {
        await page.goto('$url', { timeout: $timeout, waitUntil: 'domcontentloaded' });
"@

switch ($Action) {
    "navigate" {
        $nodeScript += @"

        const title = await page.title();
        console.log(JSON.stringify({ title, url: page.url() }));
"@
    }
    "screenshot" {
        $output = if ($p.output) { $p.output } else { "screenshot.png" }
        $fullPage = if ($p.full_page) { "true" } else { "false" }
        if ($p.selector) {
            $nodeScript += @"

        const el = await page.locator('$($p.selector)');
        await el.screenshot({ path: '$output' });
        console.log(JSON.stringify({ saved: '$output', selector: '$($p.selector)' }));
"@
        } else {
            $nodeScript += @"

        await page.screenshot({ path: '$output', fullPage: $fullPage });
        console.log(JSON.stringify({ saved: '$output', fullPage: $fullPage }));
"@
        }
    }
    "extract" {
        $format = if ($p.format) { $p.format } else { "text" }
        $selector = if ($p.selector) { $p.selector } else { "body" }
        switch ($format) {
            "html" {
                $nodeScript += @"

        const content = await page.locator('$selector').innerHTML();
        console.log(content);
"@
            }
            "text" {
                $nodeScript += @"

        const content = await page.locator('$selector').innerText();
        console.log(content);
"@
            }
            default {
                $nodeScript += @"

        const content = await page.locator('$selector').innerText();
        console.log(JSON.stringify({ text: content }));
"@
            }
        }
    }
    "click" {
        $waitAfter = if ($p.wait_after) { $p.wait_after } else { 1000 }
        $nodeScript += @"

        await page.locator('$($p.selector)').click();
        await page.waitForTimeout($waitAfter);
        console.log(JSON.stringify({ clicked: '$($p.selector)', title: await page.title() }));
"@
    }
    "fill" {
        $fields = $p.fields | ConvertTo-Json -Compress
        $nodeScript += @"

        const fields = $fields;
        for (const f of fields) {
            await page.locator(f.selector).fill(f.value);
        }
"@
        if ($p.submit_selector) {
            $nodeScript += @"

        await page.locator('$($p.submit_selector)').click();
        await page.waitForTimeout(1000);
"@
        }
        $nodeScript += @"

        console.log(JSON.stringify({ filled: fields.length, title: await page.title() }));
"@
    }
    "evaluate" {
        $nodeScript += @"

        const result = await page.evaluate(() => $($p.script));
        console.log(JSON.stringify({ result }));
"@
    }
}

$nodeScript += @"

    } finally {
        await browser.close();
    }
})();
"@

# Execute via node
$nodeExe = Get-Command node -ErrorAction SilentlyContinue
if (-not $nodeExe) {
    Write-Error "node not found. Please install Node.js."
    exit 1
}

$nodeScript | & node -e -
