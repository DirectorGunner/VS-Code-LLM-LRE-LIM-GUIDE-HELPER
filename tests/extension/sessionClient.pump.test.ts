/** SessionClient event-pump lifecycle tests: injected RequestFn, no sockets (see sessionClientHelpers.ts). */

import assert from "node:assert/strict";
import { test } from "node:test";

import { DaemonUnreachable, LoopbackResponse } from "../../extension/src/protocol";
import { RequestFn, SessionClient, SessionResponseError } from "../../extension/src/sessionClient";
import { evt, startOk, startRequest, tick, until } from "./sessionClientHelpers";

test("the streaming pump filters deltas and advances a monotone delta cursor", async () => {
  let polls = 0;
  let done = false;
  const requests: Array<Record<string, unknown>> = [];
  const seen: Array<{ deltas: unknown[]; cursor: number; dropped: boolean }> = [];
  const client = new SessionClient(
    (op, args) => {
      if (op === "session/start") return Promise.resolve(startOk());
      requests.push(args);
      polls += 1;
      if (polls === 1) {
        return Promise.resolve({
          status: "OK",
          events: [evt(1, "turn", "open")],
          cursor: 1,
          terminal: false,
          deltas: [
            { seq: 1, turn_id: "turn-1", text: "one" },
            { seq: 0, turn_id: "bad", text: "drop" },
            { seq: 2, turn_id: 7, text: "drop" },
          ],
          delta_cursor: 2,
          delta_dropped: true,
        });
      }
      return Promise.resolve({
        status: "OK",
        events: [],
        cursor: 1,
        terminal: true,
        terminal_state: "success",
        deltas: [{ seq: 3, turn_id: "turn-1", text: "three" }],
        delta_cursor: 1,
      });
    },
    {
      onDeltas: (deltas, cursor, dropped) => seen.push({ deltas, cursor, dropped }),
      onTerminal: () => { done = true; },
    },
  );
  client.setStreaming(true);
  await client.start(startRequest());
  await until(() => done, "streaming terminal drain");
  assert.deepEqual(requests.map((args) => args.delta_since), [0, 2]);
  assert.deepEqual(seen, [
    { deltas: [{ seq: 1, turn_id: "turn-1", text: "one" }], cursor: 2, dropped: true },
    { deltas: [{ seq: 3, turn_id: "turn-1", text: "three" }], cursor: 2, dropped: false },
  ]);
  client.dispose();
});

test("turn and workflow controls fail locally before a run is bound", async () => {
  const client = new SessionClient(() => Promise.reject(new Error("must not reach transport")), {});
  for (const response of [
    await client.turn("x"),
    await client.steer("x"),
    await client.interrupt(),
    await client.close(),
    await client.workflowControl("workflow-1", "stop"),
    await client.workflowRevise("workflow-1", "steps: []", "Reviewed", "save"),
  ]) {
    assert.deepEqual(response, { status: "ERROR", code: "NO_ACTIVE_RUN" });
  }
  client.dispose();
});

test("the event pump remains attached while a conversation is idle and stops only at run terminal", async () => {
  let polls = 0;
  const states: Array<[string, boolean]> = [];
  let done = false;
  const client = new SessionClient(
    (op) => {
      if (op === "session/start") return Promise.resolve(startOk());
      polls += 1;
      if (polls === 1) {
        return Promise.resolve({
          status: "OK",
          events: [evt(1, "turn", "close_ok")],
          cursor: 1,
          terminal: false,
          turn_state: "idle",
        });
      }
      return Promise.resolve({
        status: "OK",
        events: [evt(2, "finalization", "close_ok")],
        cursor: 2,
        terminal: true,
        terminal_state: "success",
        turn_state: "idle",
      });
    },
    {
      onTurnState: (state, terminal) => states.push([state, terminal]),
      onTerminal: () => {
        done = true;
      },
    },
  );
  await client.start(startRequest());
  await until(() => done, "idle conversation terminal drain");
  assert.equal(polls, 3);
  assert.deepEqual(states, [["idle", false], ["idle", true], ["idle", true]]);
});

test("a structured non-OK events response surfaces once and stops instead of tight-looping", async () => {
  let polls = 0;
  const errors: Error[] = [];
  const client = new SessionClient(
    (op) => {
      if (op === "session/start") return Promise.resolve(startOk("missing"));
      polls += 1;
      return Promise.resolve({ status: "DENIED", code: "DENIED_AGENT_RUN_NOT_DRIVEN" });
    },
    { onError: (error) => errors.push(error) },
  );
  await client.start(startRequest());
  await until(() => errors.length === 1, "structured pump error");
  await tick();
  assert.equal(polls, 1);
  assert.ok(errors[0] instanceof SessionResponseError);
  assert.equal((errors[0] as SessionResponseError).code, "DENIED_AGENT_RUN_NOT_DRIVEN");
  client.dispose();
});

test("start returns identifiers before a fast event-pump callback can fire", async () => {
  let ownerBound = false;
  let callbackBeforeBind = false;
  let errorSeen = false;
  const client = new SessionClient(
    (op) => op === "session/start"
      ? Promise.resolve(startOk())
      : Promise.resolve({ status: "DENIED", code: "DENIED_AGENT_RUN_NOT_DRIVEN" }),
    {
      onError: () => {
        callbackBeforeBind = !ownerBound;
        errorSeen = true;
      },
    },
  );
  const response = await client.start(startRequest());
  assert.equal(response.agent_run_id, "run1");
  ownerBound = true;
  await until(() => errorSeen, "fast pump error callback");
  assert.equal(callbackBeforeBind, false);
});

