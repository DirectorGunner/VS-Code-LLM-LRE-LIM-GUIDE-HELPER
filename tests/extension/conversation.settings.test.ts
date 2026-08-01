import assert from "node:assert/strict";
import { test } from "node:test";

import { ConversationController, ConversationSettingsPort } from "../../extension/src/conversationController";
import type { ContextLimitsConfig } from "../../extension/src/contextStager";
import { Backend, completedCatalog, fileContext, localCapability, MemoryMemento, progressiveCatalog, prompts, Renderer } from "./conversationControllerHelpers";

function settingsPort(overrides: Partial<ConversationSettingsPort> = {}): ConversationSettingsPort {
  return { language: () => undefined, contextLimits: () => undefined, ...overrides };
}

test("UIX-020: the effective upload limit resolves against the active service/model and drives atCap (CHANGE 3)", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = { status: "OK", engines: [localCapability({ features: { governed_context: true } })], workspace_targeting: { available: true, workspace_root: process.cwd() } };
  // Active service is local_llm and the selected model is qwen; a service/model key of 3 files tightens the cap.
  const limits: ContextLimitsConfig = { "default": { maxFiles: 6 }, "local_llm/qwen": { maxFiles: 3 } };
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts(), undefined, undefined, undefined, settingsPort({ contextLimits: () => limits }));
  controller.attach(new Renderer("limits"));
  await controller.initialize();

  const limit = controller.snapshot().contextEffectiveLimit;
  assert.deepEqual(limit, { maxFiles: 3, maxTotalBytes: 1024 * 1024, scope: "local_llm/qwen" }, "most-specific service/model key wins; total bytes stays at the envelope");

  assert.equal(controller.addContext(fileContext("a")), true);
  assert.equal(controller.addContext(fileContext("b")), true);
  assert.equal(controller.snapshot().contextAtCap, false, "two of three is below the resolved cap");
  assert.equal(controller.addContext(fileContext("c")), true);
  assert.equal(controller.snapshot().contextAtCap, true, "the third file trips the resolved cap (below the envelope of 8)");
  controller.dispose();
});

test("UIX-020: a user limit above the envelope clamps to governance; absent settings uses the envelope (CHANGE 3)", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = { status: "OK", engines: [localCapability({ features: { governed_context: true } })], workspace_targeting: { available: true, workspace_root: process.cwd() } };
  const loose: ContextLimitsConfig = { "local_llm": { maxFiles: 999, maxTotalBytes: 64 * 1024 * 1024 } };
  const clamped = new ConversationController(new MemoryMemento(), backend.factory, prompts(), undefined, undefined, undefined, settingsPort({ contextLimits: () => loose }));
  clamped.attach(new Renderer("clamp"));
  await clamped.initialize();
  assert.deepEqual(clamped.snapshot().contextEffectiveLimit, { maxFiles: 8, maxTotalBytes: 1024 * 1024, scope: "local_llm" }, "a user value above the envelope is capped down to governance");
  clamped.dispose();

  const bare = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  bare.attach(new Renderer("bare"));
  await bare.initialize();
  assert.deepEqual(bare.snapshot().contextEffectiveLimit, { maxFiles: 8, maxTotalBytes: 1024 * 1024, scope: "built-in" }, "no settings port falls back to the built-in envelope");
  bare.dispose();
});

test("UIX-019: the snapshot carries the selected language, falling back to English for an unknown pack (CHANGE 2)", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = { status: "OK", engines: [localCapability({ features: { governed_context: true } })], workspace_targeting: { available: true, workspace_root: process.cwd() } };

  const english = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  english.attach(new Renderer("lang-default"));
  await english.initialize();
  assert.equal(english.snapshot().language, "en", "absent settings default to the built-in English pack id");
  english.dispose();

  // The controller carries the configured id verbatim; the webview resolveTextPack seam maps an unknown id to English.
  const configured = new ConversationController(new MemoryMemento(), backend.factory, prompts(), undefined, undefined, undefined, settingsPort({ language: () => "xx-unknown" }));
  configured.attach(new Renderer("lang-unknown"));
  await configured.initialize();
  assert.equal(configured.snapshot().language, "xx-unknown", "the selected pack id rides the snapshot for webview-side resolution");
  configured.dispose();
});

// --- F1 host side: governed-context staging before discovery/selection (UIX-012/016/020) -------------

