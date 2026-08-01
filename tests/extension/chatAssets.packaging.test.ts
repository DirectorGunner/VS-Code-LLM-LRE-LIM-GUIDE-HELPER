/** Chat-asset contract tests: CSP, vendored bundles, layout, and the test command; run-tests.mjs pins cwd to extension/ before resolving production assets. */
import assert from "node:assert/strict";
import * as crypto from "node:crypto";
import * as fs from "node:fs";
import * as path from "node:path";
import { test } from "node:test";
import * as vm from "node:vm";

import { read, readChatCss, repoRoot, root, webviewSource } from "./chatAssetsHelpers";

test("CSP and assets use local roots, nonce ESM, explicit .js import, and no data image source", () => {
  const html = read("src", "chatHtml.ts");
  const renderer = read("src", "chatRenderer.ts");
  const main = webviewSource();
  assert.match(html, /default-src 'none'/);
  assert.match(html, /style-src \$\{webview\.cspSource\} 'unsafe-inline'/);
  // UIX-077 (amended): 'self' keeps sandboxed srcdoc reply previews; http://127.0.0.1:* lets the file viewer
  // frame the saved file from the loopback preview origin. The former cspSource frame-src grant is dropped.
  assert.match(html, /frame-src 'self' http:\/\/127\.0\.0\.1:\*/);
  assert.doesNotMatch(html, /frame-src[^`\n]*cspSource/);
  assert.match(html, /script-src 'nonce-\$\{nonce\}' \$\{webview\.cspSource\}/);
  assert.match(html, /<script type="module" nonce="\$\{nonce\}" src="\$\{scriptUri\}">/);
  // UIX-078: the bundled markdown-it UMD is a classic cspSource-hosted script loaded before main.js, with its sha256 recorded beside it.
  assert.match(html, /<script src="\$\{markdownItUri\}"><\/script>/);
  assert.match(html, /media", "vendor", "markdown-it\.min\.js"/);
  assert.match(html, /sha256 70fe17bd06c7fa819f03a1ed10957904318103624198845dc893b309bf495e28/);
  assert.match(html, /media", "kaizen\.svg"/);
  // UIX-078: https: covers absolute images the file-viewer Markdown renderer allows; http://127.0.0.1:* covers
  // loopback-relative images; data: stays denied.
  assert.match(html, /img-src \$\{webview\.cspSource\} https: http:\/\/127\.0\.0\.1:\*/);
  assert.doesNotMatch(html, /img-src[^`\n]*data:/);
  assert.match(renderer, /joinPath\(extensionUri, "media"\)/);
  assert.match(renderer, /joinPath\(extensionUri, "out", "webview"\)/);
  assert.match(main, /from "\.\/safeMarkdown\.js"/);
});

test("the vendored markdown-it bundle matches its recorded sha256 and is packaged (UIX-078)", () => {
  const bundle = fs.readFileSync(path.join(root, "media", "vendor", "markdown-it.min.js"));
  const recorded = "70fe17bd06c7fa819f03a1ed10957904318103624198845dc893b309bf495e28";
  const actual = crypto.createHash("sha256").update(bundle).digest("hex");
  assert.equal(actual, recorded, "vendored markdown-it.min.js must match the sha256 recorded in chatHtml.ts and build_vsix.py");
  // The recorded hash is pinned in the CSP generator and the packager so drift fails a test, not silently ships.
  assert.match(read("src", "chatHtml.ts"), new RegExp(`sha256 ${recorded}`));
  const build = fs.readFileSync(path.join(root, "build_vsix.py"), "utf-8");
  assert.match(build, /extension\/media\/vendor\/markdown-it\.min\.js/, "the vendor bundle must be in the VSIX allowlist");
  assert.match(build, /"previewServer\.js"/, "the compiled preview server must be in the VSIX allowlist");
  assert.match(build, /"fileMarkdown\.js"/, "the compiled Markdown adapter must be in the VSIX allowlist");
  assert.match(build, /"composerControlChart\.js"/, "the host-owned composer chart must be in the VSIX allowlist");
  assert.match(build, /"composerProfileStoreClient\.js"/, "the encrypted Profile store client must be in the VSIX allowlist");
  assert.match(build, /"composerProfileTransfer\.js"/, "the native Profile transfer workflow must be in the VSIX allowlist");
  const transfer = read("src", "composerProfileTransfer.ts");
  assert.match(transfer, /label: "Import Profiles\.\.\."[\s\S]*label: "Export Profiles\.\.\."/, "one Profile action must open a separate native transfer chooser");
  assert.match(transfer, /showOpenDialog[\s\S]*showInputBox[\s\S]*password: true/, "import must use native file and masked passphrase prompts");
  assert.match(transfer, /Use imported:[\s\S]*Keep workspace:[\s\S]*recencyDescription/, "every conflict must present imported and workspace records with recency data");
  // package.json pins the exact devDependency version so the vendored bundle is reproducible.
  const pkg = JSON.parse(read("package.json")) as { devDependencies: Record<string, string> };
  assert.equal(pkg.devDependencies["markdown-it"], "14.3.0");
  assert.equal(pkg.devDependencies["@types/markdown-it"], "14.1.2");
});

