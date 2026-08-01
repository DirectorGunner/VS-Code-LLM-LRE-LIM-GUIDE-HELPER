/**
 * EngineSupervisor tests (node:test, no vscode, no real python spawn). Proves the D21 / P1R on-demand
 * engine lifecycle over the injected DI/port seams (plan v6 milestone P1R focused gate):
 *   - adopt-if-token-live (an AUTHENTICATED `status` reply answers => NO spawn), owner provenance
 *     carried through; a reply proving no pid + nonce + workspace root is not adoptable (CODEX A-05);
 *   - the engine identity is persisted only after that authentication, never from the spawned child
 *     handle, and no path anywhere in this module force-kills anything but its own retained child;
 *   - spawn when no token is present (nothing to adopt);
 *   - spawn-race loser: the child prints DENIED_DAEMON_ALREADY_RUNNING (as production stderr human text,
 *     and also detected on stdout) and readiness never lands, so the supervisor falls back to the adopt path;
 *   - spawn failure (ENOENT) surfaces DAEMON_SPAWN_FAILED with the resolved interpreter path;
 *   - the child's stdin is held open (never `.end()`-ed) so its --parent-watch stdin-EOF watch fires
 *     only on host teardown;
 *   - the persistent engine/keepalive connection opens only AFTER readiness, once per activation;
 *   - a keepalive drop marks the connection unavailable and the next ensureEngine reconnects;
 *   - UIX-092: every ensure/refresh passes the ONE central trust gate on a LIVE read, so an untrusted
 *     workspace adopts nothing and binds no keepalive, and a mid-session revocation blocks the next turn
 *     while terminating nothing — not by pid, not by the retained child handle, not by dropping the
 *     keepalive whose release would quiesce the engine through its refcount rule.
 *
 * No sockets: openKeepalive is a fake returning a controllable PersistentConnection, spawn returns a
 * fake EngineChildPort, and status/waitForReady are scripted. This isolates the supervisor's decision
 * logic from the real transport (protocol.test.ts covers the true keepalive socket).
 */

import assert from "node:assert/strict";
import { test } from "node:test";
import * as path from "node:path";

import {
  EngineChildPort,
  EngineSupervisor,
  EngineSupervisorPorts,
  engineReadinessOptions,
} from "../../extension/src/engineSupervisor";
import { DAEMON_READINESS_ATTEMPTS, DAEMON_READINESS_INTERVAL_MS } from "../../extension/src/startDaemon";
import { ExecutableDenied } from "../../extension/src/workspaceTrust";
import type { EngineIdentity } from "../../extension/src/daemonPidTracker";
import type { LoopbackResponse, PersistentConnection } from "../../extension/src/protocol";

/** One `status` reply carrying everything A-05 requires before an engine may be adopted or persisted. */
function authenticated(overrides: {
  pid?: number; nonce?: string; workspaceRoot?: string; owner?: "extension-silent" | "visible-terminal";
} = {}): LoopbackResponse {
  return {
    status: "OK",
    pid: overrides.pid ?? 4242,
    nonce: overrides.nonce ?? "engine-nonce",
    workspace_root: overrides.workspaceRoot ?? "D:/workspace",
    owner: overrides.owner ?? "extension-silent",
  };
}

/** Fake child process: records stdout/stderr/stdin/exit wiring and whether stdin was ever ended. */
class FakeChild implements EngineChildPort {
  readonly stdoutListeners: Array<(chunk: unknown) => void> = [];
  readonly stderrListeners: Array<(chunk: unknown) => void> = [];
  readonly exitListeners: Array<(code: number | null) => void> = [];
  readonly errorListeners: Array<(error: Error) => void> = [];
  stdinEnded = false;
  killed = false;

  constructor(readonly pid: number = 4242) {}

  readonly stdout = { on: (_event: "data", listener: (chunk: unknown) => void) => { this.stdoutListeners.push(listener); } };
  readonly stderr = { on: (_event: "data", listener: (chunk: unknown) => void) => { this.stderrListeners.push(listener); } };
  readonly stdin = { end: () => { this.stdinEnded = true; } };

  on(event: "exit" | "error", listener: ((code: number | null) => void) & ((error: Error) => void)): void {
    if (event === "exit") this.exitListeners.push(listener);
    else this.errorListeners.push(listener);
  }

  kill(): void { this.killed = true; }

