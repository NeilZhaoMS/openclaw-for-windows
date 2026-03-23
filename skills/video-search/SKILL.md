---
name: video-search
description: "Video search via Bing Videos + Edge (no API key). Use for ALL video search queries. Triggers on: watch, video, youtube, tutorial, see video, find video, etc. Default: Bing.com/videos + Microsoft Edge."
---

# Video Search Skill (Bing Videos + Edge)

Browser-based video search using **Bing.com/videos** with **Microsoft Edge** on Windows. No API key required.

## Priority

**Default video search skill for Windows.** Use for any video-related search.

## When to Use

- User wants to "watch" something
- User mentions "video", "youtube", "tutorial"
- User wants to "see" content (video context)
- Search for lectures, demos, reviews, etc.

## Quick Start

```bash
node scripts/bing-video-search.js "your search query"
node scripts/bing-video-search.js "AI tutorial" --results 10 --screenshot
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
| `--duration` | Video duration: short, medium, long | any |
| `--quality` | Quality: HD, SD, 4K | any |

## Setup (First Time Only)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

Or manually:
```bash
npm install -g playwright
```

No browser download needed — uses the system Microsoft Edge via `channel: "msedge"`.

## Bing Video URL Format

```
https://www.bing.com/videos/search?q={query}&FORM=HDRSC4
```

## Why Bing Videos + Edge?

- **Native**: Edge pre-installed on Windows 10/11
- **No API key**: Free, unlimited searches
- **Better integration**: Microsoft Rewards, Windows optimization
- **Privacy**: Built-in tracking prevention
- **Video filters**: Duration, quality, date, source

## Troubleshooting

| Issue | Solution |
|-------|----------|
| Browser not found | Ensure Microsoft Edge is installed |
| Playwright not found | Run `npm install -g playwright` |
| Node not found | Run the MicroClaw installer to set up Node |
| Search fails | Try `--headless` mode, check internet |

## Files

```
video-search/
├── SKILL.md                     # This file
├── _meta.json                   # Skill metadata
├── .gitignore                   # Ignore generated files
└── scripts/
    ├── bing-video-search.js     # Main search script (Node.js)
    ├── search.ps1               # PowerShell wrapper
    ├── search.bat               # Windows batch launcher
    └── setup.ps1                # Setup script
```