test("terminal replay drains every default-size page before stopping", async () => {
  const all = Array.from({ length: 601 }, (_, index) => evt(index + 1, "chat_message", "point"));
  let polls = 0;
  const seen: number[] = [];
  let done = false;
  const client = new SessionClient(
    (op, args) => {
      if (op === "session/start") return Promise.resolve(startOk());
      polls += 1;
      const since = Number(args.since ?? 0);
      const page = all.filter((event) => event.sequence_no > since).slice(0, 500);
      const cursor = page.at(-1)?.sequence_no ?? since;
      return Promise.resolve({
        status: "OK",
        events: page,
        cursor,
        terminal: true,
        terminal_state: "success",
        turn_state: "terminal",
      });
    },
    {
      onEvents: (events) => seen.push(...events.map((event) => event.sequence_no)),
      onTerminal: () => {
        done = true;
      },
    },
  );
  await client.start(startRequest());
  await until(() => done, "terminal pagination drain");
  assert.deepEqual(seen, all.map((event) => event.sequence_no));
  assert.equal(polls, 3);
});

test("rebinding starts a new pump generation while the prior long-poll is still pending", async () => {
  const requests: Array<[string, number]> = [];
  const seen: number[] = [];
  let releaseOld!: (response: LoopbackResponse) => void;
  const oldResponse = new Promise<LoopbackResponse>((resolve) => { releaseOld = resolve; });
  let run2Polls = 0;
  let run2Done = false;
  const client = new SessionClient(
    (op, args) => {
      if (op === "session/start") return Promise.resolve(startOk());
      const runId = String(args.agent_run_id);
      requests.push([runId, Number(args.since)]);
      if (runId === "run1") return oldResponse;
      run2Polls += 1;
      return Promise.resolve(run2Polls === 1
        ? { status: "OK", events: [evt(1, "chat_message", "point")], cursor: 1, terminal: true }
        : { status: "OK", events: [], cursor: 1, terminal: true, terminal_state: "success" });
    },
    {
      onEvents: (events) => seen.push(...events.map(({ sequence_no }) => sequence_no)),
      onTerminal: () => { run2Done = true; },
    },
  );
  await client.start(startRequest());
  await until(() => requests.some(([runId]) => runId === "run1"), "first resume generation poll");
  client.resume("run2", "s2");
  await until(() => run2Done, "rebound run terminal drain");
  releaseOld({ status: "OK", events: [evt(99, "chat_message", "point")], cursor: 99, terminal: true });
  await tick();
  assert.ok(requests.some(([runId]) => runId === "run2"), "new generation polls without waiting for the stale request");
  assert.equal(requests.find(([runId]) => runId === "run2")?.[1], 0, "resume resets the durable cursor");
  assert.deepEqual(seen, [1], "the stale generation cannot publish events into the rebound run");
  client.dispose();
  const requestCount = requests.length;
  client.resume("run3", "s3");
  await tick();
  assert.equal(requests.length, requestCount, "resume after dispose cannot restart the pump");
});

// --- deterministic pump behavior via an injected RequestFn (no sockets) ------------------------

test("DaemonUnreachable -> onError + backoff, then RESUMES from the same cursor (no skip, no dupe)", async () => {
  const errors: Error[] = [];
  let call = 0;
  const sinceSeen: unknown[] = [];
  const req: RequestFn = (op, args) => {
    if (op === "session/start") return Promise.resolve(startOk());
    // session/events: batch, then a transport blip, then a batch from the SAME cursor, then terminal.
    call += 1;
    sinceSeen.push(args.since);
    if (call === 1) return Promise.resolve({ status: "OK", events: [evt(1, "turn", "open")], cursor: 1, terminal: false });
    if (call === 2) return Promise.reject(new DaemonUnreachable("blip"));
    if (call === 3) return Promise.resolve({ status: "OK", events: [evt(2, "tool_call", "open")], cursor: 2, terminal: false });
    return Promise.resolve({ status: "OK", events: [evt(3, "turn", "close_ok")], cursor: 3, terminal: true, terminal_state: "completed" });
  };
  const seen: number[] = [];
  let done = false;
  const client = new SessionClient(req, {
    onEvents: (events) => seen.push(...events.map((e) => e.sequence_no)),
    onError: (e) => errors.push(e),
    onTerminal: () => (done = true),
  });
  await client.start(startRequest());
  await until(() => done, "post-blip terminal drain");
  assert.deepEqual(seen, [1, 2, 3]); // no event lost across the blip
  assert.equal(errors.length, 1);
  assert.ok(errors[0] instanceof DaemonUnreachable);
  // The failed cursor is retried; the final poll re-serves seq=3 and client-side filtering proves terminal drain.
  assert.deepEqual(sinceSeen, [0, 1, 1, 2, 3]);
});

test("dispose() stops the pump — no further polls after it is called", async () => {
  let polls = 0;
  let disposed = false;
  const client: SessionClient = new SessionClient(
    (op) => {
      if (op === "session/start") return Promise.resolve(startOk());
      polls += 1;
      if (polls >= 2) {
        client.dispose(); // dispose mid-stream after the 2nd poll
        disposed = true;
      }
      return Promise.resolve({ status: "OK", events: [], cursor: polls, terminal: false } as LoopbackResponse);
    },
    {},
  );
  await client.start(startRequest());
  await until(() => disposed, "mid-pump dispose");
  const at = polls;
  await tick();
  assert.equal(polls, at, "no polls after dispose()");
});
