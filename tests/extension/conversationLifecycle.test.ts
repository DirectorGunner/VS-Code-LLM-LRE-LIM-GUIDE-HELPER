import assert from "node:assert/strict";
import test from "node:test";

import { TurnStopLatch } from "../../extension/src/conversationLifecycle";

test("pending-start Stop latches and claims exactly one interrupt after identity", () => {
  const latch = new TurnStopLatch();
  assert.equal(latch.request(false), false);
  assert.deepEqual(latch.view(true), { state: "requested", enabled: false });
  assert.equal(latch.request(false), false);
  assert.equal(latch.identityAvailable(), true);
  assert.equal(latch.identityAvailable(), false);
  assert.deepEqual(latch.view(true), { state: "stopping", enabled: false });
});

test("active Stop claims immediately and remains stopping until durable settlement", () => {
  const latch = new TurnStopLatch();
  assert.equal(latch.request(true), true);
  latch.controlLost();
  assert.equal(latch.view(true).state, "stopping");
  latch.settle();
  assert.deepEqual(latch.view(false), { state: "idle", enabled: false });
});
