#!/usr/bin/env node
/**
 * Bing Image Search Script
 *
 * Searches for images using Bing.com/images via Microsoft Edge browser automation.
 * Uses Node.js + Playwright (no Python required).
 *
 * Usage:
 *   node bing-image-search.js "search query" [--results N] [--screenshot] [--output file.json] [--headless]
 *
 * Playwright must be installed globally: npm install -g playwright
 * On Windows, Edge is used by default (no browser download needed).
 */
"use strict";

function parseArgs(argv) {
  const args = {
    query: null, results: 10, screenshot: false, output: null,
    headless: false, browser: "edge", timeout: 30000,
    size: null, color: null, type: null,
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
    else if (a === "--size") { args.size = argv[++i]; }
    else if (a === "--color") { args.color = argv[++i]; }
    else if (a === "--type") { args.type = argv[++i]; }
    else if (!a.startsWith("-") && !args.query) { args.query = a; }
  }
  return args;
}

const opts = parseArgs(process.argv);

if (!opts.query) {
  console.error("Usage: node bing-image-search.js \"search query\" [--results N] [--screenshot] [--output file.json] [--headless]");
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

opts.results = Math.min(Math.max(1, opts.results), 50);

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

    // Build Bing Image search URL
    let bingUrl = `https://www.bing.com/images/search?q=${encodeURIComponent(opts.query)}&form=HDRSC3&first=1`;
    if (opts.size) bingUrl += `&iss=${opts.size}`;
    if (opts.color) bingUrl += `&ic=${opts.color}`;
    if (opts.type) bingUrl += `&it=${opts.type}`;

    results.search_url = bingUrl;
    console.error(`Searching images: ${opts.query}`);
    console.error(`URL: ${bingUrl}`);

    await page.goto(bingUrl, { waitUntil: "networkidle" });

    try {
      await page.waitForSelector("#mmComponent_images_1", { timeout: 10000 });
    } catch {
      console.error("Warning: Results container not found, proceeding anyway");
    }

    // Extract image results
    const selectors = ["a.iusc", "div.dgControl", "div.mimg"];
    for (const selector of selectors) {
      const elements = await page.$$(selector);
      if (elements.length > 0) {
        for (let i = 0; i < Math.min(elements.length, opts.results); i++) {
          try {
            const el = elements[i];
            const imgEl = await el.$("img");
            const thumbnail = imgEl ? await imgEl.getAttribute("src") : null;

            // Full image URL from murl attribute or parent link
            let fullUrl = await el.getAttribute("murl");
            if (!fullUrl) {
              const linkEl = await el.$("a");
              fullUrl = linkEl ? await linkEl.getAttribute("href") : null;
            }

            // Title from alt text or aria-label
            let title = imgEl ? await imgEl.getAttribute("alt") : null;
            if (!title) {
              title = imgEl ? await imgEl.getAttribute("aria-label") : null;
            }
            title = title || `Image ${i + 1}`;

            // Source website
            const sourceEl = await el.$(".scs") || await el.$(".st");
            const source = sourceEl ? (await sourceEl.innerText()).trim() : "Unknown source";

            // Dimensions
            const dimEl = await el.$(".met");
            const dimensions = dimEl ? (await dimEl.innerText()).trim() : "";

            if (thumbnail) {
              results.results.push({
                position: i + 1, title, thumbnail,
                full_url: fullUrl || thumbnail, source, dimensions,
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
      const screenshotPath = `bing_image_${ts}.png`;
      await page.screenshot({ path: screenshotPath, fullPage: false });
      results.screenshot_path = screenshotPath;
      console.error(`Screenshot saved: ${screenshotPath}`);
    }

    console.error(`\nFound ${results.results.length} image results`);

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
