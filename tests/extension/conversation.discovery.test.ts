import assert from "node:assert/strict";
import { test } from "node:test";

import { ConversationController } from "../../extension/src/conversationController";
import type { CapabilitiesResult } from "../../extension/src/sessionClient";
import type { HostToWebview, StatusFeedStep } from "../../extension/src/webviewProtocol";
import { Backend, completedCatalog, directTarget, FakeSession, fileContext, localCapability, MemoryMemento, platformCapability, progressiveCatalog, prompts, Renderer, settleUntil } from "./conversationControllerHelpers";

/** Cold-hydrated (C9) local catalog: the target is selectable but not yet proven drivable. */
function coldOllamaCatalog(): CapabilitiesResult {
  const local = platformCapability();
  return {
    status: "OK" as const,
    engines: [local],
    provider_targets: [
      directTarget("ollama", "local_llm", {
        label: "Ollama (DEVROOT managed)",
        transport_id: "ollama",
        drivable: false,
        availability: { state: "degraded" as const, code: "PROVIDER_RUNTIME_SELECTED", message: "Ollama (DEVROOT managed) is selected; start the runtime if needed, then Discover providers." },
        observation: { state: "unavailable" as const, code: "DENIED_OBSERVE_NOT_APPLICABLE", message: "Local runtimes use governed direct transport." },
        models: [{ id: "qwen", label: "Qwen", reasoning_efforts: [] }],
        default_model: undefined,
      }),
    ],
    workspace_targeting: { available: true, workspace_root: process.cwd() },
  };
}

/** Live daemon catalog proving the same target drivable after the forced refresh. */
function liveOllamaCatalog(): CapabilitiesResult {
  const cold = coldOllamaCatalog();
  return {
    ...cold,
    provider_targets: (cold.provider_targets ?? []).map((target) => ({
      ...target,
      drivable: true,
      availability: { state: "available" as const, code: "OK", message: "Ollama endpoint is serving." },
    })),
  };
}

test("UIX-035: Send revalidates a cold local target, dispatches, and exposes a working Stop", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = coldOllamaCatalog();
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  const initial = controller.snapshot();
  assert.equal(initial.selectedProviderTargetId, undefined, "discovery does not silently select Ollama");
  assert.equal(initial.providerTargets?.[0]?.drivable, false);
  assert.equal(initial.composerControls?.controls.service.enabled, true, "the discovered Service remains selectable");
  assert.equal(initial.composerControls?.controls.model.enabled, false, "Model waits for an explicit Service");
  await controller.handle({ type: "profileChange", engine: "local_llm", targetId: "ollama", profile: { platform: "ollama", model: "qwen", permission_mode: "plan", auth_mode: "none" } });
  backend.capabilitiesResponse = liveOllamaCatalog();
  await controller.handle({ type: "userPrompt", prompt: "hello", requestToken: "tok-cold-1" });
  assert.equal(backend.starts.length, 1, "the cold target dispatched after live revalidation proved it drivable");
  assert.equal(backend.starts[0]?.provider_target_id, "ollama");
  assert.equal(controller.snapshot().banner, undefined, "no refusal banner after a successful revalidated dispatch");
  assert.equal(controller.snapshot().turnStop.enabled, true, "the dispatched turn exposes Stop");
  await controller.handle({ type: "interrupt" });
  assert.deepEqual(backend.interrupts, ["run-1"], "Stop interrupts the run created after cold-target revalidation");
  assert.equal(controller.snapshot().turnStop.state, "stopping", "Stop remains latched until terminal proof");
  controller.dispose();
});

test("UIX-035: Send keeps failing closed when live revalidation still reports the target unavailable", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = coldOllamaCatalog();
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({ type: "profileChange", engine: "local_llm", targetId: "ollama", profile: { platform: "ollama", model: "qwen", permission_mode: "plan", auth_mode: "none" } });
  await controller.handle({ type: "userPrompt", prompt: "hello", requestToken: "tok-cold-2" });
  assert.equal(backend.starts.length, 0, "an unproven target never dispatches");
  assert.equal(controller.snapshot().banner?.code, "PROVIDER_RUNTIME_SELECTED", "the live truthful availability is surfaced");
  controller.dispose();
});

