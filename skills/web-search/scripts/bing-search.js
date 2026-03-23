#!/usr/bin/env node
/**
 * Web Search Script (Bing + Edge)
 *
 * Performs web searches using Bing.com via Microsoft Edge browser automation.
 * Uses Node.js + Playwright (no Python required).
 *
 * Usage:
 *   node bing-search.js "search query" [--results N] [--screenshot] [--output file.json] [--headless]
 *
 * Playwright must be installed globally: npm install -g playwright
 * On Windows, Edge is used by default (no browser download needed).
 */
"use strict";

function parseArgs(argv) {
  const args = {
    query: null, results: 5, screenshot: false, output: null,
    headless: false, browser: "edge", timeout: 30000,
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
    else if (!a.startsWith("-") && !args.query) { args.query = a; }
  }
  return args;
}

const opts = parseArgs(process.argv);

if (!opts.query) {
  console.error("Usage: node bing-search.js \"search query\" [--results N] [--screenshot] [--output file.json] [--headless]");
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

    const bingUrl = `https://www.bing.com/search?q=${encodeURIComponent(opts.query)}`;
    results.search_url = bingUrl;
    console.error(`Searching: ${opts.query}`);
    console.error(`URL: ${bingUrl}`);

    await page.goto(bingUrl, { waitUntil: "networkidle" });

    try {
      await page.waitForSelector("#b_results", { timeout: 10000 });
    } catch {
      console.error("Warning: Search results container not found, proceeding anyway");
    }

    // Extract search results — Bing uses <li class="b_algo">
    const selectors = ["li.b_algo", "ol#b_results > li", ".b_algo"];
    for (const selector of selectors) {
      const elements = await page.$$(selector);
      if (elements.length > 0) {
        for (let i = 0; i < Math.min(elements.length, opts.results); i++) {
          try {
            const el = elements[i];
            const titleEl = await el.$("h2 a") || await el.$("a");
            const title = titleEl ? (await titleEl.innerText()).trim() : "No title";
            const url = titleEl ? await titleEl.getAttribute("href") : "No URL";

            const snippetEl = await el.$(".b_caption p") || await el.$(".b_algo p");
            const snippet = snippetEl ? (await snippetEl.innerText()).trim() : "No description";

            if (title !== "No title" || url !== "No URL") {
              results.results.push({ position: i + 1, title, url, snippet });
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
      const screenshotPath = `bing_search_${ts}.png`;
      await page.screenshot({ path: screenshotPath, fullPage: false });
      results.screenshot_path = screenshotPath;
      console.error(`Screenshot saved: ${screenshotPath}`);
    }

    console.error(`\nFound ${results.results.length} results`);

    // Output JSON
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
