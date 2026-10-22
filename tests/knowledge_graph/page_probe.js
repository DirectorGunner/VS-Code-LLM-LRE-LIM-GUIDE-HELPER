/* Loads one graph page headless in an installed browser channel under Playwright and prints one JSON line: whether
   the channel launched and its version, the status line once it names the node count or after the last sample,
   every page error and console error, the samples taken and the seconds spent. A channel that does not launch is
   reported, not thrown, so the caller can name the gap. The Playwright package directory is the first argument,
   located by the caller, so no module search path is assumed. A checks file, a JSON list of {"id", "rev"}, adds one
   reading per entry once the page initialized: the node selected at that revision, with the panel title and the kind,
   label, glyph and fill of its drawn point. Usage: node page_probe.js <playwright package dir> <channel> <page path>
   [samples] [interval ms] [checks file] */
"use strict";
const fs = require("node:fs");
const path = require("node:path");

/* Keeps the API the page's GraphView.init answers, which the page itself discards, so the checks can drive the view. */
function captureApi() {
  let installed;
  Object.defineProperty(globalThis, "GraphView", {
    configurable: true,
    get: () => installed,
    set: (value) => { installed = Object.assign({}, value, { init: (doc, data) => (globalThis.graphViewApi = value.init(doc, data)) }); }
  });
}

/* Selects a node at a revision, lets two frames draw, and reads what the panel title and the node's drawn point name. */
async function readCheck({ id, rev }) {
  const api = globalThis.graphViewApi;
  api.select(id, true);
  api.setRev(rev);
  await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  const p = api.state.projected.find((q) => q.node.id === id);
  const style = p ? globalThis.GraphView.KIND_STYLE[p.kind] : null;
  return { id, rev, shown_rev: api.state.rev, title: document.getElementById("panel-title").textContent, kind: p ? p.kind : null, label: p ? p.label : null, glyph: style ? style.glyph : null, fill: p ? p.fill : null };
}

async function main() {
  const [playwrightDir, channel, pagePath, samplesArg, intervalArg, checksPath] = process.argv.slice(2);
  if (!playwrightDir || !channel || !pagePath) {
    console.error("usage: node page_probe.js <playwright package dir> <channel> <page path> [samples] [interval ms] [checks file]");
    process.exit(2);
  }
  const { chromium } = require(path.resolve(playwrightDir));
  const samples = Number(samplesArg || 80);
  const interval = Number(intervalArg || 250);
  const checks = checksPath ? JSON.parse(fs.readFileSync(checksPath, "utf8")) : null;
  const result = { channel, launched: false, version: null, status: null, initialized: false, errors: [], console_errors: [], samples: 0, seconds: 0 };
  const started = Date.now();
  let browser = null;
  try {
    browser = await chromium.launch({ channel, headless: true });
  } catch (error) {
    result.launch_error = String(error && error.message ? error.message : error).slice(0, 400);
    console.log(JSON.stringify(result));
    return;
  }
  try {
    result.launched = true;
    result.version = browser.version();
    const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
    page.on("pageerror", (error) => result.errors.push(String(error && error.stack ? error.stack : error).slice(0, 600)));
    page.on("console", (message) => {
      if (message.type() === "error") result.console_errors.push(message.text().slice(0, 600));
    });
    if (checks) await page.addInitScript(captureApi);
    await page.goto("file:///" + path.resolve(pagePath).replace(/\\/g, "/"), { waitUntil: "load", timeout: 120000 });
    for (let index = 0; index < samples; index += 1) {
      result.samples = index + 1;
      result.status = await page.evaluate(() => {
        const status = document.getElementById("status");
        return status ? status.textContent : null;
      });
      if (result.status && / nodes/.test(result.status)) {
        result.initialized = true;
        break;
      }
      await page.waitForTimeout(interval);
    }
    if (checks && result.initialized) {
      result.checks = [];
      for (const check of checks) result.checks.push(await page.evaluate(readCheck, check));
    }
  } finally {
    result.seconds = (Date.now() - started) / 1000;
    await browser.close();
    console.log(JSON.stringify(result));
  }
}

main().catch((error) => {
  console.error(String(error && error.stack ? error.stack : error));
  process.exit(1);
});
