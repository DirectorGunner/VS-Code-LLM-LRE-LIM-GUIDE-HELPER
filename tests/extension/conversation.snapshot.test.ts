import assert from "node:assert/strict";
import { test } from "node:test";

import { CAPABILITY_CACHE_KEY, ConversationController, MementoPort, SnapshotCapabilityReader } from "../../extension/src/conversationController";
import type { CapabilitiesResult } from "../../extension/src/sessionClient";
import { Backend, claudeCapability, localCapability, MemoryMemento, prompts, rootEnvironment } from "./conversationControllerHelpers";

// --- ARC-039: daemon -> C9 snapshot -> memento hydration fallback chain ------------------------------

/** Build a controller whose daemon is DOWN (capabilities always reject), with an injectable C9 snapshot
 * reader and a seeded workspace root, so the bootstrap fallback order is observable. */
function snapshotFallbackController(
  memory: MementoPort,
  snapshotReader: SnapshotCapabilityReader,
  snapshotCalls: string[],
  capabilitiesResponse: CapabilitiesResult | Error = new Error("no control.token (daemon not running?)"),
): ConversationController {
  const backend = new Backend();
  backend.capabilitiesResponse = capabilitiesResponse;
  return new ConversationController(
    memory,
    backend.factory,
    prompts(),
    undefined,
    rootEnvironment("seeded", "D:\\dev\\agent-kaizen"),
    undefined,
    undefined,
    (workspaceRoot) => { snapshotCalls.push(workspaceRoot); return snapshotReader(workspaceRoot); },
  );
}

test("bootstrap falls back daemon -> C9 snapshot when the daemon is down and no memento exists (ARC-039)", async () => {
  const memory = new MemoryMemento();
  const snapshotCalls: string[] = [];
  const probedAt = new Date(Date.now() - 2 * 3600 * 1000).toISOString(); // 2h ago
  const controller = snapshotFallbackController(memory, async () => ({
    status: "OK",
    engines: [
      { ...localCapability(), probed_at: probedAt },
      { ...claudeCapability(), probed_at: probedAt },
    ],
    workspace_targeting: { available: true, workspace_root: "D:\\dev\\agent-kaizen" },
  }), snapshotCalls);
  await controller.initialize();
  const snapshot = controller.snapshot();
  // The C9 persisted snapshot hydrated the composer with the activation workspace root, no DAEMON_UNREACHABLE
  // gate, and the UIX-035 age label / UIX-022 welcome dropdown ("N providers detected") render from it.
  assert.ok(snapshotCalls.length >= 1 && snapshotCalls.every((root) => root === "D:\\dev\\agent-kaizen"), "the snapshot reader is queried with the activation root");
  assert.equal(snapshot.banner, undefined, "a served snapshot never gates the composer at idle rest");
  assert.equal(snapshot.capabilities.length, 2, "both persisted engines hydrate the welcome dropdown");
  assert.equal(snapshot.capabilitiesStale, true, "snapshot-sourced hydration marks the catalog stale");
  assert.equal(snapshot.capabilitiesDiscoverable, undefined, "a hydrated snapshot suppresses the full Discover CTA");
  assert.match(snapshot.capabilities[0]?.snapshotLabel ?? "", /validated \d+h ago/, "each entry carries its age label");
  controller.dispose();
});

test("bootstrap falls back structured daemon denial -> C9 snapshot when no memento exists", async () => {
  const memory = new MemoryMemento();
  const snapshotCalls: string[] = [];
  const controller = snapshotFallbackController(memory, async () => ({
    status: "OK",
    engines: [localCapability(), claudeCapability()],
    workspace_targeting: { available: true, workspace_root: "D:\\dev\\agent-kaizen" },
  }), snapshotCalls, { status: "DENIED", code: "DENIED_SCHEMA_DRIFT", message: "schema drift", engines: [] });
  await controller.initialize();
  const snapshot = controller.snapshot();
  assert.ok(snapshotCalls.length >= 1 && snapshotCalls.every((root) => root === "D:\\dev\\agent-kaizen"));
  assert.equal(snapshot.banner, undefined, "the durable catalog keeps a structured live denial from gating the composer");
  assert.equal(snapshot.capabilities.length, 2);
  assert.equal(snapshot.capabilitiesStale, true);
  assert.equal(snapshot.capabilitiesDiscoverable, undefined);
  controller.dispose();
});

