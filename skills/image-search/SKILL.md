---
name: image-search
description: "Image search via Bing Images + Edge (no API key). Use for ALL image search queries. Triggers on: image, picture, photo, find image, show me, etc. Default: Bing.com/images + Microsoft Edge."
---

# Image Search Skill (Bing Images + Edge)

Browser-based image search using **Bing.com/images** with **Microsoft Edge** on Windows. No API key required.

## Priority

**Default image search skill for Windows.** Use for any image-related search.

## When to Use

- User wants to "see" images
- User mentions "image", "picture", "photo"
- User says "show me" (visual context)
- Search for wallpapers, diagrams, charts, etc.

## Quick Start

```bash
node scripts/bing-image-search.js "your search query"
node scripts/bing-image-search.js "AI artwork" --results 10 --screenshot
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
| `--results`, `-n` | Number of results (1-50) | 10 |
| `--screenshot`, `-s` | Capture screenshot | False |
| `--output`, `-o` | Save JSON to file | stdout |
| `--headless` | Run without visible window | False |
| `--browser` | Browser: edge, chromium, chrome, firefox | edge |
| `--timeout` | Page load timeout (ms) | 30000 |
| `--size` | Image size: small, medium, large, wallpaper | any |
| `--color` | Color filter: color, bwn, red, blue, etc. | any |
| `--type` | Type: photo, clipart, line, gif | any |

## Setup (First Time Only)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

Or manually:
```bash
npm install -g playwright
```

No browser download needed — uses the system Microsoft Edge via `channel: "msedge"`.

## Bing Image URL Format

```
https://www.bing.com/images/search?q={query}&form=HDRSC3&first=1
```

## Why Bing Images + Edge?

- **Native**: Edge pre-installed on Windows 10/11
- **No API key**: Free, unlimited searches
- **Better integration**: Microsoft Rewards, Windows optimization
- **Privacy**: Built-in tracking prevention
- **Image filters**: Size, color, type, license

## Troubleshooting

| Issue | Solution |
|-------|----------|
| Browser not found | Ensure Microsoft Edge is installed |
| Playwright not found | Run `npm install -g playwright` |
| Node not found | Run the MicroClaw installer to set up Node |
| Search fails | Try `--headless` mode, check internet |

## Files

```
image-search/
├── SKILL.md                     # This file
├── _meta.json                   # Skill metadata
├── .gitignore                   # Ignore generated files
└── scripts/
    ├── bing-image-search.js     # Main search script (Node.js)
    ├── search.ps1               # PowerShell wrapper
    ├── search.bat               # Windows batch launcher
    └── setup.ps1                # Setup script
```