  /** Deliver one stdout chunk to the supervisor's drain (a JSON --json daemon frame or diagnostic text). */
  emitStdout(text: string): void { for (const listener of this.stdoutListeners) listener(text); }

  /** Deliver one stderr chunk to the supervisor's drain (the real `daemon run` child's emit_error path). */
  emitStderr(text: string): void { for (const listener of this.stderrListeners) listener(text); }
}

/** A controllable fake keepalive connection whose `closed` promise the test resolves to model a drop. */
class FakeKeepalive implements PersistentConnection {
  closed: Promise<void>;
  private dropResolve: () => void = () => undefined;
  closeCount = 0;

  constructor(public readonly reply: LoopbackResponse) {
    this.closed = new Promise<void>((resolve) => { this.dropResolve = resolve; });
  }

  close(): void { this.closeCount += 1; this.dropResolve(); }
  /** Simulate a transport-side keepalive drop (server closed or socket errored). */
  drop(): void { this.dropResolve(); }
}

interface PortHarness {
  ports: EngineSupervisorPorts;
  spawns: Array<{ python: string; args: string[]; env: Record<string, string> }>;
  children: FakeChild[];
  keepalives: FakeKeepalive[];
  statusCalls: number;
  keepaliveWindowIds: string[];
  trackedEngines: Array<EngineIdentity | undefined>;
  gateChecks: string[];
  logs: string[];
}

interface HarnessOptions {
  python?: string;
  hasToken?: boolean;
  status?: () => Promise<LoopbackResponse>;
  waitForReady?: () => Promise<boolean>;
  spawn?: (child: FakeChild) => EngineChildPort;
  spawnThrows?: Error;
  keepaliveReply?: () => LoopbackResponse;
  /** Owner provenance the server echoes in the keepalive reply (default: extension-silent). */
  keepaliveOwner?: "extension-silent" | "visible-terminal";
  /** The owning extension-host pid the port surfaces; omit to assert the bare-flag behavior. */
  ownerPid?: number;
  /** The pid the fake spawn assigns to the child (default 4242); the ENGINE's own identity is scripted in `status`. */
  childPid?: number;
  /**
   * LIVE workspace trust, read on every gate call exactly as `ExecutableAuthority` reads it. A function,
   * not a boolean, so a test can revoke mid-run — VS Code raises no revocation event, so revocation is
   * only ever observed by the next read.
   */
  trusted?: () => boolean;
}

/** Build a fully-injected port harness; every seam is scripted so no real process or socket is used. */
function harness(options: HarnessOptions = {}): PortHarness {
  const state: PortHarness = {
    ports: undefined as unknown as EngineSupervisorPorts,
    spawns: [],
    children: [],
    keepalives: [],
    statusCalls: 0,
    keepaliveWindowIds: [],
    trackedEngines: [],
    gateChecks: [],
    logs: [],
  };
  state.ports = {
    // Bound the way activation binds it: `executableAuthority.assert`, which throws ExecutableDenied.
    assertExecutable: (action) => {
      state.gateChecks.push(action);
      if (!(options.trusted ?? (() => true))()) throw new ExecutableDenied(action);
    },
    resolvePython: () => options.python ?? "D:/venv/python.exe",
    roots: () => ({ kaizenRoot: "D:/repo", workspaceRoot: "D:/workspace" }),
    ...(options.ownerPid !== undefined ? { ownerPid: () => options.ownerPid } : {}),
    environment: () => ({ KAIZEN_LLM_BASE_URL: "http://127.0.0.1:11434/v1" }),
    hasToken: () => options.hasToken ?? false,
    status: () => {
      state.statusCalls += 1;
      return (options.status ?? (() => Promise.reject(new Error("no status configured"))))();
    },
    spawn: (python, args, env) => {
      state.spawns.push({ python, args, env });
      if (options.spawnThrows) throw options.spawnThrows;
      const child = new FakeChild(options.childPid ?? 4242);
      state.children.push(child);
      return options.spawn ? options.spawn(child) : child;
    },
    waitForReady: options.waitForReady ?? (() => Promise.resolve(true)),
    openKeepalive: (windowId) => {
      state.keepaliveWindowIds.push(windowId);
      // The server echoes the daemon's owner provenance in the keepalive reply (extension-silent by
      // default; visible-terminal when an adopted fleet daemon owns the lock).
      const keepalive = new FakeKeepalive(
        options.keepaliveReply?.() ?? { status: "OK", op: "engine/keepalive", window_id: windowId, owner: options.keepaliveOwner ?? "extension-silent" },
      );
      state.keepalives.push(keepalive);
      return Promise.resolve(keepalive);
    },
    trackEngine: (identity) => state.trackedEngines.push(identity),
    log: (message) => state.logs.push(message),
  };
  return state;
}

