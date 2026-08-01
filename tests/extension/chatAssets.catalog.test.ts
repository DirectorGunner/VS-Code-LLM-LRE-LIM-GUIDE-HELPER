/** Chat-asset contract tests: unified Provider/Model selector catalogs; run-tests.mjs pins cwd to extension/ before resolving production assets. */
import assert from "node:assert/strict";
import { test } from "node:test";
import * as vm from "node:vm";

import { read, sandboxableMain } from "./chatAssetsHelpers";

test("unified Service and Model selectors route exact isolated catalogs and preserve status and lock truth", () => {
  const html = read("media", "webview", "chat.html");
  assert.match(html, /<select id="provider"[^>]*aria-label="Service"[^>]*><\/select>[\s\S]*?<select id="model"[^>]*aria-label="Model"[^>]*><\/select>/);
  assert.doesNotMatch(html, /id="(?:engine|platform|platformField|localModel|localModelField|modelField|models)"/);
  class FakeElement {
    readonly children: FakeElement[] = [];
    readonly listeners = new Map<string, () => void>();
    readonly attributes: Record<string, string> = {};
    readonly dataset: Record<string, string> = {};
    value = "";
    valueAsNumber = Number.NaN;
    textContent = "";
    title = "";
    min = "";
    max = "";
    step = "";
    hidden = false;
    disabled = false;
    selected = false;
    open = false;

    constructor(private readonly kind = "element") {}
    get selectedOptions(): FakeElement[] {
      const selected = this.children.find((child) => child.value === this.value);
      return selected ? [selected] : [];
    }
    addEventListener(type: string, listener: () => void): void { this.listeners.set(type, listener); }
    dispatch(type: string): void { this.listeners.get(type)?.(); }
    replaceChildren(...nodes: FakeElement[]): void {
      this.children.splice(0, this.children.length, ...nodes);
      if (this.kind === "select") this.value = nodes.find((node) => node.selected)?.value ?? nodes.find((node) => !node.disabled)?.value ?? "";
    }
    removeAttribute(name: string): void { if (name === "min") this.min = ""; else if (name === "max") this.max = ""; }
    setAttribute(name: string, value: string): void { this.attributes[name] = value; }
  }

  const document = { createElement: () => new FakeElement("option") };
  const uiTextStub =
    `const uiText = { provider: { localPrefix: "Local:", localLabel: (label) => "Local: " + label, llamaCpp: "llama.cpp" }, profileSelectors: { provider: "Select a provider", discoverProviders: "Detect Services to load choices", providerTitle: (label, reason) => label + ". " + reason, providerTitleEmpty: "Select the provider surface for the next conversation",` +
    ` effortAfterProvider: "Select a provider to view effort options", permissionAfterProvider: "Select a provider to view permission modes", permissionClosed: "Permission", permissionTitle: (value) => "Permission mode: " + value, modelTitle: (value) => "Model: " + value, permissionUnavailable: "No permission modes advertised", authenticationAfterProvider:` +
    ` "Select a provider to view authentication modes", authenticationUnavailable: "No authentication modes advertised" }, modelPlaceholder: { noProvider: "Select a provider first", discovering: "Discovering available models…", discoveryPending: "Model discovery pending", runtimeNotRunning: "Runtime not running", runtimeNotRunningTitle: "Runtime not running.` +
    ` Start it from this model list or Fleet & Engines.", unavailable: "Provider unavailable", noInstalledModels: "No installed models found - Detect Services", noAvailableModels: "No available models found - Detect Services", providerDefaultPreflight: "Provider default (resolved before prompt)", ready: "Select a model to enable Send" }, localRuntime: { start:` +
    ` (label) => "Start " + label + " runtime…" } };\n`;
  const recoveryTextStub =
    `uiText.modelRecovery = { unavailableLabel: (label) => label + " (unavailable)", findLocation: "Find new location...", redownload: "Re-download model...", deleteRecord: "Delete model record...", details: (label, locations, checkedAt, code, message) => ["Model: " + label, "State: unavailable" + (code ? " [" + code + "]" : ""), checkedAt ?` +
    ` "Checked: " + checkedAt : undefined, locations.length ? "Locations: " + locations.join("; ") : "Locations: none recorded", message].filter(Boolean).join("\\n") };\n`;
  const controls = read("out", "webview", "profileControls.js").replace(/^import .*;$/gm, "").replace(/^export /gm, "");
  const compiled = read("out", "webview", "profileRenderer.js");
  const source = uiTextStub + recoveryTextStub + controls + compiled.replace(/^import .*;$/gm, "").replace(/^export /gm, "") + "\nglobalThis.ProfileRendererForTest = ProfileRenderer;\n";
  const sandbox: Record<string, unknown> = { document };
  vm.runInNewContext(source, sandbox, { filename: "out/webview/profileRenderer.js" });
  const ProfileRendererForTest = sandbox.ProfileRendererForTest as new (elements: unknown, post: (message: unknown) => void, snapshot: () => unknown, onLocalSelectionChange: () => void) => { render(snapshot: unknown): void };
  const elements = {
    namedProfile: new FakeElement("select"), provider: new FakeElement("select"), model: new FakeElement("select"), effort: new FakeElement("select"), permission: new FakeElement("select"),
    auth: new FakeElement("select"), authField: new FakeElement(), maxTurns: new FakeElement(), maxTurnsField: new FakeElement(),
    refreshCapabilities: new FakeElement(), overflow: new FakeElement(), selectionSummary: new FakeElement(), runtimeAction: new FakeElement(),
  };
  const ollama = { id: "ollama", label: "Ollama", protocol: "ollama", availability: { state: "available" }, models: [{ id: "ollama-a", label: "Ollama A", reasoning_efforts: [] }] };
  const llamaCpp = { id: "openai_compatible", label: "OpenAI-compatible server", protocol: "openai_compatible", availability: { state: "available" }, models: [{ id: "llama-a", label: "Llama A", reasoning_efforts: [] }] };
  const local = {
    id: "local_llm", label: "Local Model", drivable: true, availability: { state: "available" }, models: ollama.models,
    platforms: [ollama, llamaCpp], default_platform: "ollama", auth_modes: ["none"], permission_modes: ["plan"], warnings: [], features: {}, workflowCapabilities: {},
  };
  const codex = {
    id: "codex", label: "Codex", drivable: false, availability: { state: "discovering", message: "Codex discovery is still running" },
    models: [{ id: "codex-a", label: "Codex A", reasoning_efforts: [] }], default_model: "codex-a", auth_modes: ["subscription"], permission_modes: ["plan"], warnings: [], features: {}, workflowCapabilities: {},
  };
  const claude = {
    id: "claude", label: "Claude", drivable: true, availability: { state: "available" },
    models: [{ id: "claude-a", label: "Claude A", reasoning_efforts: ["high"] }], default_model: "claude-a", auth_modes: ["subscription"], permission_modes: ["plan"],
    warnings: [], features: {}, workflowCapabilities: {}, runtime: { kind: "claude-agent-sdk", status: "ready" }, maxTurns: { min: 1, default: 8, max: 32 },
  };
  let current: Record<string, unknown> = {
    capabilities: [local, codex, claude], selectedEngine: "local_llm",
    selectedProfile: { platform: "openai_compatible", model: "llama-a", permission_mode: "plan", auth_mode: "none" },
    selectorsLocked: false, conversation: null,
  };
  const posted: unknown[] = [];
  let localSelectionChanges = 0;
  const renderer = new ProfileRendererForTest(elements, (message) => posted.push(message), () => current, () => { localSelectionChanges += 1; });
  renderer.render(current);
  assert.deepEqual(elements.provider.children.map(({ value, textContent }) => [value, textContent]), [
    ["", "Select a provider"], ["engine:claude", "Claude"], ["engine:codex", "Codex"], ["local:ollama", "Local: Ollama"], ["local:openai_compatible", "Local: llama.cpp"],
  ]);
  assert.ok(!elements.provider.children.some(({ textContent }) => textContent?.includes("OpenAI-compatible server")));
  assert.equal(elements.provider.children[2]?.disabled, false, "discovering providers stay selectable so Model can expose status");
  assert.equal(elements.provider.value, "local:openai_compatible");
  assert.deepEqual(elements.model.children.map(({ value }) => value), ["", "llama-a"], "the selected local catalog cannot contain Ollama models");
  assert.equal(elements.model.value, "llama-a");

  elements.provider.value = "local:ollama";
  elements.provider.dispatch("change");
  assert.equal(localSelectionChanges, 1, "Provider exploration immediately enters pending reconciliation");
  assert.equal(elements.provider.title, "Local: Ollama. Local: Ollama is available in Driven mode");
  assert.equal(elements.provider.attributes["aria-label"], elements.provider.title);
  assert.deepEqual(elements.model.children.map(({ value }) => value), ["", "ollama-a"]);
  assert.equal(elements.model.value, "", "a provider without an advertised default must not select its first model");
  assert.equal(posted.length, 0, "a Provider choice without a complete model selection remains local exploration");
  elements.model.value = "ollama-a";
  elements.model.dispatch("change");
  assert.equal(localSelectionChanges, 2, "a complete Model change remains pending until the host echoes it");
  assert.deepEqual(JSON.parse(JSON.stringify(posted.at(-1))), { type: "profileChange", engine: "local_llm", profile: { platform: "ollama", model: "ollama-a", permission_mode: "plan", auth_mode: "none" } });

  elements.provider.value = "engine:claude";
  elements.provider.dispatch("change");
  assert.deepEqual(JSON.parse(JSON.stringify(posted.at(-1))), { type: "profileChange", engine: "claude", profile: { model: "claude-a", max_turns: 8, permission_mode: "plan", auth_mode: "subscription" } });
  assert.deepEqual(elements.model.children.map(({ value }) => value), ["", "claude-a"], "vendor selection cannot retain a local catalog or platform");

  elements.provider.value = "engine:codex";
  const discoveringPostCount = posted.length;
  elements.provider.dispatch("change");
  assert.equal(posted.length, discoveringPostCount, "a discovering Provider remains explorable without an incomplete profile mutation");
  current = { ...current, selectedEngine: "codex", selectedProfile: { model: "codex-a", permission_mode: "plan", auth_mode: "subscription" } };
  renderer.render(current);
  assert.equal(elements.provider.value, "engine:codex");
  assert.equal(elements.model.value, "codex-a");
  assert.equal(elements.model.children[1]?.selected, true);
  assert.equal(elements.model.children[1]?.disabled, false);
  assert.equal(elements.model.children[1]?.textContent, "Codex A (codex-a)");
  assert.equal(elements.model.children[0]?.disabled, false);
  assert.equal(elements.model.children[0]?.textContent, "Codex discovery is still running");
  assert.equal(elements.model.disabled, false);
  elements.model.value = "codex-a";
  elements.model.dispatch("change");
  assert.equal(posted.length, discoveringPostCount, "exploring a stale Model row cannot post a model for a discovering Provider");

  const unavailableOllama = { ...ollama, availability: { state: "unavailable", message: "Ollama is not reachable" } };
  current = { ...current, capabilities: [{ ...local, platforms: [unavailableOllama, llamaCpp] }, codex, claude], selectedEngine: "local_llm", selectedProfile: { platform: "ollama", model: "ollama-a", permission_mode: "plan", auth_mode: "none" } };
  renderer.render(current);
  assert.equal(elements.provider.value, "local:ollama");
  assert.equal(elements.model.value, "ollama-a", "catalog drift stays visibly aligned with the staged host snapshot");
  assert.equal(elements.model.children[0]?.textContent, "Ollama is not reachable");
  assert.equal(elements.model.children[1]?.textContent, "Ollama A (ollama-a)");
  assert.equal(elements.model.children[1]?.disabled, false);
  assert.equal(elements.model.children.some(({ value }) => value === "__kaizen_start_local_runtime__"), false, "Model contains models, not runtime commands");
  assert.equal(elements.model.disabled, false);
  assert.equal(elements.runtimeAction.disabled, true, "legacy snapshots degrade the persistent runtime slot disabled instead of re-deriving host state");
  assert.equal(elements.runtimeAction.dataset.state, "unavailable");

  current = { ...current, capabilities: [local, codex, claude], selectedProfile: { platform: "ollama", model: "ollama-a", permission_mode: "plan", auth_mode: "none" }, selectorsLocked: true };
  renderer.render(current);
  assert.equal(elements.provider.disabled, false);
  assert.equal(elements.model.disabled, false);
  assert.equal(elements.effort.disabled, false);
  assert.equal(elements.permission.disabled, false);
  assert.equal(elements.auth.disabled, false);
  const lockedPostCount = posted.length;
  elements.provider.value = "engine:claude";
  elements.provider.dispatch("change");
  assert.deepEqual(elements.model.children.map(({ value }) => value), ["", "claude-a"], "an immutable profile still permits local catalog exploration");
  assert.equal(posted.length, lockedPostCount, "catalog exploration cannot mutate an immutable profile");
  renderer.render(current);
  assert.equal(elements.provider.value, "local:ollama", "the next unchanged host snapshot restores the authoritative Provider after local exploration");
  assert.equal(elements.model.value, "ollama-a", "the next unchanged host snapshot restores the authoritative Model catalog");

  current = { ...current, selectorsLocked: false, conversation: { profileLegacy: true } };
  renderer.render(current);
  assert.ok(elements.provider.children.some(({ value }) => value === "local:ollama"), "driven legacy history offers the current provider catalog for its successor");
  assert.equal(elements.provider.disabled, false);

  current = { ...current, selectorsLocked: true };
  renderer.render(current);
  assert.ok(elements.provider.children.some(({ value }) => value === "local:ollama"), "observed legacy history keeps exact current catalogs explorable");
  assert.equal(elements.provider.disabled, false, "observed legacy history stays visibly interactive");

  const direct = [
    { id: "codex_extension", label: "Codex Extension", engine_id: "codex", provider_id: "codex", transport_id: "codex-vscode", detected: true, availability: { state: "unavailable" }, observation: { state: "partial", message: "Extension capture is partial" }, drivable: false, models: [] },
    { id: "claude_code_extension", label: "Claude Code Extension", engine_id: "claude", provider_id: "claude", transport_id: "claude-vscode", detected: true, availability: { state: "unavailable" }, observation: { state: "available" }, drivable: false, models: [] },
    { id: "codex_cli", label: "Codex CLI", engine_id: "codex", provider_id: "codex", transport_id: "codex-cli", detected: true, availability: { state: "available" }, observation: { state: "available" }, drivable: true, models: codex.models, default_model: "codex-a" },
    { id: "claude_cli", label: "Claude CLI", engine_id: "claude", provider_id: "claude", transport_id: "claude-cli", detected: true, availability: { state: "discovering" }, observation: { state: "discovering" }, drivable: false, models: [] },
    { id: "ollama", label: "Ollama (DEVROOT managed)", engine_id: "local_llm", provider_id: "ollama", transport_id: "ollama", detected: true, availability: { state: "available" }, observation: { state: "available" }, drivable: true, models: ollama.models },
    { id: "llama_cpp", label: "Local: llama.cpp (DEVROOT managed)", engine_id: "local_llm", provider_id: "llama_cpp", transport_id: "llama-cpp", detected: false, availability: { state: "unavailable" }, observation: { state: "unavailable", message: "Runtime stopped" }, drivable: false, models: [] },
  ];
  const unavailableModel = {
    id: "owner/chat", label: "owner/chat", reasoning_efforts: [], storage_kind: "huggingface_snapshot",
    runtime_ids: ["transformers"], locations: ["D:/dev/models/hub/models--owner--chat/snapshots/fixture"],
    source_ref: "owner/chat", checked_at: "2026-07-24T00:00:00+00:00", compatibility: "chat",
    availability: { state: "unavailable", code: "DENIED_MODEL_ASSET_MISSING", message: "Snapshot weights are missing" },
  };
  const transformersTarget = {
    id: "transformers", label: "Transformers (DEVROOT models)", engine_id: "local_llm", provider_id: "transformers", transport_id: "transformers",
    detected: true, availability: { state: "unavailable", message: "Model repair required" }, observation: { state: "unavailable" },
    drivable: false, models: [unavailableModel],
  };
  current = {
    ...current,
    capabilities: [local, codex, claude],
    providerTargets: direct,
    selectedProviderTargetId: "codex_extension",
    selectedEngine: "codex",
    selectedProfile: { permission_mode: "plan", auth_mode: "subscription" },
    selectorsLocked: false,
    conversation: null,
  };
  renderer.render(current);
  assert.deepEqual(elements.provider.children.slice(1).map(({ value }) => value), [
    "target:claude_code_extension",
    "target:claude_cli",
    "target:codex_extension",
    "target:codex_cli",
    "target:ollama",
    "target:llama_cpp",
  ], "direct targets are stably grouped Claude, Codex, other nonlocal, then local");
  assert.deepEqual(elements.provider.children.slice(1).map(({ textContent }) => textContent), [
    "Claude Code Extension — Observe",
    "Claude CLI — Discovering",
    "Codex Extension — Observe",
    "Codex CLI — Driven",
    "Local: Ollama (DEVROOT managed) — Driven",
    "Local: llama.cpp (DEVROOT managed) — Unavailable",
  ], "local labels retain managed provenance and never double-prefix Local:");
  assert.equal(elements.provider.value, "target:codex_extension");
  assert.equal(elements.provider.disabled, false, "Observe mode keeps Provider available for switching");
  assert.equal(elements.model.disabled, false);
  assert.equal(elements.permission.disabled, false);
  assert.equal(elements.auth.disabled, false);
  assert.equal(elements.model.children[0]?.textContent, "Observe mode");
  assert.equal(elements.provider.attributes["aria-label"], "Codex Extension — Observe. Extension capture is partial");
  current = { ...current, selectedProviderTargetId: "codex_cli" };
  renderer.render(current);
  assert.equal(elements.provider.value, "target:codex_cli", "same-engine target identity invalidates the selector render key");
  current = { ...current, selectedProviderTargetId: "codex_extension" };
  renderer.render(current);
  elements.provider.value = "target:claude_code_extension";
  elements.provider.dispatch("change");
  assert.deepEqual(JSON.parse(JSON.stringify(posted.at(-1))), {
    type: "profileChange",
    engine: "claude",
    targetId: "claude_code_extension",
    profile: { permission_mode: "plan", auth_mode: "subscription" },
  });

  current = {
    ...current,
    capabilities: [local, codex, claude],
    providerTargets: [...direct, transformersTarget],
    selectedProviderTargetId: "transformers",
    selectedEngine: "local_llm",
    selectedProfile: { platform: "transformers", permission_mode: "plan", auth_mode: "none" },
  };
  renderer.render(current);
  assert.deepEqual(elements.model.children.map(({ value }) => value), ["", "owner/chat"]);
  elements.model.value = "owner/chat";
  elements.model.dispatch("change");
  assert.deepEqual(JSON.parse(JSON.stringify(posted.at(-1))), {
    type: "profileChange", engine: "local_llm", targetId: "transformers",
    profile: { platform: "transformers", model: "owner/chat", permission_mode: "plan", auth_mode: "none" },
  }, "an unavailable persisted model remains stageable even though Send stays gated");
  current = { ...current, selectedProfile: { platform: "transformers", model: "owner/chat", permission_mode: "plan", auth_mode: "none" } };
  renderer.render(current);
  const recoveryOptions = elements.model.children.filter((option) => option.dataset.modelRecovery);
  assert.deepEqual(recoveryOptions.map(({ textContent, dataset }) => [textContent, dataset.modelRecovery]), [
    ["Find new location...", "relink"],
    ["Re-download model...", "redownload"],
    ["Delete model record...", "delete"],
  ]);
  assert.match(elements.model.title, /D:\/dev\/models\/hub/);
  assert.match(elements.model.title, /DENIED_MODEL_ASSET_MISSING/);
  elements.model.value = "__kaizen_model_relink__";
  elements.model.dispatch("change");
  assert.equal(elements.model.value, "owner/chat");
  assert.deepEqual(JSON.parse(JSON.stringify(posted.at(-1))), {
    type: "modelRecovery", action: "relink", targetId: "transformers", modelId: "owner/chat",
  });

  current = {
    ...current,
    selectedProviderTargetId: "codex_cli",
    selectedEngine: "codex",
    selectedProfile: { model: "codex-a", permission_mode: "plan", auth_mode: "subscription" },
  };
  renderer.render(current);
  const fabricatedPostCount = posted.length;
  elements.permission.value = "invented";
  elements.permission.dispatch("change");
  elements.permission.value = "plan";
  elements.auth.value = "invented";
  elements.auth.dispatch("change");
  elements.auth.value = "subscription";
  elements.effort.value = "invented";
  elements.effort.dispatch("change");
  elements.provider.value = "target:not-advertised";
  elements.provider.dispatch("change");
  assert.equal(posted.length, fabricatedPostCount, "fabricated permission, authentication, effort, and Provider values emit no profile mutation");

  const emptyPostCount = posted.length;
  current = {
    capabilities: [],
    providerTargets: [],
    selectedEngine: "",
    selectedProfile: { permission_mode: "plan", auth_mode: "none" },
    selectorsLocked: false,
    conversation: null,
  };
  renderer.render(current);
  assert.deepEqual(elements.provider.children.map(({ value, textContent }) => [value, textContent]), [["", "Detect Services to load choices"]]);
  assert.deepEqual(elements.model.children.map(({ value, textContent }) => [value, textContent]), [["", "Select a provider first"]]);
  assert.deepEqual(elements.effort.children.map(({ value, textContent }) => [value, textContent]), [["", "Select a provider to view effort options"]]);
  // UIX-010/079: pre-selection Permission closes on a compact truthful label; the full sentence stays as
  // inert option text in the open menu and the full current value rides the select title and aria-label.
  assert.deepEqual(elements.permission.children.map(({ value, textContent }) => [value, textContent]), [["", "Permission"], ["", "Select a provider to view permission modes"]]);
  assert.equal(elements.permission.children[0]?.selected, true, "the compact label is the closed value");
  assert.equal(elements.permission.children[1]?.disabled, true, "the full sentence is inert open-menu option text");
  assert.equal(elements.permission.title, "Permission mode: Select a provider to view permission modes");
  assert.equal(elements.permission.attributes["aria-label"], elements.permission.title);
  assert.deepEqual(elements.auth.children.map(({ value, textContent }) => [value, textContent]), [["", "Select a provider to view authentication modes"]]);
  assert.equal(elements.authField.hidden, false);
  for (const select of [elements.provider, elements.model, elements.effort, elements.permission, elements.auth]) {
    assert.equal(select.disabled, false, "empty-state profile selects remain keyboard and pointer accessible");
    assert.equal(select.children[0]?.disabled, false, "empty-state explanation stays selectable");
  }
  elements.provider.value = "target:not-advertised";
  elements.provider.dispatch("change");
  elements.model.value = "not-advertised";
  elements.model.dispatch("change");
  elements.permission.dispatch("change");
  elements.auth.dispatch("change");
  assert.equal(posted.length, emptyPostCount, "empty or fabricated selections emit no profile mutation");
});

