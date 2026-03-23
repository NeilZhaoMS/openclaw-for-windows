#!/usr/bin/env python3
"""
Bing Video Search Script

Searches for videos using Bing.com/videos via Microsoft Edge browser automation.
This is the DEFAULT video search script for Windows desktop.

Usage:
    python bing_video_search.py "<search query>" [--results N] [--screenshot] [--output file.json] [--headless]

Examples:
    python bing_video_search.py "AI tutorial"
    python bing_video_search.py "python basics" --results 10 --screenshot
    python bing_video_search.py "machine learning" --output results.json

URL Format:
    https://www.bing.com/videos/search?q={query}&FORM=HDRSC4
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout
except ImportError:
    print("Error: Playwright not installed. Run: pip install playwright")
    print("Then run: playwright install")
    sys.exit(1)


def find_edge_executable():
    """Find Microsoft Edge executable path on Windows."""
    import platform
    
    if platform.system() != "Windows":
        return None
    
    edge_paths = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files (x86)\Microsoft\Edge Beta\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge Beta\Application\msedge.exe",
        r"C:\Program Files (x86)\Microsoft\Edge Dev\Application\msedge.exe",
    ]
    
    for path in edge_paths:
        if Path(path).exists():
            return path
    
    # Try Windows registry
    try:
        import winreg
        reg_paths = [
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Edge\BLBeacon"),
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Edge\BLBeacon"),
        ]
        
        for hive, path in reg_paths:
            try:
                key = winreg.OpenKey(hive, path)
                edge_path, _ = winreg.QueryValueEx(key, "path")
                if Path(edge_path).exists():
                    winreg.CloseKey(key)
                    return edge_path
                winreg.CloseKey(key)
            except (FileNotFoundError, WindowsError):
                continue
    except ImportError:
        pass
    
    return None


def search_bing_videos(
    query: str,
    num_results: int = 5,
    screenshot: bool = False,
    output_path: str = None,
    headless: bool = False,
    browser_type: str = "edge",
    edge_path: str = None,
    timeout_ms: int = 30000,
    duration: str = None,
    quality: str = None
):
    """
    Perform a Bing video search and extract results.
    
    Args:
        query: Search query string
        num_results: Number of results to extract (default: 5, max: 20)
        screenshot: Whether to capture screenshot (default: False)
        output_path: Path to save results JSON (default: stdout)
        headless: Run browser in headless mode (default: False)
        browser_type: Browser to use (default: edge)
        edge_path: Custom Edge executable path
        timeout_ms: Page load timeout in milliseconds (default: 30000)
        duration: Video duration filter: short, medium, long
        quality: Video quality filter: HD, SD, 4K
    
    Returns:
        dict: Search results with query, timestamp, and results list
    """
    num_results = min(max(1, num_results), 20)
    
    results = {
        "query": query,
        "timestamp": datetime.now().isoformat(),
        "search_url": None,
        "results": [],
        "screenshot_path": None
    }
    
    with sync_playwright() as p:
        browser = None
        try:
            launch_args = {
                "headless": headless,
                "args": [
                    "--disable-gpu",
                    "--no-sandbox",
                    "--disable-dev-shm-usage",
                ]
            }
            
            executable_path = None
            
            if browser_type == "edge" or edge_path:
                if edge_path:
                    executable_path = edge_path
                    print(f"✓ Using custom Edge path: {executable_path}")
                else:
                    executable_path = find_edge_executable()
                    if executable_path:
                        print(f"✓ Using Microsoft Edge: {executable_path}")
                    else:
                        print("⚠ Edge not found, falling back to Chromium")
                        browser_type = "chromium"
            
            if browser_type == "firefox":
                print(f"✓ Using Firefox")
                browser = p.firefox.launch(**launch_args)
            else:
                if executable_path:
                    launch_args["executable_path"] = executable_path
                print(f"✓ Using Chromium-based browser ({browser_type})")
                browser = p.chromium.launch(**launch_args)
            
            context = browser.new_context(
                viewport={"width": 1280, "height": 800},
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 Edg/120.0.0.0"
            )
            page = context.new_page()
            page.set_default_timeout(timeout_ms)
            
            # Build Bing Video search URL
            bing_url = f"https://www.bing.com/videos/search?q={query.replace(' ', '+')}&FORM=HDRSC4"
            
            # Add filters if specified
            filters = []
            if duration:
                filters.append(f"viddur:{duration}")
            if quality:
                filters.append(f"vidres:{quality}")
            if filters:
                bing_url += "&fq=" + "+".join(filters)
            
            results["search_url"] = bing_url
            print(f"Searching videos: {query}")
            print(f"URL: {bing_url}")
            
            page.goto(bing_url, wait_until="networkidle")
            
            try:
                page.wait_for_selector("#b_results", timeout=10000)
            except PlaywrightTimeout:
                print("Warning: Results container not found, proceeding anyway")
            
            # Extract video results
            # Bing video results are typically in <div class="dg-u"> or <div class="vidmod">
            result_selectors = [
                "div.dg-u",
                "div.vidmod",
                "div.vtm",
                "div.rich_dg"
            ]
            
            search_results = []
            for selector in result_selectors:
                elements = page.query_selector_all(selector)
                if elements:
                    for i, element in enumerate(elements[:num_results]):
                        try:
                            # Extract title
                            title_elem = element.query_selector("a") or element.query_selector("h2 a")
                            title = title_elem.inner_text().strip() if title_elem else "No title"
                            
                            # Extract URL
                            link_elem = element.query_selector("a")
                            url = link_elem.get_attribute("href") if link_elem else "No URL"
                            
                            # Extract thumbnail
                            thumb_elem = element.query_selector("img")
                            thumbnail = thumb_elem.get_attribute("src") if thumb_elem else "No thumbnail"
                            
                            # Extract source/channel
                            source_elem = element.query_selector(".vidsource") or element.query_selector(".tm")
                            source = source_elem.inner_text().strip() if source_elem else "Unknown source"
                            
                            # Extract duration
                            duration_elem = element.query_selector(".dur")
                            duration_text = duration_elem.inner_text().strip() if duration_elem else ""
                            
                            # Extract description/snippet
                            snippet_elem = element.query_selector(".desc") or element.query_selector("p")
                            snippet = snippet_elem.inner_text().strip() if snippet_elem else ""
                            
                            if title != "No title" and url != "No URL":
                                search_results.append({
                                    "position": i + 1,
                                    "title": title,
                                    "url": url,
                                    "thumbnail": thumbnail,
                                    "source": source,
                                    "duration": duration_text,
                                    "snippet": snippet[:200] if snippet else ""
                                })
                        except Exception as e:
                            print(f"Warning: Error extracting result {i+1}: {e}")
                            continue
                    break
            
            results["results"] = search_results
            
            if screenshot:
                screenshot_path = f"bing_video_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                page.screenshot(path=screenshot_path, full_page=False)
                results["screenshot_path"] = screenshot_path
                print(f"Screenshot saved: {screenshot_path}")
            
            print(f"\nFound {len(search_results)} video results")
            
        except Exception as e:
            print(f"Error during search: {e}")
            results["error"] = str(e)
        finally:
            if browser:
                browser.close()
    
    if output_path:
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(results, f, indent=2, ensure_ascii=False)
        print(f"Results saved to: {output_path}")
    else:
        print("\n" + "=" * 80)
        print("VIDEO SEARCH RESULTS")
        print("=" * 80)
        for result in results["results"]:
            print(f"\n[{result['position']}] {result['title']}")
            print(f"    Source: {result['source']} | Duration: {result['duration']}")
            print(f"    URL: {result['url']}")
            if result['snippet']:
                print(f"    {result['snippet'][:150]}{'...' if len(result['snippet']) > 150 else ''}")
        print("=" * 80)
    
    return results


def main():
    parser = argparse.ArgumentParser(
        description="Search Bing Videos using browser automation",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python bing_video_search.py "AI tutorial"
  python bing_video_search.py "python basics" --results 10 --screenshot
  python bing_video_search.py "machine learning" --output results.json --headless
  python bing_video_search.py "query" --duration short --quality HD
        """
    )
    
    parser.add_argument("query", nargs="?", help="Search query")
    parser.add_argument("--query", "-q", dest="query_opt", help="Search query (alternative)")
    parser.add_argument("--results", "-n", type=int, default=5, help="Number of results (default: 5, max: 20)")
    parser.add_argument("--screenshot", "-s", action="store_true", help="Capture screenshot")
    parser.add_argument("--output", "-o", help="Output file path for JSON results")
    parser.add_argument("--headless", action="store_true", help="Run browser in headless mode")
    parser.add_argument("--browser", choices=["edge", "chromium", "chrome", "firefox"], default="edge", help="Browser to use")
    parser.add_argument("--edge-path", help="Custom Edge executable path")
    parser.add_argument("--timeout", type=int, default=30000, help="Page load timeout (ms)")
    parser.add_argument("--duration", choices=["short", "medium", "long"], help="Video duration filter")
    parser.add_argument("--quality", choices=["HD", "SD", "4K"], help="Video quality filter")
    
    args = parser.parse_args()
    
    query = args.query or args.query_opt
    if not query:
        parser.print_help()
        print("\nError: Search query is required")
        sys.exit(1)
    
    results = search_bing_videos(
        query=query,
        num_results=args.results,
        screenshot=args.screenshot,
        output_path=args.output,
        headless=args.headless,
        browser_type=args.browser,
        edge_path=args.edge_path,
        timeout_ms=args.timeout,
        duration=args.duration,
        quality=args.quality
    )
    
    if "error" in results:
        sys.exit(1)


if __name__ == "__main__":
    main()
