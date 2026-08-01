/** Chat-asset contract tests: status strip and text packs; run-tests.mjs pins cwd to extension/ before resolving production assets. */
import assert from "node:assert/strict";
import { test } from "node:test";
import * as vm from "node:vm";

import { read, readChatCss, sandboxableMain, shellRendererSource, webviewSource } from "./chatAssetsHelpers";

test("UIX-009/017/018: the live status strip carries elapsed and the icon-only Stop and precedes the prompt", () => {
  const html = read("media", "webview", "chat.html");
  const css = readChatCss();
  // The strip is the first child of the composer footer, immediately above the prompt.
  const composer = /<footer id="composer"[\s\S]*?<\/footer>/.exec(html)?.[0] ?? "";
  assert.ok(composer, "missing composer footer");
  const strip = /<div id="statusStrip"[\s\S]*?<\/div>/.exec(composer)?.[0] ?? "";
  assert.ok(strip, "missing live status strip");
  // The strip precedes the prompt (UIX-017 placement); there is no separate turn-activity row anymore.
  assert.match(html, /id="statusStrip"[\s\S]*id="prompt"/);
  assert.doesNotMatch(html, /id="turnActivity"/);
  // Polite live region for the text.
  assert.match(strip, /id="statusStripText"[^>]*role="status"[^>]*aria-live="polite"[^>]*aria-atomic="true"/);
  assert.match(strip, /id="statusStripText"[^>]*>Checking daemon status&#8230;<\/span>/, "the status row is populated before the first snapshot");
  // UIX-009: elapsed renders in the strip, between the text and the Stop icon.
  assert.match(strip, /id="statusStripText"[\s\S]*id="statusStripElapsed"[^>]*aria-hidden="true"[\s\S]*<button id="turnStop"/);
  assert.match(css, /\.status-strip-elapsed\s*\{[^}]*font-variant-numeric:\s*tabular-nums/);
  // UIX-018: Stop is icon-only (■), at the strip's right end, with a specific title/aria and the disabled default (UIX-014/079).
  assert.match(strip, /id="statusStripText"[\s\S]*<button id="turnStop"[^>]*class="icon-button status-strip-stop danger"[^>]*disabled[^>]*>&#9632;<\/button>/);
  const stop = /<button id="turnStop"[^>]*>/.exec(strip)?.[0] ?? "";
  assert.match(stop, /title="Stop the Kaizen engine"/);
  assert.match(stop, /aria-label="Stop the Kaizen engine"/);
  // Exactly one Stop, and it never enters either composer-control row.
  assert.equal((html.match(/id="turnStop"/g) ?? []).length, 1, "exactly one running-turn Stop action");
  const controls = /<div class="composer-controls">[\s\S]*?<\/div>\s*<\/footer>/.exec(composer)?.[0] ?? "";
  assert.ok(controls, "missing two-row composer controls");
  assert.doesNotMatch(controls, /id="turnStop"/, "Stop stays in the status strip");
  assert.match(controls, /id="effortPicker"[\s\S]*id="fileSelection"[\s\S]*id="permissionPicker"[\s\S]*<button id="send"/, "Files follows Effort; Permissions and Send stay in row two");
  assert.match(css, /\.status-strip\s*\{[^}]*display:\s*flex/);
  assert.match(css, /\.status-strip-stop\s*\{/);
  assert.match(css, /\.danger\s*\{[^}]*border-color:\s*var\(--vscode-inputValidation-errorBorder/, "an armed Stop retains the danger border");
  assert.match(css, /\.status-strip-stop:disabled\s*\{[^}]*border-color:\s*transparent/, "an unarmed daemon Stop has no red border");
  // The icon-only Stop keeps its glyph static; state/reason ride title/aria only, never the textContent.
  const shell = shellRendererSource();
  const main = webviewSource();
  assert.match(shell, /turnStop\.title = !next\.turnStop\.enabled\s*\?\s*uiText\.turnStop\.disabled/);
  assert.doesNotMatch(shell, /turnStop\.textContent =/);
  assert.doesNotMatch(main, /statusStrip\.hidden\s*=\s*true/, "no render path may remove the persistent status row");
});

test("UIX-009/017: the strip folds live turn events over stale steps, shows terminal labels, and carries elapsed", () => {
  class FakeElement {
    readonly dataset: Record<string, string> = {};
    className = "";
    textContent = "";
    title = "";
    value = "";
    hidden = false;
    disabled = false;
    open = false;
    scrollHeight = 0;
    scrollTop = 0;
    clientHeight = 0;
    append(): void {}
    replaceChildren(): void {}
    addEventListener(): void {}
    setAttribute(): void {}
    removeAttribute(): void {}
    remove(): void {}
    focus(): void {}
    querySelector(): null { return null; }
    closest(): null { return null; }
  }
  const elements = new Map<string, FakeElement>();
  const document = {
    activeElement: null,
    createElement: () => new FakeElement(),
    getElementById: (id: string) => {
      const element = elements.get(id) ?? new FakeElement();
      elements.set(id, element);
      return element;
    },
  };
  const compiledMain = read("out", "webview", "main.js");
  const source = sandboxableMain(compiledMain).concat(
    "\nglobalThis.renderForTest = render;\nglobalThis.ingestStatusFeedForTest = ingestStatusFeed;\n",
  );
  const sandbox: Record<string, unknown> = {
    acquireVsCodeApi: () => ({ postMessage: () => undefined, setState: () => undefined }),
    clearTimeout,
    document,
    queueMicrotask,
    setTimeout,
    window: { addEventListener: () => undefined, clearTimeout, queueMicrotask, setInterval: () => 0, setTimeout },
    navigator: { clipboard: { writeText: () => Promise.resolve() } },
  };
  vm.runInNewContext(source, sandbox, { filename: "out/webview/main.js" });
  const render = sandbox.renderForTest as (snapshot: Record<string, unknown>) => void;
  const ingestStatusFeed = sandbox.ingestStatusFeedForTest as (steps: unknown[], reset: boolean) => void;
  const stripText = elements.get("statusStripText")!;
  const stripElapsed = elements.get("statusStripElapsed")!;
  const strip = elements.get("statusStrip")!;

  const baseSnapshot = (over: Record<string, unknown>): Record<string, unknown> => ({
    root: {}, connection: { state: "connected", changedAt: 1 }, capabilities: [], view: { screen: "chat" }, selectedEngine: "local_llm",
    selectedProfile: {}, selectorsLocked: false, conversation: null, conversations: [], transcript: [],
    timeline: [], cards: [], approvals: [], followUpQueue: { items: [], paused: false }, observedSessions: [],
    history: { entries: [], truncated: false }, workflows: { available: false, refreshing: false, routes: {}, items: [] },
    auditOutput: { available: false, enabled: false, items: [], revisionItems: [], pendingGates: [] },
    contextChips: [], imageChips: [], turnStop: { state: "idle", enabled: true }, pendingPrompt: false,
    ...over,
  });

  const running = { sessionId: "s", agentRunId: "r", engine: "local_llm", controller: "driven", state: "running", readOnly: false };

  // 0) The row never goes blank: current daemon truth remains visible and Stop remains grey when off.
  ingestStatusFeed([], true);
  render(baseSnapshot({ connection: { state: "stopped", changedAt: 2 }, turnStop: { state: "idle", enabled: false } }));
  assert.equal(stripText.textContent, "Daemon off.");
  assert.equal(strip.hidden, false);
  assert.equal(elements.get("turnStop")?.disabled, true);
  render(baseSnapshot({ connection: { state: "connected", changedAt: 3 } }));
  assert.equal(stripText.textContent, "Daemon running.");

  // 1) A driven turn sits on backend-dispatch (Request sent to the model.) after the deterministic step folds.
  ingestStatusFeed([{ seq: 1, scope: "turn:r", stage: "backend-dispatch", state: "finish", code: "OK" }], false);
  render(baseSnapshot({ conversation: { ...running } }));
  assert.equal(stripText.textContent, "Request sent to the model.", "the folded backend-dispatch step shows first");
  assert.equal(strip.hidden, false);

  // 2) A streaming delta arriving AFTER backend-dispatch REPLACES the strip line (event-over-step freshness);
  //    the strip must never sit frozen on backend-dispatch once a newer signal exists (UIX-017).
  render(baseSnapshot({ conversation: { ...running }, streamingBubble: { turnId: "t", text: "Hello there" } }));
  assert.equal(stripText.textContent, "Model responding… (11 chars)", "the delta replaces the stale backend-dispatch line");
  // Elapsed renders in the strip while the turn is active (UIX-009).
  assert.match(stripElapsed.textContent, /^Elapsed \d+s$/, "elapsed renders in the strip during a live turn");

  // 3) Terminal success shows a terminal label and clears elapsed (no active turn).
  render(baseSnapshot({ conversation: { ...running, state: "terminal", terminalState: "success", readOnly: true } }));
  assert.equal(stripText.textContent, "Model reply received.", "finalization shows a terminal label");
  assert.equal(stripElapsed.textContent, "", "elapsed clears when the turn is no longer active");

  // 4) A newer Fleet/runtime transition replaces stale turn history while idle, but never an active turn.
  const runtimeChangedAt = Date.now() + 1_000;
  render(baseSnapshot({ localRuntimeActivity: { platform: "ollama", state: "starting", changedAt: runtimeChangedAt } }));
  assert.equal(stripText.textContent, "Starting Ollama runtime…", "Fleet/runtime activity lands in Chat immediately");
  render(baseSnapshot({
    conversation: { ...running },
    localRuntimeActivity: { platform: "ollama", state: "stopping", changedAt: runtimeChangedAt + 1 },
  }));
  assert.equal(stripText.textContent, "Request sent to the model.", "active turn activity outranks runtime activity");
});

test("UIX-017: status-strip steps render through the text map with a verbatim fallback for unmapped ids", () => {
  const text = read("src", "webview", "uiText.ts");
  const main = webviewSource();
  // A representative mapped step from the diagnosis: capability-refresh.ollama start.
  assert.match(text, /"capability-refresh\.ollama": \{ start: "Probing Ollama models…"/);
  // The turn scope collapses to `turn`, and the mapper falls back to the verbatim `scope stage code` string.
  assert.match(text, /scope\.startsWith\("turn:"\) \? "turn" : scope/);
  assert.match(text, /return `\$\{scope\} \$\{stage\} \$\{code\}`\.trim\(\)/);
  // main.ts folds both the snapshot ring and the incremental broadcast, deduped by seq and bounded.
  assert.match(main, /const STATUS_STRIP_LIMIT = 200/);
  assert.match(main, /message\.type === "statusFeed"\)\s*\{\s*ingestStatusFeed\(message\.steps, message\.reset === true\)/);
  assert.match(main, /if \(next\.statusFeed && next\.statusFeed\.length > 0\) ingestStatusFeed\(next\.statusFeed, false\)/);
  // The strip renders the selector-chosen line and maps ring steps through the text map for its title/aria.
  assert.match(main, /statusStripText\.textContent = line;/);
  assert.match(main, /const stepLine = \(step: StatusFeedStep\): string => uiText\.statusStrip\.step\(/);

  // Exercise the mapper directly: mapped start/finish, unmapped verbatim fallback, and turn-scope collapse.
  const compiled = read("out", "webview", "uiText.js").replace(/^export /gm, "") + "\nglobalThis.uiTextForTest = uiText;\n";
  const sandbox: Record<string, unknown> = {};
  vm.runInNewContext(compiled, sandbox, { filename: "out/webview/uiText.js" });
  const ui = sandbox.uiTextForTest as {
    statusStrip: {
      daemon(state: "stopped" | "starting" | "connected" | "unavailable"): string;
      runtime(platform: "ollama" | "llama.cpp", state: "starting" | "stopped"): string;
      step(scope: string, stage: string, state: "start" | "finish", code: string): string;
    };
  };
  assert.equal(ui.statusStrip.daemon("stopped"), "Daemon off.");
  assert.equal(ui.statusStrip.daemon("connected"), "Daemon running.");
  assert.equal(ui.statusStrip.daemon("unavailable"), "Daemon unavailable.");
  assert.equal(ui.statusStrip.runtime("ollama", "starting"), "Starting Ollama runtime…");
  assert.equal(ui.statusStrip.runtime("llama.cpp", "stopped"), "llama.cpp runtime stopped.");
  assert.equal(ui.statusStrip.step("capability-refresh", "ollama", "start", "IN_PROGRESS"), "Probing Ollama models…");
  assert.equal(ui.statusStrip.step("capability-refresh", "ollama", "finish", "OK"), "Ollama models probed.");
  assert.equal(ui.statusStrip.step("turn:run-1", "backend-dispatch", "start", "IN_PROGRESS"), "Sending the request to the model…");
  // Unmapped id falls back to the verbatim identifier string, never blank prose.
  assert.equal(ui.statusStrip.step("mystery-scope", "mystery-stage", "finish", "MYSTERY_CODE"), "mystery-scope mystery-stage MYSTERY_CODE");
});

test("UIX-019/020: resolveTextPack falls back to English for unknown packs, and the cap notice renders the applied limit", () => {
  const src = read("src", "webview", "uiText.ts");
  // The language-pack registry keys English by the built-in default and resolves unknown ids back to it.
  assert.match(src, /export const DEFAULT_LANGUAGE = "en"/);
  assert.match(src, /const WEBVIEW_PACKS: Readonly<Record<string, WebviewTextMap>> = \{\s*\[DEFAULT_LANGUAGE\]: uiText,/);
  assert.match(src, /return \(language && WEBVIEW_PACKS\[language\]\) \|\| WEBVIEW_PACKS\[DEFAULT_LANGUAGE\]/);

  const compiled = read("out", "webview", "uiText.js").replace(/^export /gm, "")
    + "\nglobalThis.resolveTextPackForTest = resolveTextPack;\nglobalThis.uiTextForTest = uiText;\n";
  const sandbox: Record<string, unknown> = {};
  vm.runInNewContext(compiled, sandbox, { filename: "out/webview/uiText.js" });
  const resolveTextPack = sandbox.resolveTextPackForTest as (language: string | undefined) => typeof sandbox.uiTextForTest;
  const en = sandbox.uiTextForTest;
  assert.equal(resolveTextPack("en"), en, "the built-in English pack resolves for the default id");
  assert.equal(resolveTextPack("xx-unknown"), en, "an unknown language id falls back to English");
  assert.equal(resolveTextPack(undefined), en, "an absent language id falls back to English");

  // UIX-020: the cap notice keeps the owner's base string and appends the applied numbers + scope on request.
  const pack = resolveTextPack("en") as { fileSelection: { capNotice: (applied?: { maxFiles: number; maxTotalKib: number; scope: string }) => string } };
  assert.equal(pack.fileSelection.capNotice(), "Max files selected for selected model", "no resolved limit => the owner's base wording");
  assert.equal(pack.fileSelection.capNotice({ maxFiles: 3, maxTotalKib: 256, scope: "claude/sonnet" }), "Max files selected for selected model (3 files / 256 KB for claude/sonnet)");
});

test("UIX-019: the host text pack registry resolves English and falls back for unknown packs", () => {
  const src = read("src", "uiText.ts");
  assert.match(src, /export const DEFAULT_LANGUAGE = "en"/);
  assert.match(src, /const HOST_PACKS: Readonly<Record<string, HostTextMap>> = \{\s*\[DEFAULT_LANGUAGE\]: UI_TEXT,/);
  assert.match(src, /return \(language && HOST_PACKS\[language\]\) \|\| HOST_PACKS\[DEFAULT_LANGUAGE\]/);

  // The host tsconfig preserves the src layout and emits CommonJS; run it with its own exports (no imports).
  const compiled = read("out", "src", "uiText.js");
  const moduleExports: Record<string, unknown> = {};
  const sandbox: Record<string, unknown> = { exports: moduleExports, module: { exports: moduleExports } };
  vm.runInNewContext(compiled, sandbox, { filename: "out/uiText.js" });
  const resolveHostTextPack = moduleExports.resolveHostTextPack as (language: string | undefined) => unknown;
  const en = moduleExports.UI_TEXT;
  assert.equal(resolveHostTextPack("en"), en, "the built-in English host pack resolves for the default id");
  assert.equal(resolveHostTextPack("xx-unknown"), en, "an unknown host language id falls back to English");
  assert.equal(resolveHostTextPack(undefined), en, "an absent host language id falls back to English");
});