test("local selector reconciliation blocks a stale submit until the next authoritative render", () => {
  class FakeElement {
    readonly children: FakeElement[] = [];
    readonly dataset: Record<string, string> = {};
    readonly listeners = new Map<string, () => void>();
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
    append(...nodes: FakeElement[]): void { this.children.push(...nodes); }
    replaceChildren(...nodes: FakeElement[]): void { this.children.splice(0, this.children.length, ...nodes); }
    addEventListener(type: string, listener: () => void): void { this.listeners.set(type, listener); }
    setAttribute(): void {}
    removeAttribute(): void {}
    remove(): void {}
    focus(): void {}
    querySelector(): null { return null; }
    closest(): null { return null; }
    click(): void { this.listeners.get("click")?.(); }
    dispatch(type: string): void { this.listeners.get(type)?.(); }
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
    "\nglobalThis.renderForTest = render;\nglobalThis.profileSelectionChangedForTest = profileSelectionChangedForTest;\n",
  );
  const posted: Array<{ type?: string; prompt?: string }> = [];
  const sandbox: Record<string, unknown> = {
    acquireVsCodeApi: () => ({ postMessage: (message: { type?: string; prompt?: string }) => posted.push(message), setState: () => undefined }),
    clearTimeout,
    document,
    queueMicrotask,
    setTimeout,
    window: { addEventListener: () => undefined, clearTimeout, queueMicrotask, setInterval: () => 0, setTimeout },
    navigator: { clipboard: { writeText: () => Promise.resolve() } },
  };
  vm.runInNewContext(source, sandbox, { filename: "out/webview/main.js" });
  const render = sandbox.renderForTest as (snapshot: Record<string, unknown>) => void;
  const profileSelectionChanged = sandbox.profileSelectionChangedForTest as () => void;
  const prompt = elements.get("prompt")!;
  const send = elements.get("send")!;
  const snapshot = {
    root: {}, connection: { state: "connected" }, capabilities: [], providerTargets: [], view: { screen: "chat" }, selectedEngine: "local_llm",
    selectedProfile: {}, selectorsLocked: false, conversation: null, conversations: [], transcript: [], timeline: [], cards: [], approvals: [],
    followUpQueue: { items: [], paused: false }, observedSessions: [], history: { entries: [], truncated: false },
    workflows: { available: false, refreshing: false, routes: {}, items: [] }, auditOutput: { available: false, enabled: false, items: [], revisionItems: [], pendingGates: [] },
    contextChips: [], imageChips: [], turnStop: { state: "idle", enabled: true }, pendingPrompt: false,
  };

  posted.length = 0;
  prompt.value = "Use the visibly selected provider";
  render(snapshot);
  assert.equal(send.disabled, false, "the host-confirmed usable profile enables Send");
  profileSelectionChanged();
  assert.equal(send.disabled, true, "any visible selector change immediately disarms Send");
  prompt.value = "Keep this edited draft";
  prompt.dispatch("input");
  assert.equal(send.disabled, true, "draft input cannot bypass pending selector reconciliation");
  send.click();
  assert.equal(posted.some((message) => message.type === "userPrompt"), false, "a mismatched visible selection cannot submit through the stale host profile");

  render(snapshot);
  assert.equal(send.disabled, false, "the next authoritative usable render clears the local gate");
  send.click();
  assert.deepEqual(posted.find((message) => message.type === "userPrompt")?.prompt, "Keep this edited draft");
});
