import assert from "node:assert/strict";
import { test } from "node:test";

import { Backend, chat, claudeCapability, EnsureSpy, guardedController, historySession, localCapability, progressiveCatalog, settleUntil } from "./conversationControllerHelpers";

// --- D21 / P1R on-demand engine guard: turn-starting actions ensure; browsing never does -----------

test("first Send calls ensureEngine before start and binds only after the engine is ensured", async () => {
  const backend = new Backend();
  const ensure = new EnsureSpy();
  const controller = guardedController(backend, ensure);
  await controller.initialize();
  assert.equal(ensure.calls, 0, "initialize must not ensure the engine");
  await controller.handle({ type: "userPrompt", prompt: "first" });
  assert.equal(ensure.calls, 1, "the first turn-starting Send ensures the engine");
  assert.equal(backend.starts.length, 1, "start proceeds after a successful ensure");
  assert.equal(controller.snapshot().conversation?.sessionId, "session-1");
  controller.dispose();
});

test("a follow-up turn on the same live conversation also ensures the engine", async () => {
  const backend = new Backend();
  const ensure = new EnsureSpy();
  const controller = guardedController(backend, ensure);
  await controller.initialize();
  await controller.handle({ type: "userPrompt", prompt: "first" });
  backend.emit([chat(1, "user", "first")], "idle");
  await controller.handle({ type: "userPrompt", prompt: "second" });
  assert.equal(ensure.calls, 2, "each turn-starting action ensures the engine");
  assert.deepEqual(backend.turns, ["second"]);
  controller.dispose();
});

test("opening chat, capability load, and history browse never call ensureEngine", async () => {
  const backend = new Backend();
  backend.listResponses.set("driven", {
    status: "OK",
    sessions: [historySession("history-1", "Cold historical title", "terminal")],
  });
  const ensure = new EnsureSpy();
  const controller = guardedController(backend, ensure);
  await controller.initialize(); // opens chat + loads capabilities + lists history
  await controller.refreshObserved(); // an extension poll tick
  await controller.openHistoryConversation("history-1", "history-1-run", "driven"); // cold browse
  await controller.handle({ type: "refreshCapabilities" }); // explicit non-spawn refresh
  assert.equal(ensure.calls, 0, "browse/capability/poll paths are strictly zero-process — no ensure");
  assert.ok(backend.starts.length === 0 && backend.turns.length === 0);
  controller.dispose();
});

test("discoverEngine is the only capability path that may spawn — it ensures then reloads", async () => {
  const backend = new Backend();
  const ensure = new EnsureSpy();
  const controller = guardedController(backend, ensure);
  await controller.initialize();
  const before = backend.capabilityRequests.length;
  await controller.handle({ type: "discoverEngine" });
  assert.equal(ensure.calls, 1, "the discovery affordance ensures the engine");
  assert.ok(backend.capabilityRequests.length > before, "discovery reloads capabilities after a successful ensure");
  controller.dispose();
});

test("explicit Discover AND Refresh route force:true; automatic refresh stays TTL-respecting (UIX-021)", async () => {
  // Every explicit user-driven discovery (Discover/Re-discover and the Refresh action) FORCES a re-probe
  // past the daemon TTL fresh-gate so a catalog recorded while a local runtime was down is not served
  // stale-but-fresh for up to 300 s. Automatic paths (poll self-heal, progressive one-shot) never force.
  const backend = new Backend();
  const ensure = new EnsureSpy();
  const controller = guardedController(backend, ensure);
  await controller.initialize();
  backend.capabilityForceRequests.length = 0; // ignore init-time loads; observe only the two explicit paths
  backend.capabilityRequests.length = 0;
  await controller.handle({ type: "discoverEngine" });
  await controller.handle({ type: "refreshCapabilities" });
  const explicitCalls = backend.capabilityRequests
    .map((refresh, index) => ({ refresh, force: backend.capabilityForceRequests[index] }));
  assert.deepEqual(explicitCalls, [
    { refresh: true, force: true },
    { refresh: true, force: true },
  ], "both explicit discovery actions force a re-probe");
  // A discovering catalog makes the observed poll self-heal reload (refresh:false) and launch the
  // progressive one-shot (refresh:true) — neither may carry the force bit.
  backend.capabilitiesResponse = progressiveCatalog();
  await controller.handle({ type: "refreshCapabilities" }); // land the discovering catalog
  backend.capabilityForceRequests.length = 0;
  backend.capabilityRequests.length = 0;
  await controller.refreshObserved();
  await settleUntil(() => backend.capabilityRequests.filter(Boolean).length >= 1);
  const automaticCalls = backend.capabilityRequests
    .map((refresh, index) => ({ refresh, force: backend.capabilityForceRequests[index] }));
  assert.ok(automaticCalls.length >= 2, "the poll self-heal reload and the progressive one-shot both ran");
  assert.ok(automaticCalls.every((call) => call.force === false), "automatic refresh never forces");
  controller.dispose();
});

test("discoverEngine unblocks the composer immediately from a served snapshot payload (ARC-039/UIX-035)", async () => {
  // The daemon now serves the persisted snapshot instantly on refresh:true (background revalidation).
  // discoverEngine must render a usable composer without waiting for any live probe.
  const backend = new Backend();
  const ensure = new EnsureSpy();
  const controller = guardedController(backend, ensure);
  await controller.initialize();
  // A snapshot-served catalog: every engine already validated, each stamped with probed_at.
  const probedAt = new Date(Date.now() - 2 * 3600 * 1000).toISOString(); // 2h ago
  backend.capabilityResponses.push({
    status: "OK",
    engines: [
      { ...localCapability(), probed_at: probedAt },
      { ...claudeCapability(), probed_at: probedAt },
    ],
    workspace_targeting: { available: true, workspace_root: process.cwd() },
  });
  await controller.handle({ type: "discoverEngine" });
  const snapshot = controller.snapshot();
  // The served snapshot is rendered instantly (no gate/banner) and carries the staleness label.
  assert.equal(snapshot.banner, undefined, "a served snapshot never gates the composer");
  const local = snapshot.capabilities.find((entry) => entry.id === "local_llm");
  assert.ok(local, "the snapshot catalog is served");
  assert.match(local?.snapshotLabel ?? "", /validated \d+h ago/, "the snapshot age labels the entry");
  controller.dispose();
});

test("a live-confirmed catalog clears the snapshot staleness label (UIX-035)", async () => {
  const backend = new Backend();
  const ensure = new EnsureSpy();
  const controller = guardedController(backend, ensure);
  await controller.initialize();
  // First serve a snapshot (labeled), then a live pass with NO probed_at clears the label.
  backend.capabilityResponses.push({
    status: "OK",
    engines: [{ ...localCapability(), probed_at: new Date(Date.now() - 3600 * 1000).toISOString() }],
    workspace_targeting: { available: true, workspace_root: process.cwd() },
  });
  await controller.handle({ type: "discoverEngine" });
  assert.match(controller.snapshot().capabilities[0]?.snapshotLabel ?? "", /validated/);
  backend.capabilitiesResponse = { status: "OK", engines: [localCapability()] }; // live pass, no probed_at
  await controller.handle({ type: "refreshCapabilities" });
  assert.equal(controller.snapshot().capabilities[0]?.snapshotLabel, undefined, "a live pass clears the label");
  controller.dispose();
});