test("adopt-if-token-live answers status and NEVER spawns; owner provenance is carried through", async () => {
  const state = harness({
    hasToken: true,
    status: () => Promise.resolve(authenticated({ owner: "visible-terminal" })),
    keepaliveOwner: "visible-terminal", // the shared server echoes the adopted fleet daemon's provenance.
  });
  const supervisor = new EngineSupervisor(state.ports);
  const result = await supervisor.ensureEngine();
  assert.equal(result.ok, true);
  assert.equal(result.owner, "visible-terminal", "the adopted fleet daemon's provenance reaches the caller");
  assert.equal(state.spawns.length, 0, "a live status reply must adopt without spawning");
  assert.equal(state.statusCalls, 1);
  assert.equal(supervisor.connected, true);
  assert.equal(state.keepalives.length, 1, "adopt still binds exactly one keepalive");
  supervisor.dispose();
});

test("no token present => nothing to adopt, so the engine is spawned with --parent-watch", async () => {
  const state = harness({ hasToken: false, waitForReady: () => Promise.resolve(true) });
  const supervisor = new EngineSupervisor(state.ports);
  const result = await supervisor.ensureEngine();
  assert.equal(result.ok, true);
  assert.equal(result.owner, "extension-silent", "a fresh spawn is the extension-owned silent engine");
  // With no token there is nothing to ADOPT, so no adopt probe runs. The single status call is the
  // post-spawn authentication A-05 requires before any pid may be persisted.
  assert.equal(state.statusCalls, 1, "the only probe is the post-spawn identity authentication");
  assert.equal(state.spawns.length, 1);
  assert.deepEqual(state.spawns[0].python, "D:/venv/python.exe");
  assert.deepEqual(state.spawns[0].args, [
    // path.join yields the platform separator; the supervisor builds kaizen.py under kaizenRoot.
    path.join("D:/repo", "kaizen.py"), "daemon", "run", "--workspace-root", "D:/workspace", "--parent-watch",
  ]);
  assert.deepEqual(state.spawns[0].env, { KAIZEN_LLM_BASE_URL: "http://127.0.0.1:11434/v1" });
  supervisor.dispose();
});

test("the spawned child's stdin is held open until dispose (its --parent-watch stdin-EOF watch)", async () => {
  const state = harness({ hasToken: false });
  const supervisor = new EngineSupervisor(state.ports);
  await supervisor.ensureEngine();
  const child = state.children[0];
  assert.equal(child.stdinEnded, false, "stdin must NOT be ended during a live activation");
  assert.equal(child.killed, false, "the child is never force-killed; it self-quiesces via refcount");
  supervisor.dispose();
  assert.equal(child.stdinEnded, true, "dispose ends stdin so the child sees EOF on host teardown");
});

test("keepalive opens only after readiness lands and uses one window_id per activation", async () => {
  const readyGate: { resolve: (ready: boolean) => void } = { resolve: () => undefined };
  const state = harness({
    hasToken: false,
    waitForReady: () => new Promise<boolean>((resolve) => { readyGate.resolve = resolve; }),
  });
  const supervisor = new EngineSupervisor(state.ports);
  const pending = supervisor.ensureEngine();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(state.spawns.length, 1, "spawn happens before readiness");
  assert.equal(state.keepaliveWindowIds.length, 0, "keepalive must not open before readiness lands");
  readyGate.resolve(true);
  const result = await pending;
  assert.equal(result.ok, true);
  assert.equal(state.keepaliveWindowIds.length, 1, "exactly one keepalive after readiness");
  assert.equal(state.keepaliveWindowIds[0], supervisor.registeredWindowId, "keepalive uses the per-activation window_id");
  supervisor.dispose();
});

test("a live keepalive is reused without re-probing status or respawning", async () => {
  const state = harness({ hasToken: false });
  const supervisor = new EngineSupervisor(state.ports);
  await supervisor.ensureEngine();
  const first = await supervisor.ensureEngine();
  assert.equal(first.ok, true);
  assert.equal(state.spawns.length, 1, "the second ensure reuses the live keepalive");
  assert.equal(state.keepaliveWindowIds.length, 1);
  assert.equal(state.statusCalls, 1, "only the first ensure authenticated; the reuse path probes nothing");
  supervisor.dispose();
});

