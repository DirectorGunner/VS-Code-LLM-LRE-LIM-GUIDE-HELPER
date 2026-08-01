import assert from "node:assert/strict";
import test from "node:test";

import { DaemonConnectionState, DaemonConnectionTracker, daemonConnectionLabel, isDaemonConnectionError, shutdownProof, waitForDaemonReady } from "../../extension/src/daemonConnection";

test("connection tracker keeps daemon transport separate from provider readiness", () => {
  const logs: string[] = [];
  let now = 1;
  const tracker = new DaemonConnectionTracker("stopped", (line) => logs.push(line), () => now++);
  tracker.transition("starting", "visible terminal created");
  tracker.transition("connected", "zero\nproviders");
  tracker.transition("connected", "zero\tproviders");
  assert.equal(tracker.snapshot().state, "connected");
  assert.deepEqual(logs, ["daemon connection starting: visible terminal created", "daemon connection connected: zero providers"]);
});

test("readiness polling is bounded, retries failures, and stops on decoded reply", async () => {
  let calls = 0;
  const ready = await waitForDaemonReady(async () => {
    calls += 1;
    if (calls < 3) throw new Error("not yet");
    return { status: "DENIED", code: "CONNECTED_BUT_NOT_READY" };
  }, { attempts: 5, intervalMs: 0, delay: async () => undefined });
  assert.equal(ready, true);
  assert.equal(calls, 3);
});

test("pending readiness cancellation performs no later probe", async () => {
  const controller = new AbortController();
  let calls = 0;
  const ready = await waitForDaemonReady(async () => {
    calls += 1;
    controller.abort();
    throw new Error("not ready");
  }, { attempts: 5, intervalMs: 0, signal: controller.signal, delay: async () => undefined });
  assert.equal(ready, false);
  assert.equal(calls, 1);
});

test("shutdown acceptance and child cleanup remain separate", () => {
  const clean = { status: "OK", children_clean: true, owned_children: 0, approvals: 0, leases: 0, prepared: 0, accepted: 0, pending_acks: 0 };
  assert.deepEqual(shutdownProof(clean), {
    accepted: true, childrenClean: true, recoveryRequired: false,
  });
  assert.deepEqual(shutdownProof({ ...clean, approvals: 1 }), {
    accepted: true, childrenClean: false, recoveryRequired: true,
  });
  assert.deepEqual(shutdownProof({ status: "OK", owned_children: 0 }), {
    accepted: true, childrenClean: false, recoveryRequired: true,
  });
});

test("stopped is labeled daemon off without becoming an error; only unavailable is error-flavored (D21)", () => {
  // The daemon has not been asked to start; report OFF truthfully without styling the normal rest state as failure.
  assert.equal(daemonConnectionLabel({ state: "stopped", changedAt: 1 }), "daemon off");
  assert.equal(isDaemonConnectionError("stopped"), false, "off-at-rest is not an error state");
  assert.equal(isDaemonConnectionError("starting"), false, "starting is a benign transition, not an error");
  assert.equal(isDaemonConnectionError("connected"), false);
  assert.equal(isDaemonConnectionError("unavailable"), true, "unavailable is the sole error-flavored state");

  // `spawning` is surfaced only as a detail of `starting`; the enum values are unchanged.
  assert.equal(daemonConnectionLabel({ state: "starting", detail: "engine spawning process", changedAt: 2 }), "engine spawning");
  assert.equal(daemonConnectionLabel({ state: "starting", changedAt: 2 }), "engine starting");
  assert.equal(daemonConnectionLabel({ state: "connected", changedAt: 3 }), "connected");
  assert.equal(daemonConnectionLabel({ state: "unavailable", changedAt: 4 }), "unavailable");

  // The tracker starts at rest without logging an error transition.
  const logs: string[] = [];
  const tracker = new DaemonConnectionTracker("stopped", (line) => logs.push(line));
  assert.equal(isDaemonConnectionError(tracker.snapshot().state as DaemonConnectionState), false);
  assert.deepEqual(logs, [], "constructing at the stopped rest state logs nothing");
});
