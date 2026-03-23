@echo off
REM Image Search - Bing Images + Edge
REM Usage: search.bat "your search query"

if "%~1"=="" (
    echo Usage: search.bat "your search query"
    echo Example: search.bat "AI artwork"
    exit /b 1
)

cd /d "%~dp0"
powershell -ExecutionPolicy Bypass -File search.ps1 %*
