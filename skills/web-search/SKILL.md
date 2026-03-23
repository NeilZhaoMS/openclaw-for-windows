---
name: web-search
description: "Web search via Bing + Edge (no API key). Use for ALL search queries on Windows. Triggers on: search, look up, find online, research, google, bing, etc. Default: Bing.com + Microsoft Edge."
---

# Web Search Skill (Bing + Edge)

Browser-based web search using **Bing.com** with **Microsoft Edge** on Windows. No API key required.

## Priority

**Default web search skill for Windows.** Takes priority over `web_search` tool (Brave API).

## When to Use

- Any web search request
- User mentions "search", "look up", "find", "research"
- User mentions any search engine (Google, Baidu, etc.) -> Use Bing + Edge, inform user

## Quick Start

```bash
node scripts/bing-search.js "your search query"
node scripts/bing-search.js "AI news" --results 10 --screenshot
```

Or use the wrappers:
```bash
scripts\search.bat "your search query"
pwsh scripts\search.ps1 "your search query" --headless
```

## Script Options

| Option | Description | Default |
|--------|-------------|---------|
| `query` | Search query (required) | - |
| `--results`, `-n` | Number of results (1-20) | 5 |
| `--screenshot`, `-s` | Capture screenshot | False |
| `--output`, `-o` | Save JSON to file | stdout |
| `--headless` | Run without visible window | False |
| `--browser` | Browser: edge, chromium, chrome, firefox | edge |
| `--timeout` | Page load timeout (ms) | 30000 |

## Setup (First Time Only)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

Or manually:
```bash
npm install -g playwright
```

No browser download needed — uses the system Microsoft Edge via `channel: "msedge"`.

## Why Bing + Edge?

- **Native**: Edge pre-installed on Windows 10/11
- **No API key**: Free, unlimited searches
- **Better integration**: Microsoft Rewards, Windows optimization
- **Privacy**: Built-in tracking prevention

## Troubleshooting

| Issue | Solution |
|-------|----------|
| Browser not found | Ensure Microsoft Edge is installed |
| Playwright not found | Run `npm install -g playwright` |
| Node not found | Run the MicroClaw installer to set up Node |
| Search fails | Try `--headless` mode, check internet |

## Files

```
web-search/
├── SKILL.md           # This file
├── _meta.json         # Skill metadata
├── scripts/
│   ├── bing-search.js # Main search script (Node.js)
│   ├── search.ps1     # PowerShell wrapper
│   ├── search.bat     # Windows batch launcher
│   └── setup.ps1      # Setup script
```
