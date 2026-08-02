/**
 * SessionReadClient tests (node:test, no vscode, no real Python/socket). Proves the ARC-070
 * read boundary: automatic list/digest/timeline polls are loopback-only, while
 * explicit history, event, and model-I/O reads may use one bounded CLI subprocess:
 *   - automatic polls without a token fail cold without invoking the CLI;
 *   - explicit reads without a token invoke their bounded C7/C8/C10 CLI route;
 *   - token + reachable => loopback session/list and session/model-io answer, CLI is never touched;
 *   - token + unreachable => automatic polls propagate while explicit reads fall back to C7/C8;
 *   - non-fallback-eligible structured DENIED replies resolve without invoking the CLI;
 *   - the returned object is the byte-identical loopback shape (thread_rating, rating_updated_at, runs,
 *     resumable, fidelity fields) so SessionIndex/historyModel consumers are unchanged.
 *
 * The loopback and cliRead seams are injected, so no real transport or process runs.
 */

import assert from "node:assert/strict";
import * as fs from "node:fs";
import * as path from "node:path";
import { test } from "node:test";

import { kaizenRead } from "../../extension/src/kaizenCli";
import { DaemonUnreachable, LoopbackResponse } from "../../extension/src/protocol";
import { SessionReadClient, SessionReadDeps } from "../../extension/src/sessionReadClient";

/** One canned loopback session/list reply carrying every fidelity field a consumer expects to pass through. */
function listReply(source: "loopback" | "cli"): Record<string, unknown> {
  return {
    status: "OK",
    source, // a marker proving WHICH path served the read; not part of the wire contract.
    sessions: [{
      session_id: "session-1",
      controller: "driven",
      latest_run_id: "run-1",
      latest_run_state: "idle",
      thread_rating: "excellent",
      rating_updated_at: "2026-07-20T12:00:00+00:00",
      resumable: true,
      runs: [{ id: "run-1", engine: "local_llm", terminal: false, turn_state: "idle" }],
    }],
  };
}

interface Harness {
  deps: SessionReadDeps;
  loopbackCalls: Array<{ op: string; args: Record<string, unknown>; timeoutMs?: number }>;
  cliCalls: string[][];
}

interface HarnessOptions {
  hasToken: boolean;
  loopback?: (op: string, args: Record<string, unknown>) => Promise<LoopbackResponse>;
  cliRead?: (args: string[]) => Promise<Record<string, unknown>>;
}

/** Build injected read dependencies; loopback and cliRead default to path markers so tests see routing. */
function harness(options: HarnessOptions): Harness {
  const state: Harness = { deps: undefined as unknown as SessionReadDeps, loopbackCalls: [], cliCalls: [] };
  state.deps = {
    kaizenRoot: "D:/repo",
    python: () => "D:/venv/python.exe",
    hasToken: () => options.hasToken,
    loopback: (op, args, timeoutMs) => {
      state.loopbackCalls.push({ op, args, timeoutMs });
      return (options.loopback ?? ((operation) => Promise.resolve({ status: "OK", source: "loopback", op: operation })))(op, args);
    },
    cliRead: (args) => {
      state.cliCalls.push(args);
      return (options.cliRead ?? (() => Promise.resolve({ status: "OK", source: "cli" })))(args);
    },
  };
  return state;
}

