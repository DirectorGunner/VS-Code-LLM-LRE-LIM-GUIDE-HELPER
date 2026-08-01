import assert from "node:assert/strict";
import { test } from "node:test";
import * as fs from "node:fs";
import * as path from "node:path";

import { sessionDisplayName, sessionFullName, sessionTreePresentation } from "../../extension/src/state";
import { extensionSource } from "./chatAssetsHelpers";

test("session tree uses title, then summary, then localized fallback and truncates by Unicode code point", () => {
  const longTitle = `${"😀".repeat(47)}xy`;
  const display = sessionDisplayName({ id: "as_1", title: longTitle, summary: "summary" });
  assert.equal(display, `${"😀".repeat(47)}…`);
  assert.equal(Array.from(display).length, 48, "the ellipsis is inside the 48-code-point label limit");
  assert.equal(sessionFullName({ id: "as_1", title: longTitle, summary: "summary" }), longTitle);
  assert.equal(sessionDisplayName({ id: "as_2", title: " ", summary: "Readable summary" }), "Readable summary");
  assert.equal(sessionDisplayName({ id: "as_3", title: null, summary: "" }), "Untitled session");
  assert.equal(sessionDisplayName({ id: "as_4", title: "😀".repeat(48) }), "😀".repeat(48), "an exact-boundary label is unchanged");
});

test("session tree presentation keeps the exact durable ID and full untruncated tooltip name", () => {
  const sessionId = "as_2026072217392-exact-durable-id";
  const fullName = `A human session title ${"x".repeat(200)}`;
  const presentation = sessionTreePresentation(sessionId, { id: sessionId, title: fullName });
  assert.equal(presentation.copyId, sessionId);
  assert.equal(presentation.copyTitle, "Copy Session ID");
  assert.equal(presentation.fullName, fullName);
  assert.equal(presentation.tooltip, `click to copy ID: ${sessionId}\n${fullName}`);
  assert.ok(Array.from(presentation.label).length <= 48);
});

test("session tree click copies the exact durable id and status launcher uses full branding", () => {
  const extensionRoot = process.env.KAIZEN_EXTENSION_ROOT;
  if (!extensionRoot) throw new Error("KAIZEN_EXTENSION_ROOT is required");
  const source = extensionSource();
  const viewsSource = fs.readFileSync(path.join(extensionRoot, "src", "views.ts"), "utf-8");
  assert.match(viewsSource, /const presentation = sessionTreePresentation\(sessionId, session\);[\s\S]*?item\(presentation\.label,/);
  assert.match(viewsSource, /command: \{ command: "kaizen\.copySessionId", title: presentation\.copyTitle, arguments: \[presentation\.copyId\] \}/);
  assert.match(source, /registerCommand\("kaizen\.copySessionId",[\s\S]*?clipboard\.writeText\(sessionId\)/);
  assert.match(source, /chatLauncher\.text = "\$\(comment-discussion\) Agent Kaizen"/);
  assert.match(source, /chatLauncher\.tooltip = "Open Agent Kaizen chat"/);
});