test("spawn-race loser: child exits with DENIED_DAEMON_ALREADY_RUNNING stderr text, so ensure adopts", async () => {
  // Readiness never lands (this process lost the lock race). The real `daemon run` child (no --json) prints
  // the denial via emit_error as human text `DENIED_DAEMON_ALREADY_RUNNING: <detail>` on STDERR — emitted
  // from waitForReady so the supervisor's stderr drain is already attached — after which the supervisor
  // adopts the winner via status rather than reporting an outage.
  let statusReady = false;
  const state = harness({
    hasToken: true,
    status: () => statusReady ? Promise.resolve(authenticated()) : Promise.reject(new Error("not yet")),
  });
  state.ports.waitForReady = () => {
    state.children[0].emitStderr("DENIED_DAEMON_ALREADY_RUNNING: a supervisor already owns this workspace; use daemon status\n");
    statusReady = true; // the winner is now answering on the shared loopback.
    return Promise.resolve(false);
  };
  const supervisor = new EngineSupervisor(state.ports);
  const result = await supervisor.ensureEngine();
  assert.equal(result.ok, true, "the race loser adopts the winning engine");
  assert.equal(result.owner, "extension-silent");
  assert.equal(state.spawns.length, 1, "the loser spawned exactly once, then adopted rather than respawning");
  assert.equal(state.keepalives.length, 1, "adoption still binds one keepalive");
  supervisor.dispose();
});

test("spawn-race loser: the stdout-JSON denial variant is still detected and adopts", async () => {
  // A --json daemon frame (or diagnostic) carrying the marker on STDOUT is still honored, so stdout
  // detection stays covered alongside the production stderr path.
  let statusReady = false;
  const state = harness({
    hasToken: true,
    status: () => statusReady ? Promise.resolve(authenticated()) : Promise.reject(new Error("not yet")),
  });
  state.ports.waitForReady = () => {
    state.children[0].emitStdout('{"status":"DENIED","code":"DENIED_DAEMON_ALREADY_RUNNING"}\n');
    statusReady = true; // the winner is now answering on the shared loopback.
    return Promise.resolve(false);
  };
  const supervisor = new EngineSupervisor(state.ports);
  const result = await supervisor.ensureEngine();
  assert.equal(result.ok, true, "the race loser adopts the winning engine via the stdout marker too");
  assert.equal(result.owner, "extension-silent");
  assert.equal(state.spawns.length, 1, "the loser spawned exactly once, then adopted rather than respawning");
  assert.equal(state.keepalives.length, 1, "adoption still binds one keepalive");
  supervisor.dispose();
});

test("spawn-race loser without a recoverable status stays unreachable rather than looping", async () => {
  const state = harness({
    hasToken: true,
    status: () => Promise.reject(new Error("winner not reachable")),
  });
  state.ports.waitForReady = () => {
    state.children[0].emitStderr("DENIED_DAEMON_ALREADY_RUNNING: a supervisor already owns this workspace; use daemon status\n");
    return Promise.resolve(false);
  };
  const supervisor = new EngineSupervisor(state.ports);
  const result = await supervisor.ensureEngine();
  assert.equal(result.ok, false);
  assert.equal(result.code, "DAEMON_UNREACHABLE");
  assert.equal(supervisor.connected, false);
  supervisor.dispose();
});

test("spawn failure (ENOENT) surfaces DAEMON_SPAWN_FAILED naming the resolved interpreter path", async () => {
  const enoent = Object.assign(new Error("spawn python ENOENT"), { code: "ENOENT" });
  const state = harness({ hasToken: false, python: "D:/missing/python.exe", spawnThrows: enoent });
  const supervisor = new EngineSupervisor(state.ports);
  const result = await supervisor.ensureEngine();
  assert.equal(result.ok, false);
  assert.equal(result.code, "DAEMON_SPAWN_FAILED");
  assert.match(result.message ?? "", /ENOENT/);
  assert.match(result.message ?? "", /D:\/missing\/python\.exe/);
  assert.equal(state.keepalives.length, 0, "a failed spawn never opens a keepalive");
  assert.equal(supervisor.connected, false);
  supervisor.dispose();
});