test("kaizenRead preserves structured stderr only for a failed process", async (t) => {
  const tempRoot = process.env.KAIZEN_TEST_TEMP_ROOT;
  assert.ok(tempRoot, "the extension test harness must provide its D-drive temp root");
  const root = fs.mkdtempSync(path.join(tempRoot, "kaizen-cli-"));
  t.after(() => fs.rmSync(root, { recursive: true, force: false }));
  const script = path.join(root, "kaizen.py");
  fs.writeFileSync(
    script,
    'process.stderr.write(JSON.stringify({status:"DENIED",code:"DENIED_SCHEMA_DRIFT",message:"schema drift"}));process.exitCode=1;',
  );
  const result = await kaizenRead(root, process.execPath, ["session-list"]);
  assert.deepEqual(result, { status: "DENIED", code: "DENIED_SCHEMA_DRIFT", message: "schema drift" });
  fs.writeFileSync(
    script,
    'process.stderr.write("warning before denial\\n"+JSON.stringify({status:"DENIED",code:"DENIED_SCHEMA_DRIFT",message:"schema drift"},null,2));process.exitCode=1;',
  );
  const prefixed = await kaizenRead(root, process.execPath, ["session-list"]);
  assert.deepEqual(prefixed, { status: "DENIED", code: "DENIED_SCHEMA_DRIFT", message: "schema drift" });
  fs.writeFileSync(
    script,
    'process.stdout.write(JSON.stringify({status:"OK",source:"stdout"}));process.stderr.write(JSON.stringify({status:"DENIED",code:"DENIED_SCHEMA_DRIFT",source:"stderr"}));process.exitCode=1;',
  );
  const conflict = await kaizenRead(root, process.execPath, ["session-list"]);
  assert.deepEqual(conflict, { status: "DENIED", code: "DENIED_SCHEMA_DRIFT", source: "stderr" });
  fs.writeFileSync(script, 'process.stdout.write(JSON.stringify({status:"OK",source:"partial-stdout"}));process.exitCode=1;');
  await assert.rejects(kaizenRead(root, process.execPath, ["session-list"]), /no JSON from kaizen\.py session-list/);
  fs.writeFileSync(script, 'process.stderr.write(JSON.stringify({status:"OK",source:"unrelated-stderr"}));');
  await assert.rejects(kaizenRead(root, process.execPath, ["session-list"]), /no JSON from kaizen\.py session-list/);
});

test("no token => the CLI C7 session-list read is invoked directly (loopback never touched)", async () => {
  const state = harness({ hasToken: false, cliRead: () => Promise.resolve(listReply("cli")) });
  const client = new SessionReadClient(state.deps);
  const result = await client.list({ controller: "driven", limit: 50 });
  assert.equal(result.source, "cli");
  assert.equal(state.loopbackCalls.length, 0, "with no token the loopback is never attempted");
  assert.deepEqual(state.cliCalls, [["session-list", "--controller", "driven", "--limit", "50"]]);
});

test("token + reachable => loopback session/list answers and the CLI is never invoked", async () => {
  const state = harness({ hasToken: true, loopback: () => Promise.resolve(listReply("loopback")) });
  const client = new SessionReadClient(state.deps);
  const result = await client.list({ controller: "driven" });
  assert.equal(result.source, "loopback");
  assert.equal(state.cliCalls.length, 0, "a reachable loopback serves the read with zero CLI processes");
  assert.deepEqual(state.loopbackCalls.map(({ op, args }) => ({ op, args })), [
    { op: "session/list", args: { controller: "driven" } },
  ]);
  assert.equal(state.loopbackCalls[0].timeoutMs, 10_000, "reads use the bounded 10s read timeout");
});

test("token + unreachable => the read falls back to the CLI C7 session-list read", async () => {
  const state = harness({
    hasToken: true,
    loopback: () => Promise.reject(new DaemonUnreachable("no control.token (daemon not running?)")),
    cliRead: () => Promise.resolve(listReply("cli")),
  });
  const client = new SessionReadClient(state.deps);
  const result = await client.list({});
  assert.equal(result.source, "cli", "a transport outage falls back to the pure CLI read");
  assert.equal(state.loopbackCalls.length, 1, "loopback is attempted exactly once before falling back");
  assert.deepEqual(state.cliCalls, [["session-list"]]);
});

test("a structured DENIED loopback reply resolves and never falls back to the CLI", async () => {
  const state = harness({
    hasToken: true,
    loopback: () => Promise.resolve({ status: "DENIED", code: "DENIED_SESSION_LIST_INVALID" }),
  });
  const client = new SessionReadClient(state.deps);
  const result = await client.list({});
  assert.equal(result.status, "DENIED");
  assert.equal(result.code, "DENIED_SESSION_LIST_INVALID");
  assert.equal(state.cliCalls.length, 0, "a DENIED answer is a real reply, not a transport outage");
});

