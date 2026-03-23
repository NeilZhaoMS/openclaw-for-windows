---
name: image-search
description: "Image search via Bing Images + Edge (no API key). Use for ALL image search queries. Triggers on: image, picture, photo, find image, show me, etc. Default: Bing.com/images + Microsoft Edge."
---

# Image Search Skill (Bing Images + Edge)

Browser-based image search using **Bing.com/images** with **Microsoft Edge** on Windows. No API key required.

## ⚡ Priority

**Default image search skill for Windows.** Use for any image-related search.

## When to Use

- User wants to "see" images
- User mentions "image", "picture", "photo"
- User says "show me" (visual context)
- Search for wallpapers, diagrams, charts, etc.

## Quick Start

```bash
python scripts/bing_image_search.py "your search query"
python scripts/bing_image_search.py "AI artwork" --results 10 --screenshot
```

Or use the batch launcher:
```bash
scripts\search.bat "your search query"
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
| `--edge-path` | Custom Edge path | auto-detect |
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
pip install playwright
playwright install
```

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
| Playwright not installed | Run `pip install playwright && playwright install` |
| Python not found | Install from python.org or Microsoft Store |
| Search fails | Try `--headless` mode, check internet |

## Files

```
image-search/
├── SKILL.md                    # This file
├── _meta.json                  # Skill metadata
├── .gitignore                  # Ignore generated files
└── scripts/
    ├── bing_image_search.py    # Main search script
    ├── search.bat              # Windows launcher
    └── setup.ps1               # Setup script
```