test("readiness exhausted without a race marker reports DAEMON_UNREACHABLE and opens no keepalive", async () => {
  const state = harness({ hasToken: false, waitForReady: () => Promise.resolve(false) });
  const supervisor = new EngineSupervisor(state.ports);
  const result = await supervisor.ensureEngine();
  assert.equal(result.ok, false);
  assert.equal(result.code, "DAEMON_UNREACHABLE");
  assert.equal(state.keepalives.length, 0);
  supervisor.dispose();
});

test("a keepalive drop marks the connection unavailable and the next ensureEngine reconnects", async () => {
  const state = harness({ hasToken: false });
  const supervisor = new EngineSupervisor(state.ports);
  const first = await supervisor.ensureEngine();
  assert.equal(first.ok, true);
  assert.equal(supervisor.connected, true);

  // The transport drops the persistent keepalive (server closed / socket errored).
  state.keepalives[0].drop();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(supervisor.connected, false, "a keepalive drop marks the connection unavailable");

  // The next ensure re-adopts/respawns and opens a fresh keepalive under the SAME per-activation window.
  const second = await supervisor.ensureEngine();
  assert.equal(second.ok, true);
  assert.equal(supervisor.connected, true);
  assert.equal(state.keepaliveWindowIds.length, 2, "reconnect opens a second keepalive");
  assert.equal(state.keepaliveWindowIds[0], state.keepaliveWindowIds[1], "the window_id is stable across reconnects");
  assert.equal(state.spawns.length, 2, "with no token to adopt, reconnect respawns the engine");
  supervisor.dispose();
});

test("runtime registration refresh replaces a live keepalive without probing, spawning, or changing window identity", async () => {
  const state = harness({ hasToken: false });
  const supervisor = new EngineSupervisor(state.ports);
  await supervisor.ensureEngine();
  const probesBeforeRefresh = state.statusCalls;
  const result = await supervisor.refreshKeepalive();
  assert.equal(result?.ok, true);
  assert.equal(state.spawns.length, 1, "refresh never starts another engine");
  assert.equal(state.statusCalls, probesBeforeRefresh, "refresh never probes or adopts");
  assert.equal(state.keepalives.length, 2);
  assert.equal(state.keepalives[0].closeCount, 1, "the accepted replacement releases the prior socket");
  assert.equal(state.keepaliveWindowIds[0], state.keepaliveWindowIds[1], "same window registration is atomically replaced");
  assert.equal(supervisor.connected, true);
  supervisor.dispose();
});

test("runtime registration refresh is a zero-process no-op while disconnected", async () => {
  const state = harness({ hasToken: false });
  const supervisor = new EngineSupervisor(state.ports);
  assert.equal(await supervisor.refreshKeepalive(), undefined);
  assert.equal(state.spawns.length, 0);
  assert.equal(state.keepalives.length, 0);
  supervisor.dispose();
});

test("concurrent turn-starting actions share one in-flight ensure (single-flight)", async () => {
  const readyGate: { resolve: (ready: boolean) => void } = { resolve: () => undefined };
  const state = harness({
    hasToken: false,
    waitForReady: () => new Promise<boolean>((resolve) => { readyGate.resolve = resolve; }),
  });
  const supervisor = new EngineSupervisor(state.ports);
  const a = supervisor.ensureEngine();
  const b = supervisor.ensureEngine();
  await new Promise((resolve) => setImmediate(resolve));
  readyGate.resolve(true);
  const [ra, rb] = await Promise.all([a, b]);
  assert.equal(ra.ok, true);
  assert.equal(rb.ok, true);
  assert.equal(state.spawns.length, 1, "two concurrent ensures spawn exactly one engine");
  assert.equal(state.keepaliveWindowIds.length, 1, "and open exactly one keepalive");
  supervisor.dispose();
});

test("a keepalive refused with a non-OK first reply fails closed as unreachable", async () => {
  const state = harness({
    hasToken: false,
    keepaliveReply: () => ({ status: "DENIED", code: "DENIED_LOOPBACK_AUTH" }),
  });
  const supervisor = new EngineSupervisor(state.ports);
  const result = await supervisor.ensureEngine();
  assert.equal(result.ok, false);
  assert.equal(result.code, "DAEMON_UNREACHABLE");
  assert.equal(state.keepalives[0].closeCount, 1, "a refused keepalive is closed, not held");
  assert.equal(supervisor.connected, false);
  supervisor.dispose();
});

