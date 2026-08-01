/** Chat-asset contract tests: header notification center; run-tests.mjs pins cwd to extension/ before resolving production assets. */
import assert from "node:assert/strict";
import { test } from "node:test";
import * as vm from "node:vm";

import { read, readChatCss, shellRendererSource } from "./chatAssetsHelpers";

test("header notification center replaces full-width status rows without changing Service and Model", () => {
  const html = read("media", "webview", "chat.html");
  const css = readChatCss();
  const main = read("src", "webview", "main.ts");
  const vectorRenderer = read("src", "webview", "vectorWarningRenderer.ts");
  const center = /<details id="notificationCenter"[\s\S]*?<\/details>\s*<details id="overflow"/.exec(html)?.[0] ?? "";
  assert.ok(center, "notification center must be immediately before the existing overflow menu");
  assert.match(center, /<summary id="notificationSummary"[^>]*aria-label="Notifications, no active notifications"[^>]*aria-controls="notificationPanel"[^>]*aria-expanded="false"/);
  assert.match(center, /id="notificationPanel"[^>]*role="region"[^>]*aria-labelledby="notificationHeading"/);
  assert.match(center, /<h2 id="notificationHeading">Notifications<\/h2>/);
  assert.match(center, /id="notificationEmpty"[^>]*>No active notifications\.<\/p>/);
  for (const id of ["lossWarning", "warnings", "codeAuditWarnings", "vectorWarnings", "rootStatus", "runtimeStatus", "banner", "continuationBanner"]) {
    assert.equal((html.match(new RegExp(`id="${id}"`, "g")) ?? []).length, 1, `#${id} remains one renderer-owned node`);
    assert.match(center, new RegExp(`id="${id}"`), `#${id} belongs to the notification popover`);
  }
  assert.match(center, /id="vectorWarnings"[^>]*role="list"/);
  assert.match(center, /id="codeAuditWarnings"[^>]*role="list"/);
  assert.doesNotMatch(center, /id="vectorWarnings"[^>]*aria-live/);
  assert.match(html, /<\/header>\s*<main id="content"/, "no full-width status container remains between header and content");
  assert.match(html, /id="notificationAnnouncement"[^>]*role="status"[^>]*aria-live="polite"[^>]*aria-atomic="true"/);
  assert.match(css, /\.notification-panel\s*\{[^}]*position:\s*absolute/);
  // UIX-009/017: the strip is the sole turn-progress surface; render() observes the live turn event, folds
  // the status ring, and renders the strip (no separate renderTurnActivity call) before the notification refresh.
  assert.doesNotMatch(main, /renderTurnActivity/, "the separate turn-activity render path is removed");
  assert.match(main, /observeLiveTurnEvent\(next\);[\s\S]*?renderStatusStrip\(next\);\s*notificationCenter\.refresh\(\)/);
  assert.match(main, /shellRenderer\.renderLossWarning\(\);\s*notificationCenter\.refresh\(\)/);
  assert.match(main, /warningGroups:\s*\[warnings, codeAuditWarnings, vectorWarnings\]/);
  assert.match(main, /notifications:\s*\[lossWarning, rootStatus, runtimeStatus, banner, continuationBanner\]/);
  assert.match(main, /renderVectorDataWarnings\(vectorWarnings, next\.vectorDataWarnings\)/);
  assert.match(
    main,
    /renderCodeAuditWarnings\(codeAuditWarnings, next\.codeAuditStatus, post, uiText\.codeAudit\)/,
  );
  assert.match(vectorRenderer, /row\.textContent = warningText\(warning\)/);
  assert.match(vectorRenderer, /row\.setAttribute\("role", "listitem"\)/);
  assert.doesNotMatch(vectorRenderer, /role",\s*warning\.state|role",\s*"alert"|role",\s*"status"/);
  assert.doesNotMatch(vectorRenderer, /innerHTML|insertAdjacentHTML|outerHTML/);
  assert.match(html, /<select id="provider"[^>]*aria-label="Service"[^>]*><\/select>[\s\S]*?<select id="model"[^>]*aria-label="Model"[^>]*><\/select>/);
});

test("notification badge counts warning children once, exposes zero state, and keeps peer menus exclusive", () => {
  class FakeElement {
    readonly children: FakeElement[] = [];
    readonly dataset: Record<string, string> = {};
    readonly attributes: Record<string, string> = {};
    readonly listeners = new Map<string, Array<() => void>>();
    private content = "";
    textWrites = 0;
    hidden = false;
    open = false;
    get textContent(): string { return this.content; }
    set textContent(value: string) { this.content = value; this.textWrites += 1; }
    addEventListener(name: string, listener: () => void): void {
      this.listeners.set(name, [...(this.listeners.get(name) ?? []), listener]);
    }
    setAttribute(name: string, value: string): void { this.attributes[name] = value; }
    fire(name: string): void { for (const listener of this.listeners.get(name) ?? []) listener(); }
  }
  const compiled = read("out", "webview", "notificationCenter.js").replace(/^export /gm, "") + "\nglobalThis.NotificationCenterForTest = NotificationCenter;\n";
  const sandbox: Record<string, unknown> = {};
  vm.runInNewContext(compiled, sandbox, { filename: "out/webview/notificationCenter.js" });
  const NotificationCenterForTest = sandbox.NotificationCenterForTest as new (elements: unknown) => { refresh(): number };
  const details = new FakeElement();
  const summary = new FakeElement();
  const badge = new FakeElement();
  const panel = new FakeElement();
  const empty = new FakeElement();
  const announcement = new FakeElement();
  const warnings = new FakeElement();
  const vectorWarnings = new FakeElement();
  const rootStatus = new FakeElement();
  const runtimeStatus = new FakeElement();
  const banner = new FakeElement();
  const continuationBanner = new FakeElement();
  const lossWarning = new FakeElement();
  const overflow = new FakeElement();
  for (const node of [runtimeStatus, banner, continuationBanner, lossWarning]) node.hidden = true;
  const renderer = new NotificationCenterForTest({ details, summary, badge, panel, empty, announcement, warningGroups: [warnings, vectorWarnings], notifications: [lossWarning, rootStatus, runtimeStatus, banner, continuationBanner], overflow });
  assert.equal(renderer.refresh(), 0);
  assert.equal(badge.hidden, true);
  assert.equal(empty.hidden, false);
  assert.equal(summary.attributes["aria-label"], "Notifications, no active notifications");
  assert.equal(announcement.textContent, "No active notifications.");
  const initialAnnouncements = announcement.textWrites;
  renderer.refresh();
  assert.equal(announcement.textWrites, initialAnnouncements, "an unchanged zero-problem signature is not re-announced");

  rootStatus.textContent = "Connected daemon transport.";
  rootStatus.dataset.state = "ready";
  runtimeStatus.hidden = false;
  runtimeStatus.textContent = "Claude subscription runtime ready.";
  runtimeStatus.dataset.state = "ready";
  assert.equal(renderer.refresh(), 0, "healthy root and runtime status remain accessible without incrementing the alert badge");
  assert.equal(announcement.textWrites, initialAnnouncements, "ready-only status changes do not change the active-problem signature");
  rootStatus.dataset.state = "unavailable";
  rootStatus.textContent = "Stopped daemon transport.";
  banner.hidden = false;
  banner.textContent = "Session index unavailable.";
  const warningA = new FakeElement();
  warningA.textContent = "First warning";
  const warningB = new FakeElement();
  warningB.textContent = "Second warning";
  warnings.textContent = "First warning Second warning";
  warnings.children.push(warningA, warningB);
  assert.equal(renderer.refresh(), 4, "daemon transport, action banner, and two warning children are four surfaced problems without counting their containers");
  assert.equal(badge.textContent, "4");
  assert.equal(badge.hidden, false);
  assert.equal(empty.hidden, true);
  assert.equal(panel.dataset.notificationCount, "4");
  assert.equal(summary.attributes["aria-label"], "Notifications, 4 active");
  assert.equal(announcement.textContent, "4 active notifications.");
  const vectorWarning = new FakeElement();
  vectorWarning.textContent = "Vector capacity approval required";
  vectorWarnings.children.push(vectorWarning);
  assert.equal(renderer.refresh(), 5, "the dedicated vector warning group contributes one notification per visible child");
  vectorWarning.hidden = true;
  assert.equal(renderer.refresh(), 4);
  const fourProblemAnnouncements = announcement.textWrites;
  renderer.refresh();
  assert.equal(announcement.textWrites, fourProblemAnnouncements, "an unchanged active-problem signature is not re-announced");
  warningA.textContent = "Replacement warning";
  renderer.refresh();
  assert.equal(announcement.textWrites, fourProblemAnnouncements + 1, "a changed problem at the same count refreshes count-only announcement copy");
  assert.equal(announcement.textContent, "4 active notifications.");

  warningB.hidden = true;
  assert.equal(renderer.refresh(), 3);
  warningA.hidden = true;
  assert.equal(renderer.refresh(), 2, "an all-hidden child list does not fall back to the warnings container text");
  overflow.open = true;
  details.open = true;
  details.fire("toggle");
  assert.equal(overflow.open, false);
  assert.equal(summary.attributes["aria-expanded"], "true");
  details.open = true;
  overflow.open = true;
  overflow.fire("toggle");
  assert.equal(details.open, false);
});

test("notification relocation preserves engine and master-project recovery actions", () => {
  const renderer = shellRendererSource();
  const center = read("src", "webview", "notificationCenter.ts");
  assert.match(renderer, /DAEMON_UNREACHABLE[^\n]*actionButton\("Retry engine"[^\n]*type: "discoverEngine"/);
  assert.match(renderer, /KAIZEN_ROOT_UNAVAILABLE[^\n]*actionButton\("Select Master Project"[^\n]*type: "selectMasterProject"/);
  assert.doesNotMatch(renderer, /type: "startDaemon"|type: "stopDaemon"/, "the chat webview no longer posts daemon lifecycle messages");
  assert.doesNotMatch(center, /replaceChildren|removeChild|\.remove\(/, "notification controller must not replace renderer-owned action nodes");
});