test("Chat Stop follows shared engine state even when no conversation turn is active", async () => {
  const backend = new Backend();
  const runningEnvironment = {
    root: { available: true as const, source: "seeded" as const, kaizenRoot: process.cwd(), workspaceRoot: process.cwd() },
    connection: { state: "connected" as const, changedAt: 1 },
    engineStoppable: true,
  };
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts(), undefined, runningEnvironment);
  await controller.initialize();
  assert.equal(controller.snapshot().conversation, null);
  assert.equal(controller.snapshot().turnStop.enabled, true, "idle Chat can stop the same running engine Fleet exposes");
  controller.setEnvironment({ ...runningEnvironment, connection: { state: "stopped", changedAt: 2 }, engineStoppable: false });
  assert.equal(controller.snapshot().turnStop.enabled, false, "Stop greys out when there is no engine to stop");
  controller.dispose();
});

test("stuck-discovery self-heal re-polls while discovering and stops once the engine resolves (CHANGE 1)", async () => {
  const backend = new Backend();
  // Every poll returns the local-first pending catalog until we flip it to the completed one.
  backend.capabilitiesResponse = progressiveCatalog();
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts(), { current: () => ({ status: "OK", sessions: [] }) });
  const renderer = new Renderer("stuck");
  controller.attach(renderer);
  await controller.initialize();
  assert.equal(controller.snapshot().banner?.code, "CAPABILITY_DISCOVERY_PENDING");
  const afterInit = backend.capabilityRequests.length;

  // A later poll while still discovering must re-load capabilities (refresh:false local self-heal),
  // NOT sit on the placeholder forever.
  await controller.refreshObserved();
  assert.ok(backend.capabilityRequests.length > afterInit, "a discovering poll re-loads capabilities");
  assert.equal(controller.snapshot().banner?.code, "CAPABILITY_DISCOVERY_PENDING", "still pending, still re-polling");

  // The daemon's background probe finally publishes the resolved catalog; the next poll heals the composer.
  backend.capabilitiesResponse = completedCatalog();
  await controller.refreshObserved();
  await settleUntil(() => controller.snapshot().capabilities.find(({ id }) => id === "claude")?.availability.state === "available");
  assert.equal(controller.snapshot().banner, undefined, "the placeholder clears once the engine resolves");
  const resolvedPolls = backend.capabilityRequests.length;

  // Once resolved, a further poll no longer forces a reload (predicate no longer trips).
  await controller.refreshObserved();
  assert.equal(backend.capabilityRequests.length, resolvedPolls, "a resolved catalog stops the self-heal re-poll");
  controller.dispose();
});

test("the progressive-refresh latch re-arms so a later discovery can launch a fresh heavy pass (CHANGE 1)", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = progressiveCatalog();
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts(), { current: () => ({ status: "OK", sessions: [] }) });
  controller.attach(new Renderer("latch"));
  await controller.initialize();
  // initialize's progressive pass and its re-arm settle; count the heavy (refresh:true) requests so far.
  await settleUntil(() => backend.capabilityRequests.filter(Boolean).length >= 1);
  const firstHeavy = backend.capabilityRequests.filter(Boolean).length;

  // A later poll that finds pending must be able to launch ANOTHER heavy refresh (latch re-armed in finally).
  await controller.refreshObserved();
  await settleUntil(() => backend.capabilityRequests.filter(Boolean).length > firstHeavy);
  assert.ok(backend.capabilityRequests.filter(Boolean).length > firstHeavy, "a re-armed latch launches a fresh heavy refresh");
  controller.dispose();
});