test("engineReadinessOptions binds the existing bounded daemon-readiness contract", () => {
  assert.deepEqual(engineReadinessOptions(), { attempts: DAEMON_READINESS_ATTEMPTS, intervalMs: DAEMON_READINESS_INTERVAL_MS });
});

test("--parent-watch carries the owning host pid when the port supplies one", async () => {
  const state = harness({ hasToken: false, ownerPid: 98765 });
  const supervisor = new EngineSupervisor(state.ports);
  await supervisor.ensureEngine();
  assert.deepEqual(state.spawns[0].args, [
    path.join("D:/repo", "kaizen.py"), "daemon", "run", "--workspace-root", "D:/workspace", "--parent-watch", "98765",
  ], "the owning extension-host pid is passed as the --parent-watch value");
  supervisor.dispose();
});

test("--parent-watch stays a bare flag when no owner pid is supplied (manual-run parity)", async () => {
  const state = harness({ hasToken: false }); // no ownerPid port
  const supervisor = new EngineSupervisor(state.ports);
  await supervisor.ensureEngine();
  assert.deepEqual(state.spawns[0].args.slice(-1), ["--parent-watch"], "bare --parent-watch with no trailing pid");
  supervisor.dispose();
});

test("the engine is persisted ONLY after authenticated status, never at spawn time (CODEX A-05)", async () => {
  // The child handle's pid is 5150; the engine authenticates as pid 4242 with a nonce. Persisting the
  // spawn-time child pid was the pre-fix behaviour and is exactly what A-05 forbids: at that moment
  // nothing had proven the pid belonged to an engine, or to THIS workspace.
  const state = harness({
    hasToken: false,
    childPid: 5150,
    status: () => Promise.resolve(authenticated({ pid: 4242, nonce: "spawned-nonce" })),
  });
  const supervisor = new EngineSupervisor(state.ports);
  await supervisor.ensureEngine();
  assert.deepEqual(state.trackedEngines, [{ pid: 4242, nonce: "spawned-nonce" }],
    "the persisted identity comes from the engine's status reply, not from the spawned child handle");
  // The child exits (self-quiesced / crashed): the record must be cleared so nothing later adopts it.
  for (const listener of state.children[0].exitListeners) listener(0);
  assert.equal(state.trackedEngines.at(-1), undefined, "child exit clears the tracked engine");
  supervisor.dispose();
});

test("a spawn whose engine never authenticates persists nothing at all", async () => {
  const state = harness({ hasToken: false, childPid: 5150, status: () => Promise.resolve({ status: "OK" }) });
  const supervisor = new EngineSupervisor(state.ports);
  const result = await supervisor.ensureEngine();
  assert.equal(result.ok, true, "an unauthenticated status does not fail the spawn; it only blocks persistence");
  assert.deepEqual(state.trackedEngines, [], "no pid, no nonce, no record");
  supervisor.dispose();
});

test("adoption refuses a status reply that proves no identity", async () => {
  const cases: Array<[string, LoopbackResponse]> = [
    ["bare OK (the pre-fix adopt condition)", { status: "OK", owner: "visible-terminal" }],
    ["pid but no nonce", { status: "OK", pid: 4242, workspace_root: "D:/workspace" }],
    ["nonce but no pid", { status: "OK", nonce: "n", workspace_root: "D:/workspace" }],
    ["another workspace's engine", authenticated({ workspaceRoot: "D:/elsewhere" })],
  ];
  for (const [label, reply] of cases) {
    const state = harness({ hasToken: true, status: () => Promise.resolve(reply), waitForReady: () => Promise.resolve(true) });
    const supervisor = new EngineSupervisor(state.ports);
    await supervisor.ensureEngine();
    assert.equal(state.spawns.length, 1, `${label}: an unauthenticated engine must not be adopted`);
    supervisor.dispose();
  }
});

test("an adopted engine's authenticated identity is what gets persisted", async () => {
  const state = harness({ hasToken: true, status: () => Promise.resolve(authenticated({ pid: 777, nonce: "adopted-nonce" })) });
  const supervisor = new EngineSupervisor(state.ports);
  await supervisor.ensureEngine();
  assert.equal(state.spawns.length, 0);
  assert.deepEqual(state.trackedEngines, [{ pid: 777, nonce: "adopted-nonce" }]);
  supervisor.dispose();
});

