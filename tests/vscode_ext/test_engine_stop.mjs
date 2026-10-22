/** Native node:test checks of the engine Stop escalation with a fake engine child; no process is started. */
import assert from "node:assert/strict";
import { test } from "node:test";
import { createRequire } from "node:module";
import path from "node:path";

const require = createRequire(import.meta.url);
const output = process.env.KAIZEN_RUNTIME_TEST_OUTPUT;
assert.ok(output, "KAIZEN_RUNTIME_TEST_OUTPUT must name the fresh TypeScript output");
const { EngineSupervisor } = require(path.join(output, "src/engineSupervisor.js"));
const { runStopDaemon } = require(path.join(output, "src/engineCommands.js"));

/** A supervisor tracking a fake engine child whose kill answers `delivered`, with what it saw. */
function tracked(delivered) {
  const seen = { kills: 0, logs: [], identities: [] };
  const supervisor = new EngineSupervisor({
    log: (message) => seen.logs.push(message),
    trackEngine: (identity) => seen.identities.push(identity),
  });
  supervisor.child = { kill: () => { seen.kills++; return delivered; } };
  return { supervisor, seen };
}

test("killChild answers true and clears the tracked engine when its kill reached a live engine", () => {
  const { supervisor, seen } = tracked(true);
  assert.equal(supervisor.stoppable, true);
  assert.equal(supervisor.killChild(), true);
  assert.deepEqual(seen.identities, [undefined]);
  assert.match(seen.logs.at(-1), /^engine child force-killed on stop escalation /);
  assert.equal(supervisor.stoppable, false);
  assert.equal(supervisor.killChild(), false);
  assert.equal(seen.kills, 1);
});

test("killChild answers false for an engine that had already exited, and still clears it", () => {
  const { supervisor, seen } = tracked(false);
  assert.equal(supervisor.killChild(), false);
  assert.equal(seen.kills, 1);
  assert.deepEqual(seen.identities, [undefined]);
  assert.match(seen.logs.at(-1), /^engine child kill not delivered on stop escalation /);
  assert.equal(supervisor.stoppable, false);
});

test("a Stop escalation reports force-killed only for an engine its kill reached", async () => {
  for (const [delivered, expected] of [[true, "force-killed"], [false, "nothing-found"]]) {
    const { supervisor } = tracked(delivered);
    const outcomes = [];
    await runStopDaemon({
      confirm: async () => true,
      cancelReadiness: () => {},
      shutdown: async () => null, // no transport reply, so the Stop escalates to the kill
      applyProof: () => assert.fail("a Stop without a reply has no proof to apply"),
      killEngineChild: () => supervisor.killChild(),
      disposeVisibleTerminal: () => false,
      report: (outcome) => outcomes.push(outcome),
      log: () => {},
    });
    assert.deepEqual(outcomes, [expected]);
  }
});
