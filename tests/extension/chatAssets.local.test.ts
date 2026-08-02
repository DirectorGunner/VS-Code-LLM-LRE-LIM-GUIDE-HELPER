/** Chat-asset contract tests: host-confirmed local model selection; run-tests.mjs pins cwd to extension/ before resolving production assets. */
import assert from "node:assert/strict";
import { test } from "node:test";
import * as vm from "node:vm";

import { read, sandboxableShellRenderer, shellRendererSource } from "./chatAssetsHelpers";

test("host-confirmed local model selection enables the actual composer Send control", () => {
  class FakeElement {
    readonly children: FakeElement[] = [];
    readonly dataset: Record<string, string> = {};
    readonly attributes: Record<string, string> = {};
    readonly listeners = new Map<string, () => void>();
    value = "";
    textContent = "";
    title = "";
    placeholder = "";
    hidden = false;
    disabled = false;
    open = false;
    className = "";
    id = "";
    type = "";
    src = "";
    alt = "";
    replaceChildren(...nodes: FakeElement[]): void { this.children.splice(0, this.children.length, ...nodes); }
    append(...nodes: FakeElement[]): void { this.children.push(...nodes); }
    setAttribute(name: string, value: string): void {
      this.attributes[name] = value;
      if (name.startsWith("data-")) this.dataset[name.slice(5)] = value;
    }
    addEventListener(type: string, listener: () => void): void { this.listeners.set(type, listener); }
    click(): void { this.listeners.get("click")?.(); }
  }
  const document = {
    createElement: () => new FakeElement(),
    createTextNode: (text: string) => { const node = new FakeElement(); node.textContent = text; return node; },
  };
  const controls = read("out", "webview", "profileControls.js").replace(/^import .*;$/gm, "").replace(/^export /gm, "");
  const shell = sandboxableShellRenderer();
  const collaborators = `
const composerPlaceholder = () => "Message the agent";
const conversationVisibility = () => ({ welcome: false, chat: true, composer: true });
const historyNotes = () => [];
const historySummary = () => "";
const historyMatches = (entry, rating, errorsOnly) =>
  (!errorsOnly || entry.hasErrors === true) &&
  (rating === "all" || (rating === "unrated" ? !entry.threadRating : entry.threadRating === rating));
const historyModelLabel = (model) => {
  const base = model.slice(model.lastIndexOf("/") + 1);
  const withoutQuant = base.includes(":") ? base.slice(0, base.indexOf(":")) : base;
  return withoutQuant.replace(/-GGUF$/i, "");
};
const historyAttribution = (value) => ({
  display: (({ ollama: "Ollama", openai_compatible: "llama.cpp" })[value.provider] ?? value.provider) + " - " + historyModelLabel(value.model),
  authority: value.provider + " " + value.model,
});
const claudeProfileUsable = profileUsable;
const bindViewMenuKeyboard = () => undefined;
const fileTypeGlyph = (name) => {
  const dot = name.lastIndexOf(".");
  return dot > 0 ? name.slice(dot + 1).toUpperCase().slice(0, 2) : "F";
};
const uiText = {
  copyThreadTitle: (threadId) => "Copy the full Thread ID " + threadId + " to the clipboard",
  copyHistoryThreadTitle: (title) => "Copy the full Thread ID for " + title + " to the clipboard",
  copyThreadUnavailable: "Open a conversation before copying its Thread ID",
  pruneActiveTitle: "Permanently delete all related Kaizen database data for this conversation",
  pruneHistoryTitle: (title, threadId) => "Permanently delete all related Kaizen database data for " + title + " (" + threadId + ")",
  pruneUnavailable: "Open a conversation before pruning it",
  pruneRunning: "Stop or kill the running conversation before pruning it",
  fileViewer: { open: (label) => "View " + label },
  turnStop: { stop: "Stop the Kaizen engine", requested: "Kaizen engine stop requested…", stopping: "Stopping the Kaizen engine…", disabled: "No active Kaizen engine is available to stop" },
  observe: {
    instruction: (label, partial) => "Observe mode: prompt in " + label + "; Agent Kaizen records provider-visible activity to local Turso." + ((label === "Codex CLI" || label === "Codex Extension") ? " Configured shared hook capture is partial; review and trust it in Codex via /hooks. Hook events cannot distinguish Codex CLI from Codex Extension and may omit transient provider-visible content." : partial ? " Partial capture." : ""),
    promptPlaceholder: (label) => "Prompt in " + label + " to capture provider-visible activity",
    sendDenied: "Observe mode cannot drive this provider",
  },
  contextChips: { remove: (label) => "Remove " + label, kindFile: "file", kindSelection: "selection" },
  imageChips: { remove: (label) => "Remove " + label, label: (label, size) => label + " (" + size + ")" },
  provider: { localPrefix: "Local:", localLabel: (label) => "Local: " + label, llamaCpp: "llama.cpp" },
  fileSelection: {
    idle: "Files", staged: () => "Files",
    idleTitle: "Attach a workspace file as governed context", stagedTitle: (count) => count + " files staged as governed context",
    deniedObserve: "File selection is unavailable in Observe mode",
    deniedPending: "File selection is unavailable while a turn is pending",
    deniedUnsupported: "The selected provider does not support governed file context",
    selectMore: "Select more files…", selectMoreTitle: "Attach another workspace file as governed context",
    addSelection: "Add editor selection", addSelectionTitle: "Attach the current editor selection as governed context",
    remove: (label) => "Remove " + label,
    capNotice: (applied) => "Max files selected for selected model" + (applied ? " (" + applied.maxFiles + " files / " + applied.maxTotalKib + " KB for " + applied.scope + ")" : ""),
    tokens: (count) => "~" + count + " tokens", tokensUnknown: "size pending",
    tooltip: (path, size, modified) => path + " · " + size + (modified ? " · modified " + modified : ""),
  },
  modelPlaceholder: {
    noProvider: "Select a provider first",
    discovering: "Discovering available models…",
    discoveryPending: "Model discovery pending",
    runtimeNotRunning: "Runtime not running",
    runtimeNotRunningTitle: "Runtime not running. Start it from this model list or Fleet & Engines.",
    unavailable: "Provider unavailable",
    noInstalledModels: "No installed models found - Refresh",
    noAvailableModels: "No available models found - Refresh",
    providerDefaultPreflight: "Provider default (resolved before prompt)",
    ready: "Select a model to enable Send",
  },
};
const resolveTextPack = () => uiText;
`;
  const copied: string[] = [];
  const sandbox: Record<string, unknown> = {
    document,
    navigator: { clipboard: { writeText: (value: string) => { copied.push(value); return Promise.resolve(); } } },
    setTimeout,
    window: { setTimeout },
  };
  vm.runInNewContext(controls + collaborators + shell + "\nglobalThis.ShellRendererForTest = ShellRenderer;\n", sandbox, { filename: "out/webview/shellRenderer.js" });
  const ShellRendererForTest = sandbox.ShellRendererForTest as new (elements: unknown, post: (message: unknown) => void) => { render(snapshot: unknown, pending: boolean): void };
  const element = (): FakeElement => new FakeElement();
  const elements = {
    welcome: element(), chatScreen: element(), historyScreen: element(), historyList: element(), historyMeta: element(), historyDriven: element(), historyObserved: element(),
    historyRatingButtons: { all: element(), unrated: element(), poor: element(), acceptable: element(), excellent: element() },
    historyErrorButtons: { all: element(), errors: element() },
    workflowScreen: element(), auditScreen: element(), warnings: element(), rootStatus: element(), runtimeStatus: element(), banner: element(), continuationBanner: element(),
    lossWarning: element(), status: element(), threadInfo: element(), threadId: element(), threadCopy: element(), threadRatingButtons: { poor: element(), acceptable: element(), excellent: element() }, threadRatingClear: element(), threadRatingStatus: element(), pruneConversation: element(), overflow: element(), queueChips: element(), contextChips: element(), imageChips: element(), contextActions: element(), mentionResults: element(), providerInstruction: element(),
    prompt: element(), send: element(), turnStop: element(), newConversation: element(),
    fileSelection: element(), fileSelectionToggle: element(), fileSelectionActive: element(), fileSelectionMenu: element(), fileSelectionAnnouncement: element(), addImage: element(),
    discoverProviders: element(), kill: element(), composer: element(),
  };
  elements.prompt.value = "What is the significance of Scylla in the Odyssey?";
  const modelId = "hf.co/example/model-GGUF:Q4_K_M";
  const capability = {
    id: "local_llm", label: "Local Model", drivable: true, availability: { state: "available" }, models: [{ id: modelId, label: "Installed model", reasoning_efforts: [] }],
    platforms: [{ id: "ollama", label: "Ollama", protocol: "ollama", availability: { state: "available" }, models: [{ id: modelId, label: "Installed model", reasoning_efforts: [] }] }],
    default_platform: "ollama", auth_modes: ["none"], permission_modes: ["plan"], warnings: [], features: { governed_context: false, image_attachments: false }, workflowCapabilities: {},
  };
  const snapshot = {
    root: { available: true, source: "seeded", kaizenRoot: "D:\\workspace" }, connection: { state: "connected", changedAt: 1 }, view: { screen: "chat" },
    capabilities: [capability], selectedEngine: "local_llm", selectedProfile: { platform: "ollama", permission_mode: "plan", auth_mode: "none" }, selectorsLocked: false,
    conversation: null, followUpQueue: { items: [], paused: false }, contextChips: [], imageChips: [], history: { entries: [], truncated: false }, pendingPrompt: false,
    turnStop: { state: "idle", enabled: false },
  };
  const posted: unknown[] = [];
  const renderer = new ShellRendererForTest(elements, (message) => posted.push(message));
  renderer.render(snapshot, false);
  assert.equal(elements.threadInfo.hidden, true);
  assert.equal(elements.pruneConversation.disabled, true);
  elements.pruneConversation.click();
  assert.deepEqual(posted, [], "unbound chats cannot post a prune request");
  assert.equal(elements.threadRatingButtons.poor.disabled, true);
  elements.threadRatingButtons.poor.click();
  assert.deepEqual(posted, [], "unbound chats cannot post a rating");
  assert.equal(elements.send.disabled, true);
  assert.match(elements.send.title, /Select a model/);
  renderer.render({ ...snapshot, selectedProfile: { ...snapshot.selectedProfile, model: modelId } }, false);
  assert.equal(elements.send.disabled, false);
  assert.match(elements.send.title, /Send this message/);
  const draft = elements.prompt.value;
  const codexCapability = { id: "codex", label: "Codex", drivable: false, availability: { state: "unavailable" }, models: [], auth_modes: ["subscription"], permission_modes: ["plan"], warnings: [], features: {}, workflowCapabilities: {} };
  const codexObserveTargets = [
    { id: "codex_extension", label: "Codex Extension", engine_id: "codex", provider_id: "codex", transport_id: "codex-vscode", detected: true, availability: { state: "unavailable" }, observation: { state: "partial", message: "Configured shared hook capture is partial and unattributed; hook payloads cannot distinguish Codex CLI from Codex Extension." }, drivable: false, models: [] },
    { id: "codex_cli", label: "Codex CLI", engine_id: "codex", provider_id: "codex", transport_id: "codex-cli", detected: true, availability: { state: "unavailable" }, observation: { state: "partial", message: "Configured shared hook capture is partial and unattributed; hook payloads cannot distinguish Codex CLI from Codex Extension." }, drivable: false, models: [] },
  ];
  for (const target of codexObserveTargets) {
    renderer.render({ ...snapshot, capabilities: [codexCapability], providerTargets: [target], selectedProviderTargetId: target.id, selectedEngine: "codex", selectedProfile: { permission_mode: "plan", auth_mode: "subscription" } }, false);
    assert.equal(elements.prompt.disabled, true);
    assert.equal(elements.send.disabled, true);
    // UIX-010/081: Observe degrades File Selection disabled-not-hidden with a truthful reason.
    assert.equal(elements.contextActions.hidden, false, "Observe never hides the composer context actions");
    assert.equal(elements.fileSelection.hidden, false, "File Selection stays rendered in Observe");
    assert.equal(elements.fileSelection.dataset.disabled, "true", "Observe disables File Selection");
    assert.equal(elements.fileSelectionToggle.attributes["aria-disabled"], "true");
    assert.equal(elements.fileSelectionToggle.title, "File selection is unavailable in Observe mode");
    assert.equal(elements.prompt.value, draft, `arming ${target.label} Observe preserves the staged draft`);
    assert.match(elements.prompt.placeholder, new RegExp(`Prompt in ${target.label}`));
    assert.match(elements.providerInstruction.textContent, new RegExp(`Observe mode: prompt in ${target.label}`));
    assert.match(elements.providerInstruction.textContent, /Configured shared hook capture is partial/);
    assert.match(elements.providerInstruction.textContent, /cannot distinguish Codex CLI from Codex Extension/);
    assert.match(elements.providerInstruction.textContent, /may omit transient provider-visible content/);
    assert.equal(elements.providerInstruction.hidden, false);
    assert.match(elements.providerInstruction.title, /cannot distinguish Codex CLI from Codex Extension/i);
  }
  renderer.render({ ...snapshot, selectedProfile: { ...snapshot.selectedProfile, model: modelId } }, false);
  renderer.render({ ...snapshot, selectedProfile: { ...snapshot.selectedProfile, model: "stale-model" } }, false);
  assert.equal(elements.send.disabled, true, "a stale model remains denied");
  const unavailableCapability = { ...capability, platforms: [{ ...capability.platforms[0], availability: { state: "unavailable", message: "Ollama unavailable" } }] };
  renderer.render({ ...snapshot, capabilities: [unavailableCapability], selectedProfile: { ...snapshot.selectedProfile, model: modelId } }, false);
  assert.equal(elements.send.disabled, true, "an unavailable Provider remains denied despite a retained exact model");
  const exactThreadId = "as_20260720_exact-thread-id-that-must-not-be-truncated";
  const terminalConversation = { sessionId: exactThreadId, agentRunId: "r", engine: "local_llm", controller: "driven", state: "terminal", readOnly: true, resumable: false, threadRating: "acceptable", ratingUpdatedAt: "2026-07-20T02:03:04Z" };
  renderer.render({ ...snapshot, selectedProfile: { ...snapshot.selectedProfile, model: modelId }, conversation: terminalConversation, successorRequired: true }, false);
  assert.equal(elements.threadInfo.hidden, false);
  assert.equal(elements.threadId.textContent, exactThreadId);
  assert.equal(elements.threadId.title, exactThreadId);
  assert.equal(elements.threadRatingButtons.acceptable.attributes["aria-pressed"], "true");
  assert.equal(elements.threadRatingButtons.poor.attributes["aria-pressed"], "false");
  assert.match(elements.threadRatingStatus.textContent, /Current: Acceptable/);
  assert.equal(elements.pruneConversation.disabled, false);
  renderer.render({ ...snapshot, selectedProfile: { ...snapshot.selectedProfile, model: modelId }, conversation: terminalConversation, successorRequired: true, pendingPrompt: true }, false);
  assert.equal(elements.pruneConversation.disabled, true, "pending turn admission disables active prune");
  elements.pruneConversation.click();
  assert.deepEqual(posted, [], "pending turn admission cannot post prune");
  renderer.render({ ...snapshot, selectedProfile: { ...snapshot.selectedProfile, model: modelId }, conversation: terminalConversation, successorRequired: true }, false);
  elements.overflow.open = true;
  elements.pruneConversation.click();
  assert.deepEqual(JSON.parse(JSON.stringify(posted.at(-1))), { type: "pruneConversation", sessionId: exactThreadId });
  assert.equal(elements.overflow.open, false);
  elements.threadRatingButtons.poor.click();
  assert.deepEqual(JSON.parse(JSON.stringify(posted.at(-1))), { type: "threadRating", rating: "poor" });
  assert.equal(elements.threadRatingButtons.acceptable.attributes["aria-pressed"], "true", "rating remains daemon-authoritative until refresh");
  elements.threadRatingClear.click();
  assert.deepEqual(JSON.parse(JSON.stringify(posted.at(-1))), { type: "threadRating", rating: null });
  elements.threadCopy.click();
  assert.equal(copied.at(-1), exactThreadId);
  const historyThreadId = "as_20260719_history-thread-id-copied-in-full";
  renderer.render({
    ...snapshot,
    selectedProfile: { ...snapshot.selectedProfile, model: modelId },
    conversation: terminalConversation,
    successorRequired: true,
    history: {
      entries: [{
        sessionId: historyThreadId,
        threadId: historyThreadId,
        agentRunId: "history-run",
        controller: "driven",
        title: "Prior thread",
        createdAt: "2026-07-19T01:02:03Z",
        lastReplyAt: "2026-07-19T04:05:06Z",
        startedBy: { engine: "local_llm", provider: "ollama", model: "model-old:Q4" },
        current: { engine: "local_llm", provider: "openai_compatible", model: "model-new.gguf" },
        threadRating: "excellent",
        hasErrors: true,
        state: "resumable",
        resumable: true,
        readOnly: false,
      }],
      truncated: false,
    },
  }, false);
  const historyRow = elements.historyList.children[0];
  const historyFooter = historyRow?.children.find((child) => child.className === "history-footer");
  const historyThread = historyFooter?.children.find((child) => child.className === "history-thread");
  const historyId = historyThread?.children.find((child) => child.className === "history-thread-id");
  const historyCopy = historyThread?.children.find((child) => child.className === "thread-copy");
  const historyPrune = historyThread?.children.find((child) => child.className === "thread-prune");
  const historyDetails = historyFooter?.children.find((child) => child.className === "history-details");
  assert.equal(historyId?.textContent, historyThreadId);
  assert.equal(historyId?.title, historyThreadId);
  assert.equal(historyRow?.dataset.rating, "excellent");
  assert.equal(historyRow?.dataset.hasErrors, "true");
  assert.deepEqual(historyDetails?.children.slice(0, 2).map((child) => child.textContent), [
    "Started by: Ollama - model-old",
    "Current: llama.cpp - model-new.gguf",
  ]);
  assert.deepEqual(historyDetails?.children.slice(0, 2).map((child) => child.title), [
    "Started by: ollama model-old:Q4",
    "Current: openai_compatible model-new.gguf",
  ]);
  assert.equal(historyDetails?.children.length, 4, "the two-column meta grid always renders four fixed cells");
  assert.equal(historyDetails?.children[2]?.title, "Started: 2026-07-19T01:02:03Z");
  assert.equal(historyDetails?.children[3]?.title, "Last reply: 2026-07-19T04:05:06Z");
  elements.historyRatingButtons.unrated.click();
  assert.match(elements.historyList.children[0]?.textContent ?? "", /match these filters/);
  elements.historyRatingButtons.excellent.click();
  assert.equal(elements.historyList.children[0]?.dataset.rating, "excellent");
  elements.historyErrorButtons.errors.click();
  assert.equal(elements.historyList.children[0]?.dataset.hasErrors, "true");
  elements.historyErrorButtons.all.click();
  historyCopy?.click();
  assert.equal(copied.at(-1), historyThreadId);
  historyPrune?.click();
  assert.deepEqual(JSON.parse(JSON.stringify(posted.at(-1))), { type: "pruneConversation", sessionId: historyThreadId });
  assert.equal(elements.prompt.disabled, false, "a terminal driven leg enables the composer for its same-lineage successor");
  assert.equal(elements.send.disabled, false);
  assert.match(elements.prompt.placeholder, /continue this conversation/i);
  renderer.render({ ...snapshot, selectedProfile: { ...snapshot.selectedProfile, model: modelId }, conversation: { ...terminalConversation, controller: "observed" }, successorRequired: true }, false);
  assert.equal(elements.prompt.disabled, true, "observed history cannot opt itself into successor composition");
  renderer.render({ ...snapshot, capabilities: [], selectedProfile: { ...snapshot.selectedProfile, model: modelId } }, false);
  assert.equal(elements.send.disabled, true, "an absent capability fails closed");
});

test("Observe mode is locally armed, preserves the draft, and cannot emit a stale driven send", () => {
  const html = read("media", "webview", "chat.html");
  const main = read("src", "webview", "main.ts");
  const shell = shellRendererSource();
  assert.match(html, /id="providerInstruction"[^>]*role="status"[^>]*aria-live="polite"[^>]*aria-atomic="true"[^>]*hidden/);
  const observeGate = /if \(providerTargetMode\(target\) === "observe"\) \{([\s\S]*?)\n  \}/.exec(main)?.[1] ?? "";
  assert.match(observeGate, /DENIED_PROVIDER_OBSERVE_ONLY/);
  assert.doesNotMatch(observeGate, /post\(|prompt\.value\s*=/, "a stale Observe send neither posts nor clears the draft");
  assert.match(shell, /prompt\.disabled = observeOnly \|\|/);
  // UIX-010: Observe degrades File Selection disabled-not-hidden; the five composer controls never hide.
  assert.doesNotMatch(shell, /contextActions\.hidden\s*=/, "contextActions never hides on state");
  assert.doesNotMatch(shell, /fileSelection\.hidden\s*=/, "File Selection degrades disabled-not-hidden");
  assert.match(shell, /const fileDenial = fileContextDenial\(next\)/);
});
