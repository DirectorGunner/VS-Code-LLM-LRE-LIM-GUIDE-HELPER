import assert from "node:assert/strict";
import { test } from "node:test";

import { escapeHtml, renderSafeMarkdown } from "../../extension/src/webview/safeMarkdown";

test("escape happens before Markdown recognition", () => {
  const rendered = renderSafeMarkdown("<script>alert(1)</script> **safe** <img src=x onerror=boom>");
  assert.match(rendered, /&lt;script&gt;alert\(1\)&lt;\/script&gt;/);
  assert.match(rendered, /<strong>safe<\/strong>/);
  assert.match(rendered, /&lt;img src=x onerror=boom&gt;/);
  assert.doesNotMatch(rendered, /<script\b|<img\b|<[a-z][^>]*\sonerror=/i);
});

test("only http(s) links become anchors and attributes cannot be injected", () => {
  const rendered = renderSafeMarkdown([
    "[safe](https://example.test/a?x=1&y=2)",
    "[js](javascript:alert(1))",
    "[data](data:text/html,boom)",
    "[file](file:///secret)",
    "[relative](/private)",
    "[protocol-relative](//example.test/private)",
    "[quote](https://example.test/&quot;onmouseover=&quot;boom)",
  ].join("\n\n"));
  const anchors = rendered.match(/<a\b/g);
  assert.ok(anchors);
  assert.equal(anchors.length, 2);
  assert.match(rendered, /href="https:\/\/example\.test\/a\?x=1&amp;y=2"/);
  assert.doesNotMatch(rendered, /href="(?:javascript|data|file):/i);
  assert.doesNotMatch(rendered, /\sonmouseover=/i);
  assert.match(rendered, /target="_blank" rel="noopener noreferrer"/);
});

test("the exact supported block and inline subset renders without raw styles or foreign markup", () => {
  const rendered = renderSafeMarkdown([
    "# H1",
    "## H2",
    "### H3",
    "",
    "**bold** *em* ~~gone~~ `inline`",
    "",
    "- one",
    "- two",
    "",
    "1. first",
    "2. second",
    "",
    "> quote",
    "",
    "---",
    "",
    "```ts",
    "const value = '<unsafe>';",
    "```",
  ].join("\n"));
  for (const fragment of ["<h1>", "<h2>", "<h3>", "<strong>", "<em>", "<del>", "<code>", "<ul>", "<ol>", "<blockquote>", "<hr>", "class=\"copy-code\""]) {
    assert.ok(rendered.includes(fragment), `missing ${fragment}`);
  }
  assert.match(rendered, /<div class="code-block"><pre><code data-language="ts">/);
  assert.match(rendered, /&lt;unsafe&gt;/);
  assert.doesNotMatch(rendered, /<style\b|\sstyle=|<script\b/i);
  const allowed = new Set(["a", "blockquote", "br", "button", "code", "del", "div", "em", "h1", "h2", "h3", "hr", "li", "ol", "p", "pre", "strong", "ul"]);
  for (const match of rendered.matchAll(/<\/?([a-z][a-z0-9-]*)\b/gi)) {
    assert.ok(allowed.has(match[1].toLowerCase()), `unexpected tag ${match[1]}`);
  }
});

test("ATX headings render at every level one through six (UIX-078)", () => {
  const rendered = renderSafeMarkdown(["# H1", "## H2", "### H3", "#### H4", "##### H5", "###### H6"].join("\n\n"));
  for (let level = 1; level <= 6; level += 1) {
    assert.ok(rendered.includes(`<h${level}>H${level}</h${level}>`), `missing h${level}`);
  }
});

test("ordered and unordered lists nest by indentation (UIX-078)", () => {
  const rendered = renderSafeMarkdown(["- parent", "  - child", "  - sibling", "    1. deep"].join("\n"));
  assert.match(rendered, /<ul><li>parent<ul><li>child<\/li><li>sibling<ol><li>deep<\/li><\/ol><\/li><\/ul><\/li><\/ul>/);
});

test("GFM task lists render as disabled checkboxes (UIX-078)", () => {
  const rendered = renderSafeMarkdown(["- [ ] todo", "- [x] done"].join("\n"));
  assert.match(rendered, /<li><input type="checkbox" disabled> todo<\/li>/);
  assert.match(rendered, /<li><input type="checkbox" disabled checked> done<\/li>/);
});

test("GFM tables render header, alignment, and body with escaped cells (UIX-078)", () => {
  const rendered = renderSafeMarkdown([
    "| Name | Value |",
    "| :--- | ----: |",
    "| a<b | `code` |",
  ].join("\n"));
  assert.match(rendered, /<table><thead><tr><th style="text-align:left">Name<\/th><th style="text-align:right">Value<\/th><\/tr><\/thead>/);
  assert.match(rendered, /<tbody><tr><td style="text-align:left">a&lt;b<\/td><td style="text-align:right"><code>code<\/code><\/td><\/tr><\/tbody>/);
});

test("bare http(s) URLs autolink but other schemes do not (UIX-078)", () => {
  const rendered = renderSafeMarkdown("see https://example.test/x and ftp://example.test/y and mailto:a@b.test");
  assert.match(rendered, /see <a href="https:\/\/example\.test\/x" target="_blank" rel="noopener noreferrer">https:\/\/example\.test\/x<\/a>/);
  assert.ok(!/<a[^>]*>ftp:/.test(rendered), "non-http schemes never autolink");
  assert.doesNotMatch(rendered, /<a[^>]*mailto:/);
});

test("blockquotes support multi-line content and one nesting level (UIX-078)", () => {
  const rendered = renderSafeMarkdown(["> outer line one", "> outer line two", "> > nested"].join("\n"));
  assert.match(rendered, /<blockquote>outer line one<br>outer line two<blockquote>nested<\/blockquote><\/blockquote>/);
});

test("image syntax links alt text to source in transcripts and never loads bytes (UIX-078)", () => {
  const rendered = renderSafeMarkdown("![diagram](https://example.test/a.png) ![local](img/b.png) ![js](javascript:boom)");
  assert.doesNotMatch(rendered, /<img\b/i, "transcript image gating emits no <img>");
  assert.match(rendered, /<a href="https:\/\/example\.test\/a\.png" target="_blank" rel="noopener noreferrer">diagram<\/a>/);
  assert.ok(rendered.includes("local"), "relative image with no base renders its alt text");
  assert.ok(rendered.includes("js") && !/javascript:/.test(rendered), "unsafe-scheme image collapses to inert alt text");
});

test("the file viewer enables images with http(s) or base-relative sources only (UIX-078)", () => {
  const options = { allowImages: true, imageBaseUri: "https://host.example/vscode-resource/dir" };
  const rendered = renderSafeMarkdown("![remote](https://cdn.test/a.png) ![rel](sub/b.png) ![bad](data:x) ![abs](/etc/p.png)", options);
  assert.match(rendered, /<img src="https:\/\/cdn\.test\/a\.png" alt="remote" loading="lazy" referrerpolicy="no-referrer">/);
  assert.match(rendered, /<img src="https:\/\/host\.example\/vscode-resource\/dir\/sub\/b\.png" alt="rel" loading="lazy" referrerpolicy="no-referrer">/);
  assert.doesNotMatch(rendered, /data:x|\/etc\/p\.png/, "data-URI and absolute-path image sources are rejected");
  assert.ok(rendered.includes("bad") && rendered.includes("abs"), "rejected images fall back to inert alt text");
});

test("fenced and inline code remain escaped literal text", () => {
  const rendered = renderSafeMarkdown("`<b>x</b>`\n\n```html\n</code><script>x</script>\n```");
  assert.doesNotMatch(rendered, /<script\b|<b\b/i);
  assert.match(rendered, /&lt;b&gt;x&lt;\/b&gt;/);
  assert.match(rendered, /&lt;\/code&gt;&lt;script&gt;x&lt;\/script&gt;/);
});

test("underscore emphasis and inline-code sentinels round-trip without exposing private-use input", () => {
  const rendered = renderSafeMarkdown("__bold__ _em_ `\uE000<b>x</b>` \uE001");
  assert.match(rendered, /<strong>bold<\/strong> <em>em<\/em>/);
  assert.match(rendered, /<code>&#57344;&lt;b&gt;x&lt;\/b&gt;<\/code>/);
  assert.match(rendered, /&#57345;/);
  assert.doesNotMatch(rendered, /[\uE000-\uF8FF]|<b>/);
});

test("plain escaping covers all attribute delimiters and private placeholder characters", () => {
  assert.equal(escapeHtml("&<>\"'"), "&amp;&lt;&gt;&quot;&#39;");
  assert.equal(escapeHtml("\uE000"), "&#57344;");
});
