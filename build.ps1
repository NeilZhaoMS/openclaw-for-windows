# One-click build: desktop app + permissions manager -> portable zips -> installer exe
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path

# Use the bundled Node (v22) instead of the outdated system Node
$openclawNode = "$env:USERPROFILE\.openclaw-node"
if (Test-Path "$openclawNode\node.exe") {
    $env:PATH = "$openclawNode;$env:PATH"
    Write-Host "  Using Node: $openclawNode ($(& node --version))"
} elseif (Test-Path "C:\Program Files\nodejs\node.exe") {
    $env:PATH = "C:\Program Files\nodejs;$env:PATH"
    Write-Host "  Using system Node: $(& node --version)"
} else {
    Write-Host "  ERROR: node.exe not found" -ForegroundColor Red
    exit 1
}

# Step 1a: Build & pack MicroClaw desktop app
Write-Host "`n=== Step 1a/4: Build & pack desktop ===" -ForegroundColor Cyan
Push-Location "$root\desktop"
npm run pack
Pop-Location

# Step 1b: Build & pack Permissions Manager
Write-Host "`n=== Step 1b/4: Build & pack permissions-manager ===" -ForegroundColor Cyan
Push-Location "$root\permissions-manager"
npm run build
# Use a fresh output dir to avoid app.asar file locks from Defender/indexer
$permOut = "release_$(Get-Date -Format 'HHmmss')"
npx electron-builder --win --dir --config.directories.output=$permOut
Pop-Location

# Step 2: Create portable zips
Write-Host "`n=== Step 2/4: Create portable zips ===" -ForegroundColor Cyan
$zipPath = "$root\dist\microclaw-portable.zip"
if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
Compress-Archive -Path "$root\desktop\release\win-unpacked\*" -DestinationPath $zipPath
Write-Host "  -> $zipPath ($([math]::Round((Get-Item $zipPath).Length / 1MB, 1)) MB)"

$permZipPath = "$root\dist\permissions-manager-portable.zip"
if (Test-Path $permZipPath) { Remove-Item $permZipPath -Force }
$permUnpacked = "$root\permissions-manager\$permOut\win-unpacked"
Compress-Archive -Path "$permUnpacked\*" -DestinationPath $permZipPath
Write-Host "  -> $permZipPath ($([math]::Round((Get-Item $permZipPath).Length / 1MB, 1)) MB)"

# Step 3: Build installer exe
Write-Host "`n=== Step 3/4: Build installer exe ===" -ForegroundColor Cyan
Push-Location $root
$pyinstaller = Get-Command pyinstaller -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty Source
if (-not $pyinstaller) {
    # Try known venv locations (USERPROFILE may differ from actual home)
    $homeDir = [System.IO.Path]::GetDirectoryName([System.IO.Path]::GetDirectoryName($root))
    $candidates = @(
        "$homeDir\PycharmProjects\gpt\venv\Scripts\pyinstaller.exe",
        "C:\Users\yuxwei\PycharmProjects\gpt\venv\Scripts\pyinstaller.exe",
        "$env:USERPROFILE\PycharmProjects\gpt\venv\Scripts\pyinstaller.exe"
    )
    foreach ($c in $candidates) {
        if (Test-Path $c) { $pyinstaller = $c; break }
    }
}
if ($pyinstaller -and (Test-Path $pyinstaller)) {
    & $pyinstaller OpenClawDeployer.spec --noconfirm
} else {
    # Fallback: try python -m PyInstaller
    try {
        python -m PyInstaller OpenClawDeployer.spec --noconfirm
    } catch {
        Write-Host "  WARNING: pyinstaller not found, skipping installer build" -ForegroundColor Yellow
    }
}
Pop-Location

Write-Host "`n=== Done ===" -ForegroundColor Green
Write-Host "  Installer:    $root\dist\MicroClawInstaller.exe"
Write-Host "  Portable:     $zipPath"
Write-Host "  Permissions:  $permZipPath"