test("staging before selection: governed context stages pre-discovery and stays uncapped until a selection exists", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = { status: "OK", engines: [] }; // cold: nothing discovered, nothing selected
  const limits: ContextLimitsConfig = { "default": { maxFiles: 2 }, "local_llm": { maxFiles: 1 } };
  const controller = new ConversationController(
    new MemoryMemento(), backend.factory, prompts(),
    { current: () => ({ status: "OK", sessions: [] }) },
    undefined, undefined, settingsPort({ contextLimits: () => limits }),
  );
  const renderer = new Renderer("pre-discovery");
  await controller.initialize();
  controller.attach(renderer);
  assert.equal(controller.supportsGovernedContext(), true, "no discovered capability: staging is allowed");
  assert.equal(controller.addContext(fileContext("first")), true);
  assert.equal(controller.addContext(fileContext("second")), true);
  assert.equal(renderer.snapshot?.contextChips.length, 2);
  assert.deepEqual(renderer.snapshot?.contextEffectiveLimit, { maxFiles: 8, maxTotalBytes: 1024 * 1024, scope: "built-in" },
    "with no selection only the governance envelope caps staging");
  assert.equal(renderer.snapshot?.contextAtCap, false);
  // Discovery lands a capability whose wire metadata omitted governed_context (absent is NOT false):
  // staging stays allowed and the selected model's resolved limits now cap the staged set.
  backend.capabilitiesResponse = { status: "OK", engines: [localCapability({ features: { governed_context: undefined } })], workspace_targeting: { available: true, workspace_root: process.cwd() } };
  await controller.handle({ type: "refreshCapabilities" });
  assert.equal(controller.supportsGovernedContext(), true, "absent metadata never denies staging");
  assert.equal(controller.addContext(fileContext("third")), true);
  assert.deepEqual(controller.snapshot().contextEffectiveLimit, { maxFiles: 1, maxTotalBytes: 1024 * 1024, scope: "local_llm" },
    "a selection applies the resolved model-scoped cap");
  assert.equal(controller.snapshot().contextAtCap, true);
  controller.dispose();
});

test("send stays fail-closed: staged context without explicitly advertised governed_context denies dispatch (UIX-020)", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = { status: "OK", engines: [] };
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts(), { current: () => ({ status: "OK", sessions: [] }) });
  const renderer = new Renderer("fail-closed");
  await controller.initialize();
  controller.attach(renderer);
  assert.equal(controller.addContext(fileContext()), true, "pre-discovery staging is allowed");
  backend.capabilitiesResponse = { status: "OK", engines: [localCapability({ features: { governed_context: undefined } })], workspace_targeting: { available: true, workspace_root: process.cwd() } };
  await controller.handle({ type: "refreshCapabilities" });
  await controller.handle({ type: "userPrompt", prompt: "send it" });
  assert.equal(backend.starts.length, 0, "no session starts with unproven governed-context support");
  assert.equal(renderer.snapshot?.banner?.code, "DENIED_CONTEXT_UNSUPPORTED");
  assert.equal(renderer.snapshot?.contextChips.length, 1, "the denial preserves the staged envelope");
  controller.dispose();
});

// --- F3 extension side: forced discovery pushes the completed catalog within the same operation ------

test("ARC-040: a pending forced discovery holds the operation open and pushes the completed catalog without the poll", async () => {
  const backend = new Backend();
  backend.capabilityResponses.push(
    { status: "OK", engines: [] }, // initialize: cold, nothing discovered
    progressiveCatalog(),          // the forced discover serves the still-pending snapshot instantly
    completedCatalog(),            // the daemon's capability-refresh completion resolves the held follow-up
  );
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts(), { current: () => ({ status: "OK", sessions: [] }) });
  const renderer = new Renderer("same-operation");
  controller.attach(renderer);
  await controller.initialize();
  await controller.handle({ type: "discoverEngine" });
  // The discovery operation itself delivered the fresh catalog to the attached webview: no status-poll
  // tick or observed-poll ran between the forced call and the completed broadcast.
  assert.equal(backend.capabilityForceRequests.filter(Boolean).length, 1, "exactly one forced re-probe");
  assert.equal(renderer.snapshot?.capabilities.find(({ id }) => id === "claude")?.availability.state, "available",
    "the completed catalog reached the active webview within the discover operation");
  assert.equal(renderer.snapshot?.banner, undefined, "the pending banner cleared with the completed catalog");
  controller.dispose();
});
