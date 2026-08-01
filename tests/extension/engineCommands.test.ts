/**
 * Stop-escalation handler tests (fix daemon-lifecycle, node:test, no vscode). Proves runStopDaemon's
 * graceful-first-then-force-kill contract over injected ports:
 *   - an accepted + cleanly-reaped shutdown reports "stopped-gracefully", never force-kills the child,
 *     and disposes the dead visible terminal (settlement is already proven at that point);
 *   - a NULL shutdown reply (daemon unreachable while alive — the diagnosis ground truth) escalates to a
 *     force kill of the tracked child + visible terminal and reports "force-killed";
 *   - an unaccepted or unclean proof also escalates;
 *   - with nothing to kill the handler reports "nothing-found" — it NEVER returns silently after confirm;
 *   - a declined confirmation aborts before any transport or process action.
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import { createStopDaemonHandler, runStopDaemon, StopDaemonOutcome, StopDaemonPorts } from "../../extension/src/engineCommands";
import type { LoopbackResponse } from "../../extension/src/protocol";

interface StopHarness {
  ports: StopDaemonPorts;
  outcomes: StopDaemonOutcome[];
  proofsApplied: number;
  killedChild: number;
  disposedTerminal: number;
  cancelledReadiness: number;
  logs: string[];
}

interface StopOptions {
  confirm?: boolean;
  shutdown?: () => Promise<LoopbackResponse | null>;
  childToKill?: boolean;
  liveTerminal?: boolean;
}

/** A clean, fully-reaped OK shutdown reply (proof.accepted && proof.childrenClean). */
function cleanShutdownReply(): LoopbackResponse {
  return {
    status: "OK", children_clean: true,
    owned_children: 0, approvals: 0, leases: 0, prepared: 0, accepted: 0, pending_acks: 0,
  };
}

function harness(options: StopOptions = {}): StopHarness {
  const state: StopHarness = {
    ports: undefined as unknown as StopDaemonPorts,
    outcomes: [],
    proofsApplied: 0,
    killedChild: 0,
    disposedTerminal: 0,
    cancelledReadiness: 0,
    logs: [],
  };
  let childAlive = options.childToKill ?? false;
  let terminalAlive = options.liveTerminal ?? false;
  state.ports = {
    confirm: () => Promise.resolve(options.confirm ?? true),
    cancelReadiness: () => { state.cancelledReadiness += 1; },
    shutdown: options.shutdown ?? (() => Promise.resolve(cleanShutdownReply())),
    applyProof: () => { state.proofsApplied += 1; },
    killEngineChild: () => {
      if (!childAlive) return false;
      childAlive = false;
      state.killedChild += 1;
      return true;
    },
    disposeVisibleTerminal: () => {
      if (!terminalAlive) return false;
      terminalAlive = false;
      state.disposedTerminal += 1;
      return true;
    },
    report: (outcome) => { state.outcomes.push(outcome); },
    log: (message) => { state.logs.push(message); },
  };
  return state;
}

test("a declined confirmation aborts before any transport or process action", async () => {
  const state = harness({ confirm: false });
  await runStopDaemon(state.ports);
  assert.deepEqual(state.outcomes, [], "no outcome is reported when the user declines");
  assert.equal(state.cancelledReadiness, 0);
  assert.equal(state.proofsApplied, 0);
  assert.equal(state.killedChild, 0);
});

test("an accepted + cleanly-reaped shutdown reports stopped-gracefully and never force-kills", async () => {
  const state = harness({ childToKill: true, liveTerminal: true, shutdown: () => Promise.resolve(cleanShutdownReply()) });
  await runStopDaemon(state.ports);
  assert.deepEqual(state.outcomes, ["stopped-gracefully"]);
  assert.equal(state.proofsApplied, 1, "the clean proof is applied");
  assert.equal(state.killedChild, 0, "a graceful stop never force-kills the child");
  assert.equal(state.disposedTerminal, 1, "a graceful stop disposes the dead terminal instead of leaving the panel behind");
  assert.equal(state.cancelledReadiness, 1);
});

test("a NULL shutdown reply escalates to a force kill and reports force-killed (never silent)", async () => {
  // The diagnosis ground truth: the daemon is alive but answers no transport (netstat showed no rows).
  // The graceful shutdown returns null; the handler MUST escalate rather than returning silently.
  const state = harness({ shutdown: () => Promise.resolve(null), childToKill: true, liveTerminal: true });
  await runStopDaemon(state.ports);
  assert.deepEqual(state.outcomes, ["force-killed"]);
  assert.equal(state.proofsApplied, 0, "no proof to apply when the transport gave no reply");
  assert.equal(state.killedChild, 1, "the tracked engine child is force-killed");
  assert.equal(state.disposedTerminal, 1, "the visible daemon terminal is disposed");
  assert.ok(state.logs.some((line) => line.includes("escalating to process kill")));
});

test("an unaccepted proof escalates to a force kill", async () => {
  const state = harness({ shutdown: () => Promise.resolve({ status: "DENIED", code: "DENIED_X" }), childToKill: true });
  await runStopDaemon(state.ports);
  assert.deepEqual(state.outcomes, ["force-killed"]);
  assert.equal(state.proofsApplied, 1, "the (unaccepted) proof is still applied for the connection relabel");
  assert.equal(state.killedChild, 1);
});

test("an accepted-but-unclean proof (children not reaped) still escalates", async () => {
  const uncleanReply: LoopbackResponse = { status: "OK", children_clean: false, owned_children: 1 };
  const state = harness({ shutdown: () => Promise.resolve(uncleanReply), childToKill: true });
  await runStopDaemon(state.ports);
  assert.deepEqual(state.outcomes, ["force-killed"], "an unclean shutdown is not proof of a stopped daemon");
  assert.equal(state.killedChild, 1);
});

test("nothing to kill after a failed graceful stop reports nothing-found, not a silent return", async () => {
  const state = harness({ shutdown: () => Promise.resolve(null), childToKill: false, liveTerminal: false });
  await runStopDaemon(state.ports);
  assert.deepEqual(state.outcomes, ["nothing-found"], "the user always learns the outcome");
  assert.equal(state.killedChild, 0);
  assert.equal(state.disposedTerminal, 0);
});

test("a repeated Stop immediately force-stops one pending graceful shutdown and suppresses its late result", async () => {
  let resolveShutdown!: (reply: LoopbackResponse | null) => void;
  let enteredShutdown!: () => void;
  const entered = new Promise<void>((resolve) => { enteredShutdown = resolve; });
  const state = harness({
    childToKill: true,
    liveTerminal: true,
    shutdown: () => {
      enteredShutdown();
      return new Promise<LoopbackResponse | null>((resolve) => { resolveShutdown = resolve; });
    },
  });
  const stop = createStopDaemonHandler(state.ports);
  const first = stop();
  await entered;
  await stop();
  await stop();
  assert.deepEqual(state.outcomes, ["force-stopped"], "repeat Stop reports intentional immediate shutdown, not graceful failure");
  assert.equal(state.killedChild, 1);
  assert.equal(state.disposedTerminal, 1);
  resolveShutdown(cleanShutdownReply());
  await first;
  assert.deepEqual(state.outcomes, ["force-stopped"], "the late graceful response cannot emit a second contradictory outcome");
});
