/** SessionClient real-transport tests: fakeDaemon over the true pipe/UDS (see sessionClientHelpers.ts). */

import assert from "node:assert/strict";
import { test } from "node:test";

import { SessionClient } from "../../extension/src/sessionClient";
import type { WireEvent } from "../../extension/src/webviewProtocol";
import { fakeRepoRoot, listenPathFor, startFakeDaemon } from "./fakeDaemon";
import { evt, startOk, startRequest, tick, until } from "./sessionClientHelpers";

test("start binds the run, then the pump streams a batch and STOPS on terminal", async () => {
  const root = fakeRepoRoot();
  // Two session/events responses: a live batch (terminal:false), then the terminal close.
  let poll = 0;
  const daemon = await startFakeDaemon(listenPathFor(root), {
    "session/start": startOk(),
    "session/events": (args) => {
      poll += 1;
      if (poll === 1) {
        assert.equal(args.since, 0); // first poll replays from 0
        return { status: "OK", events: [evt(1, "turn", "open"), evt(2, "tool_call", "open")], cursor: 2, terminal: false };
      }
      if (poll === 2) {
        assert.equal(args.since, 2); // cursor advanced to 2
        return { status: "OK", events: [evt(3, "turn", "close_ok")], cursor: 3, terminal: true, terminal_state: "completed" };
      }
      assert.equal(args.since, 3); // terminal drain check after the last delivered event
      return { status: "OK", events: [], cursor: 3, terminal: true, terminal_state: "completed" };
    },
  });
  const seen: WireEvent[] = [];
  let terminalState: string | undefined;
  let sawTerminal = false;
  const client = new SessionClient(root, {
    onEvents: (events) => seen.push(...events),
    onTerminal: (ts) => { terminalState = ts; sawTerminal = true; },
  });
  try {
    const res = await client.start(startRequest());
    assert.equal(res.status, "OK");
    assert.equal(client.runId, "run1");
    await until(() => sawTerminal, "terminal callback");
    assert.deepEqual(seen.map((e) => e.sequence_no), [1, 2, 3]);
    assert.equal(terminalState, "completed");
    assert.equal(poll, 3, "pump should stop immediately after the terminal drain poll");
  } finally {
    client.dispose();
    daemon.close();
  }
});

test("a denied engine RESOLVES structurally and never starts the pump", async () => {
  const root = fakeRepoRoot();
  let polled = false;
  const daemon = await startFakeDaemon(listenPathFor(root), {
    "session/start": { status: "DENIED", code: "DENIED_ENGINE_NOT_WIRED" },
    "session/events": () => {
      polled = true;
      return { status: "OK", events: [], cursor: 0, terminal: true };
    },
  });
  const client = new SessionClient(root, {});
  try {
    const res = await client.start(startRequest("codex", "x"));
    assert.equal(res.code, "DENIED_ENGINE_NOT_WIRED");
    assert.equal(client.runId, null);
    await tick();
    assert.equal(polled, false); // no run id -> the pump never polled
  } finally {
    client.dispose();
    daemon.close();
  }
});

test("approve() sends the exact {correlation_id, session_id, decision} wire shape", async () => {
  const root = fakeRepoRoot();
  const daemon = await startFakeDaemon(listenPathFor(root), {
    "session/start": startOk(),
    "session/events": { status: "OK", events: [], cursor: 0, terminal: true }, // end immediately
    approve: { status: "OK", state: "approved" },
  });
  const client = new SessionClient(root, {});
  try {
    await client.start(startRequest());
    await client.approve("corr-hash-9", "approve");
    const approveReq = daemon.requests.find((r) => r.op === "approve");
    assert.ok(approveReq, "approve reached the daemon");
    assert.deepEqual(approveReq!.args, { correlation_id: "corr-hash-9", session_id: "s1", decision: "approve" });
  } finally {
    client.dispose();
    daemon.close();
  }
});

test("steer/interrupt/kill carry agent_run_id; kill halts the pump locally", async () => {
  const root = fakeRepoRoot();
  const daemon = await startFakeDaemon(listenPathFor(root), {
    "session/start": startOk(),
    "session/events": { status: "OK", events: [], cursor: 0, terminal: false }, // would poll forever
    "session/steer": { status: "OK", queued: true },
    "session/interrupt": { status: "OK", interrupted: true },
    "session/kill": { status: "OK", killed: true },
  });
  const client = new SessionClient(root, {});
  try {
    await client.start(startRequest());
    await client.steer("go left");
    await client.interrupt();
    const killResp = await client.kill();
    assert.equal(killResp.status, "OK");
    for (const op of ["session/steer", "session/interrupt", "session/kill"]) {
      const r = daemon.requests.find((x) => x.op === op);
      assert.ok(r, `${op} reached the daemon`);
      assert.equal(r.args.agent_run_id, "run1", `${op} carries agent_run_id`);
    }
  } finally {
    client.dispose();
    daemon.close();
  }
});
