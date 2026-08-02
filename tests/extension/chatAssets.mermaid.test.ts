/// <reference path="../../extension/src/webview/markdownit.d.ts" />
/** Chat-asset contract tests: ```mermaid fence rendering in the file viewer's Markdown view (UIX-078 GitHub parity). */
import assert from "node:assert/strict";
import * as crypto from "node:crypto";
import * as fs from "node:fs";
import * as path from "node:path";
import { test } from "node:test";

import { renderFileMarkdown } from "../../extension/src/webview/fileMarkdown";
import { read, readChatCss, root } from "./chatAssetsHelpers";

/** The vendored bundle identity chatHtml.ts records; packaging and the on-disk vendor must both match it. */
const PINNED_MERMAID_SHA256 = "74d7c46dabca328c2294733910a8aa1ed0c37451776e8d5295da38a2b758fb9b";

/** Execute the vendored markdown-it UMD in Function (global) scope so it attaches globalThis.markdownit. */
function loadVendorMarkdownIt(): void {
  if (globalThis.markdownit) return;
  new Function(read("media", "vendor", "markdown-it.min.js"))();
  assert.ok(globalThis.markdownit, "vendored markdown-it failed to expose the global factory");
}

test("mermaid fences emit escape-first placeholders; every other fence keeps the stock shape", () => {
  loadVendorMarkdownIt();
  const html = renderFileMarkdown([
    "```mermaid",
    "flowchart TD",
    '  A["<b>&amp; tags stay text</b>"] --> B',
    "```",
    "",
    "```python",
    'print("x")',
    "```",
    "",
    "```MERMAID extra-info",
    "graph LR",
    "```",
  ].join("\n"));
  assert.ok(html !== undefined, "the vendored markdown-it must render file Markdown");
  // The placeholder carries the raw diagram source as escaped text only — markup can never reach the DOM.
  assert.match(html, /<pre class="md-mermaid">flowchart TD\n {2}A\[&quot;&lt;b&gt;&amp;amp; tags stay text&lt;\/b&gt;&quot;\] --&gt; B\n<\/pre>/);
  assert.doesNotMatch(html, /<b>&amp; tags stay text<\/b>/, "mermaid source must never arrive as markup");
  // The language match is case-insensitive and ignores trailing info-string words, like GitHub's.
  assert.match(html, /<pre class="md-mermaid">graph LR\n<\/pre>/);
  // Non-mermaid fences keep the stock language-labeled shape untouched.
  assert.match(html, /<pre><code class="language-python">print\(&quot;x&quot;\)\n<\/code><\/pre>/);
});

test("the mermaid vendor is lazy: meta-stamped URI, no eager script tag, pinned identity", () => {
  const chatHtml = read("src", "chatHtml.ts");
  // The host stamps the vendored bundle URI into a head meta tag for the webview's lazy loader.
  assert.match(chatHtml, /<meta id="kaizenMermaidVendor" content="\$\{escapeAttribute\(mermaidUri\.toString\(\)\)\}" \/>/);
  assert.match(chatHtml, /"media", "vendor", "mermaid\.min\.js"/);
  // Exactly one eager vendor script exists (markdown-it); mermaid must never load on every panel open.
  assert.doesNotMatch(chatHtml, /<script src="\$\{mermaidUri\}"/, "mermaid must lazy-load, never ship as an eager script tag");
  assert.ok(chatHtml.includes(PINNED_MERMAID_SHA256), "chatHtml.ts must record the vendored mermaid sha256");
  // The on-disk vendor bytes match the recorded identity, so a silent vendor swap fails this lane.
  const digest = crypto.createHash("sha256").update(fs.readFileSync(path.join(root, "media", "vendor", "mermaid.min.js"))).digest("hex");
  assert.equal(digest, PINNED_MERMAID_SHA256, "media/vendor/mermaid.min.js does not match the pinned sha256");
  // The vendor exposes a classic-script global (IIFE tail), which is what the lazy loader probes for.
  const tail = read("media", "vendor", "mermaid.min.js").slice(-200);
  assert.match(tail, /globalThis\["mermaid"\]/);
});

test("mermaidDiagrams upgrades placeholders lazily and strictly, and fails closed per diagram", () => {
  const source = read("src", "webview", "mermaidDiagrams.ts");
  // Lazy: the loader reads the meta-stamped URI and injects a script element; no eager module import exists.
  assert.match(source, /document\.getElementById\("kaizenMermaidVendor"\)\?\.getAttribute\("content"\)/);
  assert.match(source, /document\.createElement\("script"\)/);
  assert.doesNotMatch(source, /import .*mermaid\.min/, "the vendor bundle loads by script element, never by module import");
  // Strict sanitization and explicit run control; theme follows the active editor theme per upgrade pass.
  assert.match(source, /securityLevel: "strict"/);
  assert.match(source, /startOnLoad: false/);
  assert.match(source, /vscode-dark/);
  // Placeholders that left the DOM mid-flight are skipped; a failed diagram keeps its source behind the notice.
  assert.match(source, /pre\.md-mermaid/);
  assert.match(source, /if \(!placeholder\.isConnected\) continue;/);
  assert.match(source, /uiText\.fileViewer\.mermaidFailed/);
  assert.match(read("src", "webview", "uiText.ts"), /mermaidFailed: "Mermaid diagram failed to render; showing source\."/);
  // The Markdown view hands each rendered body to the upgrader right after injection.
  const viewer = read("src", "webview", "fileViewer.ts");
  assert.match(viewer, /import \{ renderMermaidDiagrams \} from "\.\/mermaidDiagrams\.js"/);
  assert.match(viewer, /rendered\.innerHTML = html;[\s\S]{0,300}void renderMermaidDiagrams\(rendered\);/);
});

test("packaging ships the mermaid vendor and diagram module; the stylesheet bounds diagram width", () => {
  const build = read("build_vsix.py");
  assert.match(build, /extension\/media\/vendor\/mermaid\.min\.js/);
  assert.match(build, /"mermaidDiagrams\.js"/);
  assert.match(readChatCss(), /\.md-mermaid-diagram svg \{\s*max-width: 100%;/);
  const runner = read("..", "tests", "extension", "run-tests.mjs");
  assert.match(runner, /entry\.name\.endsWith\("\.test\.ts"\)/);
  assert.match(runner, /discoverTestSources\(TEST_ROOT\)/);
});