test("bootstrap preserves a structured daemon denial when C9 and memento both have no catalog", async () => {
  const memory = new MemoryMemento();
  const snapshotCalls: string[] = [];
  const controller = snapshotFallbackController(
    memory,
    async () => ({ status: "OK", engines: [] }),
    snapshotCalls,
    { status: "DENIED", code: "DENIED_SCHEMA_DRIFT", message: "schema drift", engines: [] },
  );
  await controller.initialize();
  const snapshot = controller.snapshot();
  assert.ok(snapshotCalls.length >= 1, "C9 is consulted before preserving the live denial");
  assert.equal(snapshot.capabilities.length, 0);
  assert.equal(snapshot.banner?.code, "DENIED_SCHEMA_DRIFT", "a real no-data failure remains visible");
  assert.equal(snapshot.capabilitiesDiscoverable, true);
  controller.dispose();
});

test("bootstrap surfaces exact structured C9 failure after either live failure shape", async () => {
  for (const liveFailure of [
    new Error("no control.token"),
    { status: "DENIED", code: "DENIED_SCHEMA_DRIFT", message: "live schema drift", engines: [] },
  ] satisfies Array<CapabilitiesResult | Error>) {
    const snapshotCalls: string[] = [];
    const controller = snapshotFallbackController(
      new MemoryMemento(),
      async () => ({ status: "ERROR", code: "C9_READ_FAILED", message: "exact C9 failure", engines: [] }),
      snapshotCalls,
      liveFailure,
    );
    await controller.initialize();
    const snapshot = controller.snapshot();
    assert.ok(snapshotCalls.length >= 1, "C9 is consulted after the live failure");
    assert.equal(snapshot.banner?.code, "C9_READ_FAILED");
    assert.equal(snapshot.banner?.message, "exact C9 failure");
    assert.equal(snapshot.capabilities.length, 0);
    controller.dispose();
  }
});

test("bootstrap falls through C9 -> memento when the snapshot is empty (order preserved)", async () => {
  const memory = new MemoryMemento();
  // Seed a last-good memento cache (the extension-local last resort a reinstall would have cleared).
  memory.update(CAPABILITY_CACHE_KEY, { engines: [localCapability()] });
  const snapshotCalls: string[] = [];
  // C9 answers OK but with no persisted engines (workspace never probed) => fall through to the memento.
  const controller = snapshotFallbackController(memory, async () => ({
    status: "OK", engines: [], workspace_targeting: { available: true, workspace_root: "D:\\dev\\agent-kaizen" },
  }), snapshotCalls);
  await controller.initialize();
  const snapshot = controller.snapshot();
  // The observed-poll self-heal may re-run loadCapabilities while the daemon stays down, so C9 can be
  // consulted more than once; every call carries the activation root, and C9 is always tried before the memento.
  assert.ok(snapshotCalls.length >= 1, "C9 is consulted before the memento");
  assert.ok(snapshotCalls.every((root) => root === "D:\\dev\\agent-kaizen"), "every C9 read uses the activation root");
  assert.equal(snapshot.banner, undefined, "the memento cache renders without a gate");
  assert.equal(snapshot.capabilities.length, 1, "the last-resort memento hydrated the composer");
  assert.equal(snapshot.capabilitiesStale, true);
  controller.dispose();
});

test("bootstrap falls through C9 -> memento when the snapshot read fails (transport outage is not a gate)", async () => {
  const memory = new MemoryMemento();
  memory.update(CAPABILITY_CACHE_KEY, { engines: [localCapability()] });
  const snapshotCalls: string[] = [];
  const controller = snapshotFallbackController(
    memory, () => Promise.reject(new Error("pipe absent")), snapshotCalls,
  );
  await controller.initialize();
  const snapshot = controller.snapshot();
  assert.ok(snapshotCalls.length >= 1, "the snapshot read was attempted");
  assert.equal(snapshot.capabilities.length, 1, "a snapshot outage still resolves to the memento cache");
  assert.equal(snapshot.banner, undefined, "a snapshot read outage is not an idle-rest gate");
  controller.dispose();
});