test("statusFeed diffing folds only forwarded steps and filters foreign turn scopes (CHANGE 3)", async () => {
  const backend = new Backend();
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  const renderer = new Renderer("feed");
  controller.attach(renderer);
  await controller.initialize();
  // Drive a turn so the active run id is run-1 (FakeSession's default).
  await controller.handle({ type: "userPrompt", prompt: "go" });
  assert.equal(controller.snapshot().conversation?.agentRunId, "run-1");

  const shared: StatusFeedStep[] = [
    { seq: 3, scope: "capability-refresh", stage: "snapshot", state: "start", code: "IN_PROGRESS" },
    { seq: 4, scope: "capability-refresh", stage: "snapshot", state: "finish", code: "OK", elapsedMs: 12 },
  ];
  const mixedTurns: StatusFeedStep[] = [
    { seq: 5, scope: "turn:run-1", stage: "envelope", state: "finish", code: "OK", elapsedMs: 1 },
    { seq: 6, scope: "turn:other-run", stage: "envelope", state: "finish", code: "OK", elapsedMs: 1 },
  ];
  controller.ingestStatusFeed(shared);
  controller.ingestStatusFeed(mixedTurns);

  const feed = controller.snapshot().statusFeed ?? [];
  assert.deepEqual(feed.map((step) => step.seq), [3, 4, 5], "shared steps and this run's turn steps fold in; foreign turn dropped");
  // The incremental HvStatusFeed arms mirror exactly the relevant steps (no foreign turn scope leaks).
  const armed = renderer.messages.filter((message): message is Extract<HostToWebview, { type: "statusFeed" }> => message.type === "statusFeed");
  assert.deepEqual(armed.flatMap((message) => message.steps.map((step) => step.seq)), [3, 4, 5]);
  controller.dispose();
});

test("a completed capability-refresh scope in the status feed reloads capabilities immediately (CHANGE 3)", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = progressiveCatalog();
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts(), { current: () => ({ status: "OK", sessions: [] }) });
  const renderer = new Renderer("belt");
  controller.attach(renderer);
  await controller.initialize();
  await settleUntil(() => controller.snapshot().banner?.code === "CAPABILITY_DISCOVERY_PENDING");
  backend.capabilitiesResponse = completedCatalog();
  const before = backend.capabilityRequests.length;
  // A capability-refresh completion step is the belt to CHANGE 1's suspenders: reload right away.
  controller.ingestStatusFeed([{ seq: 9, scope: "capability-refresh", stage: "completion", state: "finish", code: "OK", elapsedMs: 5 }]);
  await settleUntil(() => backend.capabilityRequests.length > before);
  await settleUntil(() => controller.snapshot().capabilities.find(({ id }) => id === "claude")?.availability.state === "available");
  // ARC-040: the completion step alone pushed the fresh catalog to the attached webview — no poll tick ran.
  await settleUntil(() => renderer.snapshot?.capabilities.find(({ id }) => id === "claude")?.availability.state === "available");
  controller.dispose();
});

test("staging metadata and atCap truthfulness land in the snapshot (CHANGE 4)", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = { status: "OK", engines: [localCapability({ features: { governed_context: true } })], workspace_targeting: { available: true, workspace_root: process.cwd() } };
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  controller.attach(new Renderer("staging"));
  await controller.initialize();

  const imported = fileContext("only-file");
  imported.importedFrom = "D:/external/source/app.ts";
  assert.equal(controller.addContext(imported), true);
  const chip = controller.snapshot().contextChips.find((entry) => entry.id === "only-file");
  assert.ok(chip, "the staged file surfaces as a chip");
  assert.equal(chip?.tokensEstimate, 3, "the token estimate rides the chip view");
  assert.equal(chip?.absolutePath, "/abs/src/app.ts", "the absolute path rides the chip view for hover");
  assert.equal(chip?.importedFrom, "D:/external/source/app.ts", "the explicit external origin rides only the tooltip view");
  assert.equal(chip?.modifiedAt, 1_700_000_000_000, "the modified instant rides the chip view for hover");
  assert.equal(controller.snapshot().contextAtCap, false, "one of eight references is not at cap");

  // Fill to the authoritative CONTEXT_REF_LIMIT (8) and confirm atCap becomes truthful.
  for (let index = 1; index < 8; index += 1) assert.equal(controller.addContext(fileContext(`fill-${index}`)), true);
  assert.equal(controller.snapshot().contextChips.length, 8);
  assert.equal(controller.snapshot().contextAtCap, true, "eight references trips the authoritative cap notice");
  controller.dispose();
});
