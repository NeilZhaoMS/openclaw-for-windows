@echo off
REM Video Search - Bing Videos + Edge
REM Usage: search.bat "your search query"

if "%~1"=="" (
    echo Usage: search.bat "your search query"
    echo Example: search.bat "AI tutorial"
    exit /b 1
)

cd /d "%~dp0"
powershell -ExecutionPolicy Bypass -File search.ps1 %*
