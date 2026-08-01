/** Chat-asset contract tests: runtime status cards and the service-detection welcome. */
import assert from "node:assert/strict";
import { test } from "node:test";
import * as vm from "node:vm";

import { read, readChatCss, sandboxableShellRenderer, shellRendererSource, webviewSource } from "./chatAssetsHelpers";

test("runtime status and process cards expose only sanitized readiness and the application boundary", () => {
  const main = webviewSource();
  const css = readChatCss();
  assert.match(main, /Anthropic-owned Claude application outside Kaizen/);
  assert.match(main, /Claude subscription runtime ready/);
  assert.match(main, /Application-level permission mediation only; no OS containment/);
  for (const label of ["Executable", "Arguments", "Working directory", "Timeout", "Decision", "Exit", "Truncated"]) {
    assert.match(main, new RegExp(`\\["${label}"`));
  }
  assert.match(css, /\.process-grid/);
  assert.match(css, /\.process-boundary/);
  assert.match(main, /typeof card\.process\.truncated === "boolean"/);
  assert.doesNotMatch(main, /card\.process\.truncated === true \? "yes" : "no"/);
  assert.doesNotMatch(main, /credential[_ ]path|account identity|raw[_ ]error/i);
});

test("Claude runtime status prefers fixed capability diagnostics while preserving integrity-ready truth", () => {
  const compiled = sandboxableShellRenderer();
  const collaborators = "const selectedCapability = (snapshot) => snapshot.capabilities.find((entry) => entry.id === snapshot.selectedEngine);\n";
  const source = collaborators + compiled + "\nglobalThis.ShellRendererForTest = ShellRenderer;\n";
  const sandbox: Record<string, unknown> = {};
  vm.runInNewContext(source, sandbox, { filename: "out/webview/shellRenderer.js" });
  const ShellRendererForTest = sandbox.ShellRendererForTest as new (elements: unknown, post: (message: unknown) => void) => { renderRuntimeStatus(snapshot: unknown): void };
  const runtimeStatus = { textContent: "", hidden: true, dataset: {} as Record<string, string> };
  const renderer = new ShellRendererForTest({ runtimeStatus, threadCopy: { addEventListener: () => undefined } }, () => undefined);
  const runtime = { kind: "claude-agent-sdk", version: "0.3.207", status: "ready" };
  const timeoutMessage = "Claude subscription initialization timed out. No prompt was sent. Confirm subscription sign-in and connectivity in an Anthropic-owned Claude application, then Detect Services.";
  const timeout = { selectedEngine: "claude", connection: { state: "connected" }, capabilities: [{ id: "claude", availability: { state: "unavailable", message: timeoutMessage }, runtime }] };
  renderer.renderRuntimeStatus(timeout);
  assert.equal(runtimeStatus.textContent, timeoutMessage);
  assert.equal(runtimeStatus.dataset.state, "unavailable");
  assert.equal(runtimeStatus.hidden, false);
  assert.doesNotMatch(runtimeStatus.textContent, /repair or install/i);

  const authMessage = "Claude subscription authentication is required. Complete sign-in in an Anthropic-owned Claude application, then Detect Services.";
  renderer.renderRuntimeStatus({ ...timeout, capabilities: [{ id: "claude", availability: { state: "auth_required", message: authMessage }, runtime }] });
  assert.equal(runtimeStatus.textContent, authMessage);
  assert.equal(runtimeStatus.dataset.state, "auth_required");

  renderer.renderRuntimeStatus({ ...timeout, capabilities: [{ id: "claude", availability: { state: "available", message: "" }, runtime }] });
  assert.equal(runtimeStatus.textContent, "Claude subscription runtime ready (0.3.207).");
  assert.equal(runtimeStatus.dataset.state, "ready");
});

test("welcome shows Detect Services only until a persisted service catalog is available", () => {
  class FakeElement {
    readonly listeners = new Map<string, () => void>();
    hidden = false;
    addEventListener(type: string, listener: () => void): void { this.listeners.set(type, listener); }
  }
  const compiledControls = read("out", "webview", "profileControls.js").replace(/^import .*;$/gm, "").replace(/^export /gm, "");
  const compiled = sandboxableShellRenderer();
  const collaborators = `
const bindViewMenuKeyboard = () => undefined;
const uiText = { provider: { localPrefix: "Local:", localLabel: (label) => "Local: " + label, llamaCpp: "llama.cpp" } };
`;
  const source = collaborators + compiledControls + compiled
    + "\nglobalThis.ShellRendererForTest = ShellRenderer;\n";
  const sandbox: Record<string, unknown> = {};
  vm.runInNewContext(source, sandbox, { filename: "out/webview/shellRenderer.js" });
  const ShellRendererForTest = sandbox.ShellRendererForTest as new (elements: unknown, post: (message: unknown) => void) => { renderWelcome(snapshot: unknown): void };
  const welcomeDiscover = new FakeElement();
  const renderer = new ShellRendererForTest({ welcomeDiscover, threadCopy: new FakeElement() }, () => undefined);

  renderer.renderWelcome({ capabilities: [] });
  assert.equal(welcomeDiscover.hidden, false, "an empty persisted catalog exposes Detect Services");

  renderer.renderWelcome({
    capabilities: [{ id: "local_llm", label: "Local", models: [], platforms: [] }],
    providerTargets: [{
      id: "ollama", label: "Ollama", engine_id: "local_llm", provider_id: "ollama", transport_id: "ollama",
      detected: true, drivable: true, availability: { state: "available" }, observation: { state: "unavailable" }, models: [],
    }],
  });
  assert.equal(welcomeDiscover.hidden, true, "the composer catalog replaces the redundant detected-provider control");
});

test("the redundant provider-detection dropdown is absent and detection uses one UI name", () => {
  const html = read("media", "webview", "chat.html");
  const css = readChatCss();
  const main = read("src", "webview", "main.ts");
  const shell = shellRendererSource();
  const hostText = read("src", "uiText.ts");
  assert.match(html, /id="welcomeDiscover"[^>]*hidden/);
  assert.match(html, /id="discoverProviders"[^>]*>Detect Services<\/button>/);
  assert.match(html, /id="refreshCapabilities"[^>]*>Detect Services<\/button>/);
  assert.equal((html.match(/class="welcome-note"/g) ?? []).length, 1, "the welcome explanation is not duplicated");
  assert.match(main, /discoverProviders\.addEventListener\("click", \(\) => \{[\s\S]*post\(\{ type: "discoverEngine" \}\);/);
  for (const source of [html, css, main, shell]) {
    assert.doesNotMatch(source, /welcomeDetected|rediscoverProviders|detectedProviderMenuGeometry|positionWelcomeDetectedMenu|welcome-provider/);
  }
  assert.doesNotMatch([html, main, shell, hostText].join("\n"), /Refresh capabilities|Discover providers|providers detected/);
});