/**
 * The exact legacy write-gate codes (memo D-06). A pre-gate-removal engine answered `session/model-io`
 * and `session/provider-io` with its *write* gate instead of reading, so a client meeting that build must
 * retry through the byte-identical CLI read rather than surface a gate error over readable history.
 */
const LEGACY_WRITE_GATE_CODES = [
  "DENIED_PROVIDER_IO_PERSISTENCE",
  "DENIED_MODEL_IO_PERSISTENCE",
  "DENIED_MODEL_IO_INTEGRITY",
];

/**
 * Genuine per-request read faults that must RESOLVE. The first three are the memo's named proof set; the
 * fourth is a synthetic near-miss that exists only here, proving the rule matches the code exactly rather
 * than by prefix — a `startsWith` rule would swallow every one of these and spend a subprocess
 * reproducing the identical denial.
 */
const READ_FAULT_CODES = [
  "DENIED_MODEL_IO_NOT_FOUND",
  "DENIED_PROVIDER_IO_READ_CURSOR",
  "DENIED_PROVIDER_IO_READ_LIMIT",
  "DENIED_MODEL_IO_PERSISTENCE_SCAN",
];

test("each exact legacy write-gate code falls the model-I/O read back to the C8 CLI read", async () => {
  for (const code of LEGACY_WRITE_GATE_CODES) {
    const state = harness({
      hasToken: true,
      loopback: () => Promise.resolve({ status: "DENIED", code, persistence_code: "DENIED_MODEL_IO_INTEGRITY" }),
      cliRead: () => Promise.resolve({ status: "OK", source: "cli", entries: [] }),
    });
    const result = await new SessionReadClient(state.deps).modelIo("run-1");
    assert.equal(result.source, "cli", `${code} is a write gate answering a read; retry through the CLI read`);
    assert.equal(state.loopbackCalls.length, 1, `${code} attempts the loopback exactly once before falling back`);
    assert.deepEqual(state.cliCalls, [["session-model-io", "--agent-run-id", "run-1", "--limit", "100"]]);
  }
});

test("a genuine per-request read denial resolves unchanged and spends no CLI subprocess", async () => {
  for (const code of READ_FAULT_CODES) {
    const state = harness({
      hasToken: true,
      loopback: () => Promise.resolve({ status: "DENIED", code, required_action: "correct the read request" }),
    });
    const result = await new SessionReadClient(state.deps).modelIo("run-1");
    assert.deepEqual(result, { status: "DENIED", code, required_action: "correct the read request" });
    assert.equal(state.cliCalls.length, 0, `${code} is a real answer; the CLI read would only reproduce it`);
  }
});

test("the fallback is keyed on the denial code, not on the operation, so version skew cannot outrun it", async () => {
  const state = harness({
    hasToken: true,
    loopback: () => Promise.resolve({ status: "DENIED", code: "DENIED_MODEL_IO_PERSISTENCE" }),
    cliRead: () => Promise.resolve(listReply("cli")),
  });
  const result = await new SessionReadClient(state.deps).list({ controller: "driven" });
  assert.equal(result.source, "cli", "the client cannot enumerate which reads an older build gated");
  assert.deepEqual(state.loopbackCalls.map(({ op }) => op), ["session/list"]);
  assert.deepEqual(state.cliCalls, [["session-list", "--controller", "driven"]]);
});

/**
 * D-06's durable fix: the engine publishes `fallback_eligible` on the denial envelope, computed from the same
 * classification the C8 read performs, and the client keys on it. The exact-code list above stays only for
 * engine builds that predate the field — which is precisely the version skew the fallback exists for.
 */
test("an engine-published fallback_eligible denial falls back on a code the client has never heard of", async () => {
  const state = harness({
    hasToken: true,
    loopback: () => Promise.resolve({
      status: "DENIED",
      code: "DENIED_MODEL_IO_FUTURE_WRITE_GATE",
      domain: "model_provider_writes",
      invariants: [{ invariant: "model_io_integrity", violations: 3 }],
      fallback_eligible: true,
    }),
    cliRead: () => Promise.resolve({ status: "OK", source: "cli", entries: [] }),
  });
  const result = await new SessionReadClient(state.deps).modelIo("run-1");
  assert.equal(result.source, "cli", "a gate code added after this client shipped keeps its fallback");
  assert.deepEqual(state.cliCalls, [["session-model-io", "--agent-run-id", "run-1", "--limit", "100"]]);
});

