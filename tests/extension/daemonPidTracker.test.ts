/**
 * Cross-activation adoption, authenticated (CODEX A-05, node:test, no vscode, no real process).
 *
 * The pre-fix module decided from a persisted `{pid, workspaceRoot}` plus an OS probe that read the
 * process command line and matched `/kaizen\.py/` and `/daemon\s+run/` against it — and then killed
 * that pid. Three things were wrong with that and A-05 removes all three: a command line is not an
 * authenticated proof (a venv launcher pair does not even show the same one), the record was
 * persisted at spawn time before anything had authenticated it, and no record of any kind may
 * authorize terminating a process. What remains is a decision over an ENGINE-SUPPLIED identity —
 * pid, nonce, and workspace root from a `status` reply — with no kill path at all.
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import * as tracker from "../../extension/src/daemonPidTracker";
import {
  DaemonPidRecord,
  DaemonPidStore,
  EngineIdentity,
  adoptPriorDaemon,
  authenticateEngineIdentity,
} from "../../extension/src/daemonPidTracker";

interface Harness {
  store: DaemonPidStore;
  record: DaemonPidRecord | undefined;
  writes: DaemonPidRecord[];
  clears: number;
}

function harness(record?: DaemonPidRecord): Harness {
  const state: Harness = { store: undefined as unknown as DaemonPidStore, record, writes: [], clears: 0 };
  state.store = {
    read: () => state.record,
    write: (written) => { state.writes.push(written); state.record = written; },
    clear: () => { state.clears += 1; state.record = undefined; },
  };
  return state;
}

const proven: EngineIdentity = { pid: 100, nonce: "engine-nonce-1" };

test("the module exports no kill surface at all (cross-activation force-kill is removed)", () => {
  const names = Object.keys(tracker);
  assert.ok(!names.some((name) => /kill|reap|terminate/i.test(name)), `unexpected termination export: ${names}`);
});

test("an authenticated engine matching the persisted pid AND nonce is adopted", () => {
  const state = harness({ pid: 100, workspaceRoot: "D:/ws", nonce: "engine-nonce-1" });
  assert.deepEqual(adoptPriorDaemon(state.store, "D:/ws", proven), { action: "adopt", pid: 100, nonce: "engine-nonce-1" });
  assert.equal(state.clears, 0, "an adoptable engine's record is retained");
  assert.deepEqual(state.writes, [], "an already-authenticated record needs no rewrite");
});

test("a legacy record with no nonce is UPGRADED after authenticated proof, never adopted blindly", () => {
  // The record a prior extension version persisted carries no nonce. A-05 permits upgrading it once
  // the engine has proven the same pid, and nothing else.
  const state = harness({ pid: 100, workspaceRoot: "D:/ws" } as DaemonPidRecord);
  assert.deepEqual(adoptPriorDaemon(state.store, "D:/ws", proven), { action: "upgraded", pid: 100, nonce: "engine-nonce-1" });
  assert.deepEqual(state.writes, [{ pid: 100, workspaceRoot: "D:/ws", nonce: "engine-nonce-1" }]);
});

test("a legacy record whose pid the engine does not confirm is cleared, not upgraded", () => {
  const state = harness({ pid: 999, workspaceRoot: "D:/ws" } as DaemonPidRecord);
  assert.deepEqual(adoptPriorDaemon(state.store, "D:/ws", proven), { action: "none" });
  assert.equal(state.clears, 1);
  assert.deepEqual(state.writes, []);
});

test("PID reuse: the same pid with a different nonce is a different engine and is never adopted", () => {
  const state = harness({ pid: 100, workspaceRoot: "D:/ws", nonce: "engine-nonce-0" });
  assert.deepEqual(adoptPriorDaemon(state.store, "D:/ws", proven), { action: "none" });
  assert.equal(state.clears, 1, "a superseded record is dropped");
});

test("a stale pid is never adopted even when the nonce happens to match", () => {
  const state = harness({ pid: 4242, workspaceRoot: "D:/ws", nonce: "engine-nonce-1" });
  assert.deepEqual(adoptPriorDaemon(state.store, "D:/ws", proven), { action: "none" });
  assert.equal(state.clears, 1);
});

test("no authenticated identity means no decision: the record is left alone and nothing is adopted", () => {
  // Nothing answered `status`, or the reply failed authentication. The record authorizes nothing at
  // all now that force-kill is gone, so a transport outage must not cost the next activation its hint.
  const state = harness({ pid: 100, workspaceRoot: "D:/ws", nonce: "engine-nonce-1" });
  assert.deepEqual(adoptPriorDaemon(state.store, "D:/ws", undefined), { action: "none" });
  assert.equal(state.clears, 0, "an unproven engine is not evidence the record is stale");
  assert.deepEqual(state.writes, []);
});

test("a record for a different workspace root is cleared and ignored", () => {
  const state = harness({ pid: 100, workspaceRoot: "D:/other", nonce: "engine-nonce-1" });
  assert.deepEqual(adoptPriorDaemon(state.store, "D:/ws", proven), { action: "none" });
  assert.equal(state.clears, 1);
});

test("on Windows a record whose root differs only by casing still identifies this workspace", { skip: process.platform !== "win32" }, () => {
  const state = harness({ pid: 100, workspaceRoot: "D:/Ws", nonce: "engine-nonce-1" });
  assert.deepEqual(adoptPriorDaemon(state.store, "d:/ws", proven), { action: "adopt", pid: 100, nonce: "engine-nonce-1" });
  assert.equal(state.clears, 0);
});

test("no persisted record is a clean no-op", () => {
  const state = harness(undefined);
  assert.deepEqual(adoptPriorDaemon(state.store, "D:/ws", proven), { action: "none" });
  assert.equal(state.clears, 0, "there is nothing to clear");
});

test("a malformed persisted pid is cleared and never adopted", () => {
  for (const pid of [0, -1, 1.5, Number.NaN]) {
    const state = harness({ pid, workspaceRoot: "D:/ws", nonce: "engine-nonce-1" });
    assert.deepEqual(adoptPriorDaemon(state.store, "D:/ws", { pid, nonce: "engine-nonce-1" }), { action: "none" }, `pid ${pid}`);
    assert.equal(state.clears, 1);
  }
});

test("authentication requires status OK plus pid, nonce, and THIS workspace root", () => {
  const ok = { status: "OK", pid: 100, nonce: "engine-nonce-1", workspace_root: "D:/ws" };
  assert.deepEqual(authenticateEngineIdentity(ok, "D:/ws"), proven);
  const refusals: Array<[string, Record<string, unknown>]> = [
    ["status not OK", { ...ok, status: "DENIED" }],
    ["no status", { pid: 100, nonce: "n", workspace_root: "D:/ws" }],
    ["missing pid", { ...ok, pid: undefined }],
    ["non-integer pid", { ...ok, pid: 1.5 }],
    ["non-positive pid", { ...ok, pid: 0 }],
    ["missing nonce", { ...ok, nonce: undefined }],
    ["blank nonce", { ...ok, nonce: "   " }],
    ["non-string nonce", { ...ok, nonce: 7 }],
    ["missing workspace root", { ...ok, workspace_root: undefined }],
    ["another workspace's engine", { ...ok, workspace_root: "D:/other" }],
  ];
  for (const [label, reply] of refusals) {
    assert.equal(authenticateEngineIdentity(reply, "D:/ws"), undefined, `${label} must not authenticate`);
  }
});

test("workspace-root authentication tolerates separator and (on Windows) case differences", () => {
  // The engine reports `str(Path)` — backslashes on Windows — while VS Code reports uri.fsPath.
  const reply = { status: "OK", pid: 100, nonce: "engine-nonce-1", workspace_root: "D:\\ws\\" };
  // Separator and trailing-slash normalization is platform-INDEPENDENT in canonicalRoot; only the
  // `.toLowerCase()` is gated on win32. This fixture differs by separators and a trailing slash and
  // not by case, so it must authenticate on every platform. Branching the expectation on
  // process.platform asserted a POSIX refusal that the code correctly never performs, which is why
  // this passed on Windows and failed on the Ubuntu runner. The case-difference variant is covered
  // separately by the win32-skipped test above.
  assert.deepEqual(authenticateEngineIdentity(reply, "D:/ws"), proven);
});