test("the file-viewer Markdown adapter is escape-first, GFM-capable, and confines image src (UIX-078)", () => {
  const adapter = read("out", "webview", "fileMarkdown.js");
  const source = adapter.replace(/^export /gm, "") +
    "\nglobalThis.renderFileMarkdownForTest = renderFileMarkdown;\n";
  // Load the real vendored markdown-it into a sandbox so the adapter renders through the actual bundle.
  const vendor = fs.readFileSync(path.join(root, "media", "vendor", "markdown-it.min.js"), "utf-8");
  const sandbox: Record<string, unknown> = { URL };
  sandbox.globalThis = sandbox;
  sandbox.self = sandbox;
  vm.runInNewContext(vendor, sandbox, { filename: "media/vendor/markdown-it.min.js" });
  vm.runInNewContext(source, sandbox, { filename: "fileMarkdown.js" });
  const render = sandbox.renderFileMarkdownForTest as (text: string, options?: { imageBaseUri?: string }) => string | undefined;
  const base = "http://127.0.0.1:5000/token/docs/";

  // Escape-first: raw HTML in the file is escaped, never injected (html:false).
  const injected = render("<script>alert(1)</script>\n\nplain", {});
  assert.ok(injected !== undefined);
  assert.doesNotMatch(injected!, /<script>/);
  assert.match(injected!, /&lt;script&gt;/);

  // GFM headings, nested lists, tables, strikethrough, fenced code with a language label, and autolinks.
  const gfm = render("# H1\n\n## H2\n\n- a\n  - b\n\n| x | y |\n| - | - |\n| 1 | 2 |\n\n~~gone~~\n\n```ts\nconst n = 1;\n```\n\nhttps://example.test/x", {});
  assert.match(gfm!, /<h1>H1<\/h1>/);
  assert.match(gfm!, /<h2>H2<\/h2>/);
  assert.match(gfm!, /<ul>[\s\S]*<ul>[\s\S]*<li>b<\/li>/);
  assert.match(gfm!, /<table>[\s\S]*<th>x<\/th>[\s\S]*<td>1<\/td>/);
  assert.match(gfm!, /<s>gone<\/s>/);
  assert.match(gfm!, /<code class="language-ts">/);
  assert.match(gfm!, /<a href="https:\/\/example\.test\/x">/);

  // Task lists render disabled checkboxes.
  const tasks = render("- [ ] todo\n- [x] done", {});
  assert.match(tasks!, /<input type="checkbox" disabled> todo/);
  assert.match(tasks!, /<input type="checkbox" disabled checked> done/);

  // Image src confinement: http(s) and base-relative loopback resources render; data:/absolute are dropped to alt text.
  const httpImg = render("![alt](https://cdn.test/a.png)", { imageBaseUri: base });
  assert.match(httpImg!, /<img src="https:\/\/cdn\.test\/a\.png"[^>]*loading="lazy"[^>]*referrerpolicy="no-referrer"/);
  const relImg = render("![alt](pic.png)", { imageBaseUri: base });
  assert.match(relImg!, /<img src="http:\/\/127\.0\.0\.1:5000\/token\/docs\/pic\.png"/);
  const dataImg = render("![danger](data:image/png;base64,AAAA)", { imageBaseUri: base });
  assert.doesNotMatch(dataImg!, /<img/);
  assert.match(dataImg!, /danger/);
  const escapeImg = render("![up](../secret.png)", { imageBaseUri: base });
  assert.doesNotMatch(escapeImg!, /<img/);

  // Without the vendor bundle present, the adapter returns undefined so the caller falls back to inert source.
  const bare: Record<string, unknown> = { URL };
  bare.globalThis = bare;
  vm.runInNewContext(source, bare, { filename: "fileMarkdown-nobundle.js" });
  const renderBare = bare.renderFileMarkdownForTest as (text: string) => string | undefined;
  assert.equal(renderBare("# x"), undefined);
});

test("layout uses VS Code theme tokens and a full-height transcript", () => {
  const css = readChatCss();
  assert.match(css, /height:\s*100vh/);
  assert.match(css, /\.content[\s\S]*?flex:\s*1/);
  assert.match(css, /\.transcript[\s\S]*?overflow-y:\s*auto/);
  assert.match(css, /var\(--vscode-/);
  assert.doesNotMatch(css, /:\s*#(?:[0-9a-f]{3}|[0-9a-f]{4}|[0-9a-f]{6}|[0-9a-f]{8})\b|\brgba?\(/i);
  assert.doesNotMatch(css, /body\[data-surface="sidebar"\]/);
});

test("test command compiles both TS targets and enumerates U1 through U4 suites", () => {
  const pkg = JSON.parse(read("package.json")) as { scripts: { test: string } };
  const runner = fs.readFileSync(path.join(repoRoot, "tests", "extension", "run-tests.mjs"), "utf-8");
  assert.equal(pkg.scripts.test, "node ../tests/extension/run-tests.mjs");
  assert.match(runner, /path\.join\(EXTENSION_ROOT, "tsconfig\.json"\)/);
  assert.match(runner, /path\.join\(EXTENSION_ROOT, "src", "webview"\)/);
  assert.match(runner, /path\.join\(TEST_ROOT, "tsconfig\.json"\)/);
  assert.match(runner, /"--outDir", compiledRoot/);
  assert.match(runner, /followUpQueue\.test\.js/);
  assert.match(runner, /safeMarkdown\.test\.js/);
  assert.match(runner, /sessionIndex\.test\.js/);
  assert.match(runner, /panelState\.test\.js/);
  assert.match(runner, /chatPanelManager\.test\.js/);
  assert.match(runner, /historyModel\.test\.js/);
  assert.match(runner, /mentionIndex\.test\.js/);
  assert.match(runner, /contextStager\.test\.js/);
  assert.match(runner, /imageStager\.test\.js/);
  assert.match(runner, /streamReducer\.test\.js/);
  assert.match(runner, /diffModel\.test\.js/);
  assert.match(runner, /tempRoot\.test\.js/);
});