test("an engine-published fallback_eligible:false denial resolves even when its code is on the legacy list", async () => {
  for (const code of LEGACY_WRITE_GATE_CODES) {
    const state = harness({
      hasToken: true,
      loopback: () => Promise.resolve({ status: "DENIED", code, fallback_eligible: false }),
    });
    const result = await new SessionReadClient(state.deps).modelIo("run-1");
    assert.deepEqual(result, { status: "DENIED", code, fallback_eligible: false });
    assert.equal(state.cliCalls.length, 0, `${code} labelled per-request spends no subprocess reproducing it`);
  }
});

test("a denial carrying no fallback_eligible field still falls back on the exact legacy codes", async () => {
  const gate = harness({
    hasToken: true,
    loopback: () => Promise.resolve({ status: "DENIED", code: "DENIED_MODEL_IO_INTEGRITY" }),
    cliRead: () => Promise.resolve({ status: "OK", source: "cli", entries: [] }),
  });
  assert.equal((await new SessionReadClient(gate.deps).modelIo("run-1")).source, "cli");
  const fault = harness({
    hasToken: true,
    loopback: () => Promise.resolve({ status: "DENIED", code: "DENIED_MODEL_IO_NOT_FOUND" }),
  });
  await new SessionReadClient(fault.deps).modelIo("run-1");
  assert.equal(fault.cliCalls.length, 0, "the pre-field build's read faults still resolve unchanged");
});

test("a non-boolean fallback_eligible is not trusted; the exact legacy codes still decide", async () => {
  const state = harness({
    hasToken: true,
    loopback: () => Promise.resolve({ status: "DENIED", code: "DENIED_MODEL_IO_NOT_FOUND", fallback_eligible: "yes" }),
  });
  const result = await new SessionReadClient(state.deps).modelIo("run-1");
  assert.equal(result.code, "DENIED_MODEL_IO_NOT_FOUND");
  assert.equal(state.cliCalls.length, 0, "a malformed label falls through to the closed code list, not to true");
});

test("a non-transport loopback error propagates without a CLI fallback", async () => {
  const boom = new Error("unexpected local failure");
  const state = harness({ hasToken: true, loopback: () => Promise.reject(boom) });
  const client = new SessionReadClient(state.deps);
  await assert.rejects(client.list({}), boom);
  assert.equal(state.cliCalls.length, 0, "only DaemonUnreachable triggers the CLI fallback");
});

test("session/list fidelity fields pass through byte-identically for historyModel consumers", async () => {
  const state = harness({ hasToken: true, loopback: () => Promise.resolve(listReply("loopback")) });
  const client = new SessionReadClient(state.deps);
  const result = await client.list({});
  const session = (result.sessions as Array<Record<string, unknown>>)[0];
  assert.deepEqual(session, {
    session_id: "session-1",
    controller: "driven",
    latest_run_id: "run-1",
    latest_run_state: "idle",
    thread_rating: "excellent",
    rating_updated_at: "2026-07-20T12:00:00+00:00",
    resumable: true,
    runs: [{ id: "run-1", engine: "local_llm", terminal: false, turn_state: "idle" }],
  });
});

test("digest and timeline automatic polls use exact loopback args and never invoke CLI", async () => {
  const live = harness({ hasToken: true });
  await new SessionReadClient(live.deps).pollDigest();
  await new SessionReadClient(live.deps).pollTimeline("session-1");
  assert.deepEqual(live.loopbackCalls.map(({ op, args }) => ({ op, args })), [
    { op: "session/digest", args: {} },
    { op: "session/timeline", args: { session_id: "session-1" } },
  ]);
  assert.equal(live.cliCalls.length, 0, "a reachable loopback serves both poll reads with zero processes");
});

