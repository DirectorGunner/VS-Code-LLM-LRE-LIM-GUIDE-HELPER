import assert from "node:assert/strict";
import test from "node:test";

import { runSessionEventPump } from "../../extension/src/sessionEventPump";

test("event pump projects deltas before durable events and terminates only on an empty terminal page", async () => {
  let cursor = 0;
  let deltaCursor = 0;
  const order: string[] = [];
  const responses = [
    { status: "OK", events: [{ sequence_no: 1, event_kind: "chat_message", marker: "point" }], deltas: [{ seq: 1, turn_id: "turn-1", text: "draft" }], delta_cursor: 1, turn_state: "running" },
    { status: "OK", events: [], terminal: true, terminal_state: "completed", turn_state: "terminal" },
  ];
  await runSessionEventPump({
    agentRunId: "run-1", isCurrent: () => true, streamingEnabled: () => true,
    cursor: () => cursor, setCursor: (value) => { cursor = value; }, deltaCursor: () => deltaCursor, setDeltaCursor: (value) => { deltaCursor = value; },
    request: async () => responses.shift() ?? { status: "ERROR" }, retryable: () => false, responseError: () => new Error("denied"),
    onDeltas: () => order.push("delta"), onEvents: () => order.push("event"), onTurnState: () => order.push("state"), onTerminal: () => order.push("terminal"),
  });
  assert.deepEqual(order, ["delta", "event", "state", "state", "terminal"]);
  assert.equal(cursor, 1);
  assert.equal(deltaCursor, 1);
});

test("event pump retries only classified transport failure with bounded backoff", async () => {
  let attempts = 0;
  let errors = 0;
  await runSessionEventPump({
    agentRunId: "run-1", isCurrent: () => true, streamingEnabled: () => false,
    cursor: () => 0, setCursor: () => undefined, deltaCursor: () => 0, setDeltaCursor: () => undefined,
    request: async () => {
      attempts += 1;
      if (attempts === 1) throw new Error("transport");
      return { status: "OK", events: [], terminal: true, terminal_state: "completed" };
    },
    retryable: () => true, responseError: () => new Error("denied"), onError: () => { errors += 1; }, backoffStartMs: 0, backoffCapMs: 0,
  });
  assert.equal(attempts, 2);
  assert.equal(errors, 1);
});

test("event pump rejects explicit cross-run response and event identities before cursor advance", async () => {
  for (const response of [
    { status: "OK", agent_run_id: "run-other", events: [] },
    { status: "OK", events: [{ sequence_no: 1, event_kind: "chat_message", marker: "point", agent_run_id: "run-other" }] },
  ]) {
    let cursor = 0;
    let code = "";
    await runSessionEventPump({
      agentRunId: "run-1", isCurrent: () => true, streamingEnabled: () => false,
      cursor: () => cursor, setCursor: (value) => { cursor = value; }, deltaCursor: () => 0, setDeltaCursor: () => undefined,
      request: async () => response, retryable: () => false, responseError: () => new Error("denied"),
      onError: (error) => { code = error.message; },
    });
    assert.equal(code, "DENIED_SESSION_EVENT_RUN_MISMATCH");
    assert.equal(cursor, 0);
  }
});
