#!/usr/bin/env node
/**
 * Bing Video Search Script
 *
 * Searches for videos using Bing.com/videos via Microsoft Edge browser automation.
 * Uses Node.js + Playwright (no Python required).
 *
 * Usage:
 *   node bing-video-search.js "search query" [--results N] [--screenshot] [--output file.json] [--headless]
 *
 * Playwright must be installed globally: npm install -g playwright
 * On Windows, Edge is used by default (no browser download needed).
 */
"use strict";

function parseArgs(argv) {
  const args = {
    query: null, results: 5, screenshot: false, output: null,
    headless: false, browser: "edge", timeout: 30000,
    duration: null, quality: null,
  };
  for (let i = 2; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--results" || a === "-n") { args.results = parseInt(argv[++i], 10); }
    else if (a === "--screenshot" || a === "-s") { args.screenshot = true; }
    else if (a === "--output" || a === "-o") { args.output = argv[++i]; }
    else if (a === "--headless") { args.headless = true; }
    else if (a === "--browser") { args.browser = argv[++i]; }
    else if (a === "--query" || a === "-q") { args.query = argv[++i]; }
    else if (a === "--timeout") { args.timeout = parseInt(argv[++i], 10); }
    else if (a === "--duration") { args.duration = argv[++i]; }
    else if (a === "--quality") { args.quality = argv[++i]; }
    else if (!a.startsWith("-") && !args.query) { args.query = a; }
  }
  return args;
}

const opts = parseArgs(process.argv);

if (!opts.query) {
  console.error("Usage: node bing-video-search.js \"search query\" [--results N] [--screenshot] [--output file.json] [--headless]");
  process.exit(1);
}

let playwright;
try {
  playwright = require("playwright");
} catch {
  console.error("Playwright not found. Install it: npm install -g playwright");
  process.exit(1);
}

const fs = require("fs");

opts.results = Math.min(Math.max(1, opts.results), 20);

(async () => {
  const results = {
    query: opts.query,
    timestamp: new Date().toISOString(),
    search_url: null,
    results: [],
    screenshot_path: null,
  };

  const browser = await playwright.chromium.launch({
    channel: process.platform === "win32" ? "msedge" : undefined,
    headless: opts.headless,
    args: ["--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage"],
  });

  try {
    const context = await browser.newContext({
      viewport: { width: 1280, height: 800 },
    });
    const page = await context.newPage();
    page.setDefaultTimeout(opts.timeout);

    // Build Bing Video search URL
    let bingUrl = `https://www.bing.com/videos/search?q=${encodeURIComponent(opts.query)}&FORM=HDRSC4`;
    const filters = [];
    if (opts.duration) filters.push(`viddur:${opts.duration}`);
    if (opts.quality) filters.push(`vidres:${opts.quality}`);
    if (filters.length) bingUrl += `&fq=${filters.join("+")}`;

    results.search_url = bingUrl;
    console.error(`Searching videos: ${opts.query}`);
    console.error(`URL: ${bingUrl}`);

    await page.goto(bingUrl, { waitUntil: "networkidle" });

    try {
      await page.waitForSelector("#b_results", { timeout: 10000 });
    } catch {
      console.error("Warning: Results container not found, proceeding anyway");
    }

    // Extract video results — Bing uses div.mc_vtvc cards
    const selectors = ["div.mc_vtvc", "div.dg_u", "div.dg-u", "div.vidmod"];
    for (const selector of selectors) {
      const elements = await page.$$(selector);
      if (elements.length > 0) {
        for (let i = 0; i < Math.min(elements.length, opts.results); i++) {
          try {
            const el = elements[i];

            // Title from .mc_vtvc_title or fallback to link aria-label
            const titleEl = await el.$(".mc_vtvc_title");
            let title = titleEl ? (await titleEl.innerText()).trim() : "";
            if (!title) {
              const linkEl = await el.$("a");
              title = linkEl ? (await linkEl.getAttribute("aria-label") || "").trim() : "No title";
            }

            // URL: prefer ourl (original URL) from .mc_vtvc_con_rc, fallback to link href
            const conEl = await el.$(".mc_vtvc_con_rc");
            let url = conEl ? await conEl.getAttribute("ourl") : null;
            if (!url) {
              const linkEl = await el.$("a");
              url = linkEl ? await linkEl.getAttribute("href") : "No URL";
            }

            const thumbEl = await el.$("img");
            const thumbnail = thumbEl ? await thumbEl.getAttribute("src") : "No thumbnail";

            // Duration from .mc_bc_rc.items
            const durEl = await el.$(".mc_bc_rc.items");
            const duration = durEl ? (await durEl.innerText()).trim() : "";

            // Source and channel from .mc_vtvc_meta_row spans
            const metaRows = await el.$$(".mc_vtvc_meta_row");
            let source = "Unknown source";
            let snippet = "";
            if (metaRows.length >= 2) {
              source = (await metaRows[1].innerText()).trim();
            }
            if (metaRows.length >= 1) {
              snippet = (await metaRows[0].innerText()).trim();
              if (snippet.length > 200) snippet = snippet.slice(0, 200);
            }

            if (title && title !== "No title" && url && url !== "No URL") {
              results.results.push({
                position: i + 1, title, url, thumbnail, source, duration, snippet,
              });
            }
          } catch (e) {
            console.error(`Warning: Error extracting result ${i + 1}: ${e.message}`);
          }
        }
        break;
      }
    }

    if (opts.screenshot) {
      const ts = new Date().toISOString().replace(/[:.]/g, "").slice(0, 15);
      const screenshotPath = `bing_video_${ts}.png`;
      await page.screenshot({ path: screenshotPath, fullPage: false });
      results.screenshot_path = screenshotPath;
      console.error(`Screenshot saved: ${screenshotPath}`);
    }

    console.error(`\nFound ${results.results.length} video results`);

    const json = JSON.stringify(results, null, 2);
    if (opts.output) {
      fs.writeFileSync(opts.output, json, "utf-8");
      console.error(`Results saved to: ${opts.output}`);
    } else {
      console.log(json);
    }
  } catch (e) {
    console.error(`Error during search: ${e.message}`);
    results.error = e.message;
    console.log(JSON.stringify(results, null, 2));
    process.exitCode = 1;
  } finally {
    await browser.close();
  }
})();