test("repeated cold automatic polls make zero CLI calls and one explicit history refresh makes one", async () => {
  const state = harness({ hasToken: false, cliRead: () => Promise.resolve(listReply("cli")) });
  const client = new SessionReadClient(state.deps);
  for (let index = 0; index < 3; index += 1) {
    await assert.rejects(client.pollList({ limit: 1_000 }), DaemonUnreachable);
    await assert.rejects(client.pollDigest(), DaemonUnreachable);
    await assert.rejects(client.pollTimeline("session-1"), DaemonUnreachable);
  }
  assert.equal(state.loopbackCalls.length, 0);
  assert.equal(state.cliCalls.length, 0, "automatic cold polling never invokes the CLI");
  assert.equal((await client.list({ limit: 1_000 })).source, "cli");
  assert.deepEqual(state.cliCalls, [["session-list", "--limit", "1000"]]);
});

test("automatic polls propagate loopback transport loss without a CLI fallback", async () => {
  const state = harness({
    hasToken: true,
    loopback: () => Promise.reject(new DaemonUnreachable("pipe absent")),
  });
  const client = new SessionReadClient(state.deps);
  await assert.rejects(client.pollList(), DaemonUnreachable);
  await assert.rejects(client.pollDigest(), DaemonUnreachable);
  await assert.rejects(client.pollTimeline("session-1"), DaemonUnreachable);
  assert.deepEqual(state.loopbackCalls.map(({ op }) => op), ["session/list", "session/digest", "session/timeline"]);
  assert.equal(state.cliCalls.length, 0);
});

test("durable event browse uses exact loopback session/events args or direct C10 args", async () => {
  const live = harness({ hasToken: true });
  const direct = harness({ hasToken: false });
  await new SessionReadClient(live.deps).eventsOnce("run-1", 17, 250);
  await new SessionReadClient(direct.deps).eventsOnce("run-1", 17, 250);
  assert.deepEqual(live.loopbackCalls.map(({ op, args }) => ({ op, args })), [{
    op: "session/events", args: { agent_run_id: "run-1", since: 17, wait: 0, limit: 250 },
  }]);
  assert.equal(live.cliCalls.length, 0);
  assert.equal(direct.loopbackCalls.length, 0);
  assert.deepEqual(direct.cliCalls, [[
    "session-events-read", "--agent-run-id", "run-1", "--since", "17", "--limit", "250",
  ]]);
});

test("durable event browse falls back to C10 only on a loopback transport outage", async () => {
  const state = harness({
    hasToken: true,
    loopback: () => Promise.reject(new DaemonUnreachable("pipe absent")),
  });
  await new SessionReadClient(state.deps).eventsOnce("run-1");
  assert.deepEqual(state.loopbackCalls.map(({ op }) => op), ["session/events"]);
  assert.deepEqual(state.cliCalls, [[
    "session-events-read", "--agent-run-id", "run-1", "--since", "0", "--limit", "500",
  ]]);
});

test("model-I/O browse routes C8 loopback-first-if-token with the exact loopback arg shape", async () => {
  const state = harness({ hasToken: true, loopback: () => Promise.resolve({ status: "OK", source: "loopback", entries: [] }) });
  const client = new SessionReadClient(state.deps);
  await client.modelIo("run-1", "io-9", 25);
  await client.modelIoChunk("run-1", "io-9", 2);
  assert.equal(state.cliCalls.length, 0);
  assert.deepEqual(state.loopbackCalls.map(({ op, args }) => ({ op, args })), [
    { op: "session/model-io", args: { agent_run_id: "run-1", limit: 25, after_id: "io-9" } },
    { op: "session/model-io", args: { agent_run_id: "run-1", model_io_id: "io-9", index: 2 } },
  ]);
});