test("stop escalation force-kills the tracked child when graceful shutdown returns null", async () => {
  const state = harness({ hasToken: false, childPid: 6060 });
  const supervisor = new EngineSupervisor(state.ports);
  await supervisor.ensureEngine();
  const child = state.children[0];
  assert.equal(child.killed, false, "the child is alive before the stop escalation");
  assert.equal(supervisor.connected, true);

  // Graceful shutdown found no answering transport (the wedged-daemon case): the caller escalates by
  // force-killing the tracked child. killChild reports it killed exactly one live child.
  assert.equal(supervisor.killChild(), true, "a live tracked child is force-killed on escalation");
  assert.equal(child.killed, true, "the tracked engine child receives kill()");
  assert.equal(supervisor.connected, false, "killing the child drops the keepalive connection");
  assert.equal(state.trackedEngines.at(-1), undefined, "the killed engine is cleared from the tracker");

  // Idempotent: with no tracked child a second escalation returns false so the caller can fall through
  // to disposing the visible terminal / reporting "nothing found".
  assert.equal(supervisor.killChild(), false, "no tracked child => nothing to kill");
  supervisor.dispose();
});

test("an untrusted workspace refuses to ADOPT a running engine and binds no keepalive (UIX-092)", async () => {
  // The spawn boundary was gated only incidentally, because a spawn needs an interpreter path. Adopting
  // needs none, so an authenticated engine answering on the loopback was adopted and given a keepalive
  // with no trust read at all. Every executable action passes ONE gate, and adopt is one of them.
  const state = harness({
    hasToken: true,
    trusted: () => false,
    status: () => Promise.resolve(authenticated()),
  });
  const supervisor = new EngineSupervisor(state.ports);
  const result = await supervisor.ensureEngine();
  assert.equal(result.ok, false, "an untrusted workspace must not adopt a running engine");
  assert.equal(result.code, "DAEMON_SPAWN_FAILED", "a trust refusal reports the same code an untrusted spawn already did");
  assert.match(result.message ?? "", /not trusted/i);
  assert.deepEqual(state.gateChecks, ["Kaizen engine"], "the gate is consulted exactly once per ensure attempt");
  assert.equal(state.statusCalls, 0, "the gate refuses before the adopt probe, so no engine is even contacted");
  assert.equal(state.spawns.length, 0, "and nothing is spawned either");
  assert.equal(state.keepalives.length, 0, "refusing to adopt must also refuse to bind a keepalive");
  assert.deepEqual(state.trackedEngines, [], "an unadoptable engine leaves no persisted identity behind");
  assert.equal(supervisor.connected, false);
  supervisor.dispose();
});

test("trust revoked mid-session blocks the next turn and terminates nothing, by pid or by handle (UIX-092)", async () => {
  // UIX-092: "Revoking trust MUST block new executable actions and MUST NOT terminate an existing process
  // on process id alone." The engine spawned while the workspace was trusted keeps running; only NEW
  // actions are refused. process.kill is stubbed for the revocation window so a pid-addressed kill from
  // anywhere in the refusal path would be recorded rather than silently succeeding.
  let trusted = true;
  const state = harness({
    hasToken: false,
    childPid: 6060,
    trusted: () => trusted,
    status: () => Promise.resolve(authenticated()),
  });
  const supervisor = new EngineSupervisor(state.ports);
  assert.equal((await supervisor.ensureEngine()).ok, true, "the engine starts while the workspace is trusted");
  const child = state.children[0];
  const keepalive = state.keepalives[0];
  assert.deepEqual(state.trackedEngines, [{ pid: 4242, nonce: "engine-nonce" }]);

  trusted = false; // live revocation; VS Code raises no event, so only the next gate read observes it
  const killedPids: number[] = [];
  const realKill = process.kill;
  let refused;
  try {
    process.kill = ((pid: number) => { killedPids.push(pid); return true; }) as typeof process.kill;
    refused = await supervisor.ensureEngine();
  } finally {
    process.kill = realKill;
  }

  assert.equal(refused.ok, false, "a live keepalive must not carry a turn past a revocation");
  assert.equal(refused.code, "DAEMON_SPAWN_FAILED");
  assert.match(refused.message ?? "", /not trusted/i);
  assert.equal(state.spawns.length, 1, "revocation starts no new process");
  assert.equal(state.keepalives.length, 1, "and binds no new keepalive");
  assert.deepEqual(killedPids, [], "no process is terminated by pid on revocation");
  assert.equal(child.killed, false, "nor by the retained child handle");
  assert.equal(child.stdinEnded, false, "nor by closing the child's stdin");
  assert.equal(keepalive.closeCount, 0, "the live keepalive is left bound; refusal is not teardown");
  assert.equal(supervisor.connected, true, "the engine keeps running; only new executable actions are blocked");
  assert.equal(supervisor.stoppable, true, "the supervisor still HOLDS the means to stop it and deliberately does not use it");
  assert.deepEqual(state.trackedEngines.at(-1), { pid: 4242, nonce: "engine-nonce" }, "the running engine's record survives revocation");
  supervisor.dispose();
  assert.equal(child.killed, false, "even teardown never kills; the child quiesces on stdin EOF plus its refcount rule");
});