test("bootstrap surfaces DAEMON_UNREACHABLE only when daemon, C9, AND memento all yield nothing", async () => {
  const memory = new MemoryMemento(); // no memento cache
  const snapshotCalls: string[] = [];
  const controller = snapshotFallbackController(memory, async () => ({
    status: "OK", engines: [], workspace_targeting: { available: true, workspace_root: "D:\\dev\\agent-kaizen" },
  }), snapshotCalls);
  await controller.initialize();
  const snapshot = controller.snapshot();
  assert.ok(snapshotCalls.length >= 1, "C9 is consulted before gating");
  assert.equal(snapshot.capabilities.length, 0);
  assert.equal(snapshot.banner?.code, "DAEMON_UNREACHABLE", "with every source empty the composer gates as before");
  assert.equal(snapshot.capabilitiesDiscoverable, true, "the full Discover CTA appears when no snapshot exists");
  controller.dispose();
});

test("the daemon-up path never consults the C9 snapshot reader (no behavior change when the daemon answers)", async () => {
  const memory = new MemoryMemento();
  const snapshotCalls: string[] = [];
  const backend = new Backend(); // daemon answers live
  backend.capabilitiesResponse = { status: "OK", engines: [localCapability()], workspace_targeting: { available: true, workspace_root: "D:\\dev\\agent-kaizen" } };
  const controller = new ConversationController(
    memory, backend.factory, prompts(), undefined, rootEnvironment("seeded", "D:\\dev\\agent-kaizen"),
    undefined, undefined, (workspaceRoot) => { snapshotCalls.push(workspaceRoot); return Promise.resolve({ status: "OK", engines: [] }); },
  );
  await controller.initialize();
  const snapshot = controller.snapshot();
  assert.equal(snapshotCalls.length, 0, "a live daemon answer never triggers the daemon-less snapshot read");
  assert.equal(snapshot.capabilitiesStale ?? false, false, "a live catalog is not marked stale");
  assert.equal(snapshot.capabilities.length, 1);
  controller.dispose();
});

test("shared capability reload reads C9 first and skips the daemon when the snapshot hydrates", async () => {
  const memory = new MemoryMemento();
  const backend = new Backend();
  backend.capabilitiesResponse = { status: "OK", engines: [localCapability()] };
  let snapshotReads = 0;
  const controller = new ConversationController(
    memory, backend.factory, prompts(), undefined, rootEnvironment("seeded", "D:\\dev\\agent-kaizen"),
    undefined, undefined, async () => {
      snapshotReads += 1;
      return { status: "OK", engines: [localCapability(), claudeCapability()] };
    },
  );
  await controller.initialize();
  const liveRequests = backend.capabilityRequests.length;
  await controller.reloadCapabilitiesFromSharedRuntime();
  assert.equal(snapshotReads, 1);
  assert.equal(backend.capabilityRequests.length, liveRequests, "successful C9 hydration does not contact the daemon");
  assert.equal(controller.snapshot().capabilities.length, 2);
  assert.equal(controller.snapshot().capabilitiesStale, true);
  controller.dispose();
});

test("explicit Refresh forces C11-backed snapshot hydration when the daemon is down and a stale catalog already renders", async () => {
  const memory = new MemoryMemento();
  const backend = new Backend();
  backend.capabilitiesResponse = new Error("daemon not running");
  const snapshotCalls: Array<{ root: string; force: boolean }> = [];
  const controller = new ConversationController(
    memory, backend.factory, prompts(), undefined, rootEnvironment("seeded", "D:\\dev\\agent-kaizen"),
    undefined, undefined, async (workspaceRoot, force = false) => {
      snapshotCalls.push({ root: workspaceRoot, force });
      return {
        status: "OK",
        engines: [localCapability({
          models: force
            ? [
                { id: "qwen", label: "Qwen", reasoning_efforts: [] },
                { id: "new-physical-model", label: "New physical model", reasoning_efforts: [] },
              ]
            : [{ id: "qwen", label: "Qwen", reasoning_efforts: [] }],
        })],
        workspace_targeting: { available: true, workspace_root: workspaceRoot },
      };
    },
  );
  await controller.initialize();
  assert.equal(controller.snapshot().capabilities[0]?.models.length, 1, "bootstrap renders the existing persisted catalog");
  await controller.handle({ type: "refreshCapabilities" });
  assert.ok(snapshotCalls.some((call) => call.force), "explicit Refresh requests a new physical model check");
  assert.equal(controller.snapshot().capabilities[0]?.models.length, 2, "the newly reconciled C9 catalog replaces the stale rendered catalog");
  controller.dispose();
});