test("model-I/O browse with no token reads C8 directly with CLI flags mirroring the loopback args", async () => {
  const state = harness({ hasToken: false, cliRead: () => Promise.resolve({ status: "OK", source: "cli", entries: [] }) });
  const client = new SessionReadClient(state.deps);
  await client.modelIo("run-1", "io-9", 25);
  await client.modelIoChunk("run-1", "io-9", 2);
  assert.equal(state.loopbackCalls.length, 0);
  assert.deepEqual(state.cliCalls, [
    ["session-model-io", "--agent-run-id", "run-1", "--limit", "25", "--after-id", "io-9"],
    ["session-model-io", "--agent-run-id", "run-1", "--model-io-id", "io-9", "--index", "2"],
  ]);
});

test("model-I/O browse falls back to the C8 CLI read when the loopback transport is unreachable", async () => {
  const state = harness({
    hasToken: true,
    loopback: () => Promise.reject(new DaemonUnreachable("pipe absent")),
    cliRead: () => Promise.resolve({ status: "OK", source: "cli", entries: [] }),
  });
  const client = new SessionReadClient(state.deps);
  const result = await client.modelIo("run-1");
  assert.equal(result.source, "cli");
  assert.deepEqual(state.loopbackCalls.map(({ op }) => op), ["session/model-io"]);
  assert.deepEqual(state.cliCalls, [["session-model-io", "--agent-run-id", "run-1", "--limit", "100"]]);
});

// --- ARC-039 / C9 capability-snapshot routing --------------------------------------------------------

test("capabilitiesSnapshot with no token reads C9 directly with the workspace-root flag (loopback untouched)", async () => {
  const state = harness({ hasToken: false, cliRead: () => Promise.resolve({ status: "OK", source: "cli", engines: [] }) });
  const client = new SessionReadClient(state.deps);
  const result = await client.capabilitiesSnapshot("D:\\dev\\agent-kaizen");
  assert.equal(result.source, "cli");
  assert.equal(state.loopbackCalls.length, 0, "with no token the snapshot read never attempts loopback");
  assert.deepEqual(state.cliCalls, [["capability-snapshot", "--workspace-root", "D:\\dev\\agent-kaizen"]]);
});

test("capabilitiesSnapshot reads C9 directly after the caller's live attempt even when a token remains", async () => {
  const state = harness({
    hasToken: true,
    loopback: () => Promise.reject(new Error("duplicate live request")),
    cliRead: () => Promise.resolve({ status: "OK", source: "cli", engines: [{ id: "local_llm" }] }),
  });
  const client = new SessionReadClient(state.deps);
  const result = await client.capabilitiesSnapshot("D:\\dev\\agent-kaizen");
  assert.equal(result.source, "cli");
  assert.deepEqual(result.engines, [{ id: "local_llm" }]);
  assert.equal(state.loopbackCalls.length, 0, "fallback never repeats the exhausted live request");
  assert.deepEqual(state.cliCalls, [["capability-snapshot", "--workspace-root", "D:\\dev\\agent-kaizen"]]);
});

test("capabilitiesSnapshot returns a structured C9 non-OK payload without relabeling it", async () => {
  const state = harness({
    hasToken: true,
    cliRead: () => Promise.resolve({ status: "ERROR", code: "C9_READ_FAILED", message: "exact C9 failure" }),
  });
  const client = new SessionReadClient(state.deps);
  const result = await client.capabilitiesSnapshot("D:\\dev\\agent-kaizen");
  assert.deepEqual(result, { status: "ERROR", code: "C9_READ_FAILED", message: "exact C9 failure" });
  assert.equal(state.loopbackCalls.length, 0);
  assert.deepEqual(state.cliCalls, [["capability-snapshot", "--workspace-root", "D:\\dev\\agent-kaizen"]]);
});

test("capabilitiesSnapshot preserves a rejected C9 read", async () => {
  const snapshotFailure = new Error("C9 unavailable");
  const state = harness({
    hasToken: true,
    cliRead: () => Promise.reject(snapshotFailure),
  });
  const client = new SessionReadClient(state.deps);
  await assert.rejects(client.capabilitiesSnapshot("D:\\dev\\agent-kaizen"), snapshotFailure);
  assert.equal(state.loopbackCalls.length, 0);
  assert.equal(state.cliCalls.length, 1);
});
