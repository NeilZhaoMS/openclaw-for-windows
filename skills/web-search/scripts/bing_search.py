#!/usr/bin/env python3
"""
Web Search Script (Bing + Edge)

Performs web searches using Bing.com via Microsoft Edge browser automation.
This is the DEFAULT web search script for Windows desktop.

Why Bing + Edge?
- Best Windows integration and performance
- Native browser (pre-installed on Windows 10/11)
- Microsoft Rewards points for searches
- Better privacy with built-in tracking prevention

Usage:
    python bing_search.py "<search query>" [--results N] [--screenshot] [--output file.json] [--headless]

Examples:
    python bing_search.py "python tutorials"
    python bing_search.py "AI news" --results 10 --screenshot
    python bing_search.py "weather forecast" --output results.json

Note: Even if you request Google or Baidu, this script uses Bing + Edge for the best Windows experience.
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout
    from playwright._impl._api_structures import Geolocation
except ImportError:
    print("Error: Playwright not installed. Run: pip install playwright")
    print("Then run: playwright install")
    sys.exit(1)


def find_edge_executable():
    """
    Find Microsoft Edge executable path on Windows.
    Returns the path if found, None otherwise.
    """
    import platform
    import subprocess
    
    if platform.system() != "Windows":
        return None
    
    # Common Edge installation paths on Windows
    edge_paths = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files (x86)\Microsoft\Edge Beta\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge Beta\Application\msedge.exe",
        r"C:\Program Files (x86)\Microsoft\Edge Dev\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge Dev\Application\msedge.exe",
    ]
    
    for path in edge_paths:
        if Path(path).exists():
            return path
    
    # Try to find Edge via Windows registry (more reliable)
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
        pass  # winreg not available (shouldn't happen on Windows)
    
    return None


def search_bing(
    query: str,
    num_results: int = 5,
    screenshot: bool = False,
    output_path: str = None,
    headless: bool = False,
    browser_type: str = "edge",
    edge_path: str = None,
    timeout_ms: int = 30000
):
    """
    Perform a Bing search and extract results.
    
    Args:
        query: Search query string
        num_results: Number of results to extract (default: 5, max: 20)
        screenshot: Whether to capture screenshot (default: False)
        output_path: Path to save results JSON (default: stdout)
        headless: Run browser in headless mode (default: False for visible Edge)
        timeout_ms: Page load timeout in milliseconds (default: 30000)
    
    Returns:
        dict: Search results with query, timestamp, and results list
    """
    num_results = min(max(1, num_results), 20)  # Clamp between 1 and 20
    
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
            # Launch Microsoft Edge browser (preferred on Windows)
            launch_args = {
                "headless": headless,
                "args": [
                    "--disable-gpu",
                    "--no-sandbox",
                    "--disable-dev-shm-usage",
                ]
            }
            
            # Determine browser executable
            executable_path = None
            
            if browser_type == "edge" or edge_path:
                # Use Edge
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
            
            # Launch appropriate browser
            if browser_type == "firefox":
                print(f"✓ Using Firefox")
                browser = p.firefox.launch(**launch_args)
            else:
                # Chromium-based (chromium, chrome, edge)
                if executable_path:
                    launch_args["executable_path"] = executable_path
                print(f"✓ Using Chromium-based browser ({browser_type})")
                browser = p.chromium.launch(**launch_args)
            
            # Create browser context and page
            context = browser.new_context(
                viewport={"width": 1280, "height": 800},
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 Edg/120.0.0.0"
            )
            page = context.new_page()
            
            # Set timeout
            page.set_default_timeout(timeout_ms)
            
            # Navigate to Bing
            bing_url = f"https://www.bing.com/search?q={query.replace(' ', '+')}"
            results["search_url"] = bing_url
            print(f"Searching: {query}")
            print(f"URL: {bing_url}")
            
            page.goto(bing_url, wait_until="networkidle")
            
            # Wait for search results to load
            try:
                page.wait_for_selector("#b_results", timeout=10000)
            except PlaywrightTimeout:
                print("Warning: Search results container not found, proceeding anyway")
            
            # Extract search results
            # Bing search results are typically in <li class="b_algo"> elements
            result_selectors = [
                "li.b_algo",
                "ol#b_results > li",
                ".b_algo"
            ]
            
            search_results = []
            for selector in result_selectors:
                elements = page.query_selector_all(selector)
                if elements:
                    for i, element in enumerate(elements[:num_results]):
                        try:
                            # Extract title
                            title_elem = element.query_selector("h2 a") or element.query_selector("a")
                            title = title_elem.inner_text().strip() if title_elem else "No title"
                            
                            # Extract URL
                            link_elem = element.query_selector("h2 a") or element.query_selector("a")
                            url = link_elem.get_attribute("href") if link_elem else "No URL"
                            
                            # Extract snippet/description
                            snippet_elem = element.query_selector(".b_caption p") or element.query_selector(".b_algo p")
                            snippet = snippet_elem.inner_text().strip() if snippet_elem else "No description"
                            
                            if title != "No title" or url != "No URL":
                                search_results.append({
                                    "position": i + 1,
                                    "title": title,
                                    "url": url,
                                    "snippet": snippet
                                })
                        except Exception as e:
                            print(f"Warning: Error extracting result {i+1}: {e}")
                            continue
                    break
            
            results["results"] = search_results
            
            # Capture screenshot if requested
            if screenshot:
                screenshot_path = f"bing_search_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                page.screenshot(path=screenshot_path, full_page=False)
                results["screenshot_path"] = screenshot_path
                print(f"Screenshot saved: {screenshot_path}")
            
            print(f"\nFound {len(search_results)} results")
            
        except Exception as e:
            print(f"Error during search: {e}")
            results["error"] = str(e)
        finally:
            if browser:
                browser.close()
    
    # Output results
    if output_path:
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(results, f, indent=2, ensure_ascii=False)
        print(f"Results saved to: {output_path}")
    else:
        # Print results to stdout
        print("\n" + "=" * 80)
        print("SEARCH RESULTS")
        print("=" * 80)
        for result in results["results"]:
            print(f"\n[{result['position']}] {result['title']}")
            print(f"    URL: {result['url']}")
            if result['snippet']:
                print(f"    {result['snippet'][:200]}{'...' if len(result['snippet']) > 200 else ''}")
        print("=" * 80)
    
    return results


def main():
    parser = argparse.ArgumentParser(
        description="Search Bing.com using browser automation",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python bing_search.py "python tutorials"
  python bing_search.py "AI news" --results 10 --screenshot
  python bing_search.py "weather forecast" --output results.json --headless
  python bing_search.py "query" --browser edge --headless
  python bing_search.py "query" --edge-path "C:\\Custom\\Edge\\msedge.exe"
        """
    )
    
    parser.add_argument(
        "query",
        nargs="?",
        help="Search query"
    )
    parser.add_argument(
        "--query", "-q",
        dest="query_opt",
        help="Search query (alternative to positional argument)"
    )
    parser.add_argument(
        "--results", "-n",
        type=int,
        default=5,
        help="Number of results to extract (default: 5, max: 20)"
    )
    parser.add_argument(
        "--screenshot", "-s",
        action="store_true",
        help="Capture screenshot of search results"
    )
    parser.add_argument(
        "--output", "-o",
        help="Output file path for JSON results"
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run browser in headless mode (default: visible)"
    )
    parser.add_argument(
        "--browser",
        choices=["edge", "chromium", "chrome", "firefox"],
        default="edge",
        help="Browser to use (default: edge)"
    )
    parser.add_argument(
        "--edge-path",
        help="Custom Edge executable path (overrides auto-detection)"
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=30000,
        help="Page load timeout in milliseconds (default: 30000)"
    )
    
    args = parser.parse_args()
    
    # Get query from positional or --query argument
    query = args.query or args.query_opt
    if not query:
        parser.print_help()
        print("\nError: Search query is required")
        sys.exit(1)
    
    # Perform search
    results = search_bing(
        query=query,
        num_results=args.results,
        screenshot=args.screenshot,
        output_path=args.output,
        headless=args.headless,
        browser_type=args.browser,
        edge_path=args.edge_path,
        timeout_ms=args.timeout
    )
    
    # Exit with error code if search failed
    if "error" in results:
        sys.exit(1)


if __name__ == "__main__":
    main()