test("an untrusted workspace refuses a keepalive refresh and leaves the live one bound", async () => {
  // refreshKeepalive is the second binding site: it opens a REPLACEMENT keepalive carrying this window's
  // runtime registrations. Binding one is a new action, so a revocation refuses it — and refusing it must
  // leave the predecessor in place, because closing it would quiesce the engine through its refcount rule.
  let trusted = true;
  const state = harness({ hasToken: false, trusted: () => trusted, status: () => Promise.resolve(authenticated()) });
  const supervisor = new EngineSupervisor(state.ports);
  await supervisor.ensureEngine();
  trusted = false;
  const result = await supervisor.refreshKeepalive();
  assert.equal(result?.ok, false, "a replacement keepalive is a new action a revocation blocks");
  assert.match(result?.message ?? "", /not trusted/i);
  assert.equal(state.keepalives.length, 1, "no replacement keepalive is opened");
  assert.equal(state.keepalives[0].closeCount, 0, "and the live one is not dropped");
  assert.equal(supervisor.connected, true);
  supervisor.dispose();
});

test("the adopt boundary is gated in its own right: a spawn-race loser does not adopt after a revocation", async () => {
  // This is the one adopt that the ensureEngine gate cannot cover: trySpawn's spawn-race fallback calls
  // tryAdopt a SECOND time, after the ensure-level read has already happened. Revoking trust in that
  // window used to hand the loser the winning engine plus a keepalive.
  let statusReady = false;
  let trusted = true;
  const state = harness({
    hasToken: true,
    trusted: () => trusted,
    status: () => statusReady ? Promise.resolve(authenticated()) : Promise.reject(new Error("not yet")),
  });
  state.ports.waitForReady = () => {
    state.children[0].emitStderr("DENIED_DAEMON_ALREADY_RUNNING: a supervisor already owns this workspace; use daemon status\n");
    statusReady = true; // the winner is answering on the shared loopback...
    trusted = false; // ...but trust was revoked while this window lost the race.
    return Promise.resolve(false);
  };
  const supervisor = new EngineSupervisor(state.ports);
  const result = await supervisor.ensureEngine();
  assert.equal(result.ok, false, "the race loser must not adopt the winner under a revocation");
  assert.equal(result.code, "DAEMON_UNREACHABLE");
  assert.equal(state.keepalives.length, 0, "and binds no keepalive to it");
  assert.deepEqual(state.trackedEngines, [], "an engine that may not be adopted is not persisted either");
  assert.equal(state.children[0].killed, false, "the loser's own child is not killed by the refusal");
  assert.equal(state.gateChecks.filter((action) => action === "Kaizen engine adoption").length, 2,
    "both adopt attempts read the gate, at the instant of each adopt");
  supervisor.dispose();
});

test("a trusted workspace reads the gate at each boundary and is otherwise unchanged", async () => {
  const state = harness({ hasToken: true, status: () => Promise.resolve(authenticated()) });
  const supervisor = new EngineSupervisor(state.ports);
  const result = await supervisor.ensureEngine();
  assert.equal(result.ok, true);
  assert.deepEqual(state.gateChecks, ["Kaizen engine", "Kaizen engine adoption"],
    "the ensure reads the gate, then the adopt boundary reads it again in its own right");
  // The live-keepalive fast path still short-circuits, but only AFTER the gate has been read again.
  const reused = await supervisor.ensureEngine();
  assert.equal(reused.ok, true);
  assert.deepEqual(state.gateChecks, ["Kaizen engine", "Kaizen engine adoption", "Kaizen engine"],
    "every ensure re-reads trust; nothing is cached");
  assert.equal(state.keepalives.length, 1, "the reuse path still binds no second keepalive");
  supervisor.dispose();
});
