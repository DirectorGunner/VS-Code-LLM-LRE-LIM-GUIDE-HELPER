/**
 * On-demand governance engine supervisor. The extension runs its engine as a
 * silent owned child of the extension host (same Python supervisor, loopback, and worker protocols
 * as the visible fleet daemon), spawned lazily on the first turn-starting user action and reused for
 * every later turn. A per-window engine/keepalive connection registers this window; the engine
 * self-quiesces only when the last keepalive drops (its --parent-watch/refcount rule), and its stdin
 * is held open so its stdin-EOF watch fires an immediate exit-rule evaluation on extension-host exit.
 *
 * Contract (ensureEngine): if a control token is present and a `status` request answers with an
 * AUTHENTICATED identity (its own pid, its own per-run nonce, and this workspace's root),
 * ADOPT the running engine or fleet daemon (no spawn); otherwise spawn `python kaizen.py daemon run
 * --workspace-root <ws> --parent-watch` with piped stdio and windowsHide, drain its stdout/stderr to
 * the Kaizen output channel, and wait on the existing bounded readiness probe. A spawn-race loser
 * whose child exits early printing DENIED_DAEMON_ALREADY_RUNNING falls back to the adopt path. After
 * adopt-or-spawn, one persistent engine/keepalive connection is opened with a single random window_id
 * per extension-host activation. A keepalive drop marks the connection unavailable so the next
 * ensureEngine reconnects or respawns. Spawn failure (ENOENT etc.) surfaces DAEMON_SPAWN_FAILED with
 * the resolved interpreter path. Ports keep the module vscode-free and node:test-fakeable.
 *
 * Trust. ensureEngine, refreshKeepalive, and the adopt boundary each read the ONE central gate
 * live, via `assertExecutable`. An untrusted workspace therefore adopts nothing, spawns nothing, and binds
 * no keepalive. Revocation is REFUSAL ONLY: an engine already running keeps running, its child handle is
 * not killed, its stdin is not closed, and the keepalive already bound is not dropped, because releasing it would
 * quiesce the engine through its own refcount rule, which is termination by another name. EXT-107 requires
 * that revoking trust "MUST block new executable actions and MUST NOT terminate an existing process on
 * process id alone"; blocking is this module's whole obligation, and the engine's stdin-EOF plus refcount
 * rules remain the only things that ever stop it.
 */

import { randomUUID } from "node:crypto";
import * as path from "node:path";
import { DAEMON_READINESS_ATTEMPTS, DAEMON_READINESS_INTERVAL_MS } from "./startDaemon";
import { authenticateEngineIdentity, type EngineIdentity } from "./daemonPidTracker";
import type { LoopbackResponse, PersistentConnection } from "./protocol";

/** Structured outcome of one ensureEngine attempt; the caller renders banners from the failure codes. */
export interface EngineEnsureResult {
  ok: boolean;
  owner?: "extension-silent" | "visible-terminal";
  code?: "DAEMON_SPAWN_FAILED" | "DAEMON_UNREACHABLE";
  message?: string;
}

/** Minimal child-process surface the supervisor drives; a fake implements it for node:test. */
export interface EngineChildPort {
  /** OS pid of the spawned daemon; undefined only when the launch never produced one (immediate error). */
  readonly pid?: number;
  readonly stdout: { on(event: "data", listener: (chunk: unknown) => void): void } | null;
  readonly stderr: { on(event: "data", listener: (chunk: unknown) => void): void } | null;
  readonly stdin: { end?(): void } | null;
  on(event: "exit", listener: (code: number | null) => void): void;
  on(event: "error", listener: (error: Error) => void): void;
  /** Node's ChildProcess.kill: true when the signal was delivered, false otherwise (an exited process answers false). */
  kill(): boolean;
}

/** Injected side-effect ports; the vscode/child_process bindings live in the activation adapter. */
export interface EngineSupervisorPorts {
  /**
   * The ONE central trust gate, bound to `ExecutableAuthority.assert`. Throws `ExecutableDenied`
   * when the workspace is untrusted at the instant it is called: a LIVE read, never a cached flag.
   *
   * Required, not optional: `resolvePython()` gates the spawn boundary only incidentally, because a spawn
   * needs an interpreter path, and adopting an already-running engine needs none. A port that a caller
   * could omit would leave that asymmetry exactly where it was.
   */
  assertExecutable(action: string): void;
  /** Absolute resolved interpreter path used both to spawn and to name a DAEMON_SPAWN_FAILED banner. */
  resolvePython(): string;
  /** kaizenRoot (supervisor/DB/loopback root) and the workspace being governed. */
  roots(): { kaizenRoot: string; workspaceRoot: string };
  /**
   * The OWNING extension-host pid passed to `--parent-watch <pid>` so the daemon's parent-death watch
   * tracks the real owner rather than a stale construction-time ppid. Omit it in
   * tests that assert the bare-flag behavior; the activation adapter binds it to process.pid.
   */
  ownerPid?(): number | undefined;
  /** Environment overlay for the spawned child (selected loopback endpoints), like startDaemon. */
  environment(): Record<string, string>;
  /** True only when a control.token file is present (a daemon or engine may be live). */
  hasToken(): boolean;
  /** One `status` loopback request; resolves to the reply or rejects on transport outage. */
  status(): Promise<LoopbackResponse>;
  /** Spawn the engine child; throws (e.g. ENOENT) when the interpreter cannot be launched. */
  spawn(python: string, args: string[], env: Record<string, string>): EngineChildPort;
  /** Bounded readiness probe (existing waitForDaemonReady bound to a status probe). */
  waitForReady(): Promise<boolean>;
  /** Open the persistent engine/keepalive connection with the supplied window_id. */
  openKeepalive(windowId: string): Promise<PersistentConnection>;
  /**
   * Persist (identity !== undefined) or clear (identity === undefined) the AUTHENTICATED engine
   * identity for this workspace root so a LATER extension activation can recognise the same engine
   * instead of spawning a second one. Only an identity that came out of `authenticateEngineIdentity`
   * may be passed: never persist a pid (such as the spawned child handle's) that nothing
   * has proven belongs to an engine governing this workspace. The activation adapter binds this to the
   * workspaceState-backed store; omit it in tests that do not exercise cross-activation behavior.
   */
  trackEngine?(identity: EngineIdentity | undefined): void;
  /** Sanitized operational log sink (no model/prompt bytes). */
  log(message: string): void;
}

/** Read status.owner as the daemon provenance; unknown provenance defaults to visible-terminal. */
function statusOwner(reply: LoopbackResponse): "extension-silent" | "visible-terminal" {
  return reply.owner === "extension-silent" ? "extension-silent" : "visible-terminal";
}

/**
 * Serialize adopt/spawn/keepalive so concurrent turn-starting actions share one engine. One window_id
 * is minted per activation and reused across reconnects so the server replaces (not duplicates) this
 * window's registration. Never spawned from browsing/history/poll paths; only turn-starting callers
 * invoke ensureEngine().
 */
export class EngineSupervisor {
  private readonly windowId = randomUUID();
  private child: EngineChildPort | undefined;
  private keepalive: PersistentConnection | undefined;
  private keepaliveAlive = false;
  private inFlight: Promise<EngineEnsureResult> | undefined;

  constructor(private readonly ports: EngineSupervisorPorts) {}

  /** Stable per-activation window_id (also the keepalive registration key). */
  get registeredWindowId(): string { return this.windowId; }

  /** True when a live keepalive currently holds the engine open for this window. */
  get connected(): boolean { return this.keepaliveAlive; }

  /** True when this window can immediately stop an adopted or directly tracked engine. */
  get stoppable(): boolean { return this.keepaliveAlive || this.child !== undefined; }

  /**
   * Replace a live keepalive in place so extension install/update/uninstall changes can refresh runtime
   * registrations without spawning or waking an engine. A disconnected supervisor stays zero-process.
   */
  async refreshKeepalive(): Promise<EngineEnsureResult | undefined> {
    const prior = this.keepalive;
    if (!this.keepaliveAlive || !prior) return undefined;
    // Binding a replacement keepalive is itself a new action. Refusing it deliberately leaves `prior`
    // bound: closing it would quiesce the engine through its refcount rule, and a revocation may not
    // terminate a running engine by any route.
    const refused = this.refuseUntrusted("Kaizen engine");
    if (refused) return refused;
    try {
      const replacement = await this.ports.openKeepalive(this.windowId);
      if (replacement.reply.status !== "OK") {
        replacement.close();
        return { ok: false, code: "DAEMON_UNREACHABLE", message: `keepalive refresh refused (${replacement.reply.code ?? replacement.reply.status})` };
      }
      const result = this.activateKeepalive(replacement, "refreshed");
      prior.close();
      return result;
    } catch (error) {
      return { ok: false, code: "DAEMON_UNREACHABLE", message: error instanceof Error ? error.message : String(error) };
    }
  }

  /**
   * Guarantee a reachable engine for a turn-starting action. Idempotent and single-flight: returns
   * the shared in-flight attempt when one is running, reuses a live keepalive without re-probing, and
   * otherwise adopts a running engine or spawns one, then (re)establishes keepalive. Returns a
   * structured result; ok:false carries DAEMON_SPAWN_FAILED (with the interpreter path) or
   * DAEMON_UNREACHABLE for the banner.
   */
  ensureEngine(): Promise<EngineEnsureResult> {
    // EXT-107, and BEFORE the live-keepalive fast path: a turn is a new executable action, so a revocation
    // must block it even when a keepalive bound during the trusted period is still alive. Refusing here
    // covers adopt, spawn, and keepalive reuse at one seam instead of three.
    const refused = this.refuseUntrusted("Kaizen engine");
    if (refused) return Promise.resolve(refused);
    if (this.keepaliveAlive) return Promise.resolve({ ok: true, owner: "extension-silent" });
    if (this.inFlight) return this.inFlight;
    const operation = this.ensureOnce().finally(() => {
      if (this.inFlight === operation) this.inFlight = undefined;
    });
    this.inFlight = operation;
    return operation;
  }

  /** Adopt if a status request answers with a proven identity; else spawn; then bind keepalive. */
  private async ensureOnce(): Promise<EngineEnsureResult> {
    const adopted = await this.tryAdopt();
    if (adopted) return this.bindKeepalive(adopted);
    const spawned = await this.trySpawn();
    if (!spawned.ok) return spawned;
    // A fresh spawn is always the extension-owned silent engine unless status later says otherwise.
    return this.bindKeepalive(spawned.owner ?? "extension-silent");
  }

  /**
   * One `status` round trip, returning the identity it proves. A reply that does not
   * carry this workspace's root plus the engine's own pid and nonce proves nothing, and is treated
   * exactly like no reply at all: it is not adoptable and it is not persistable.
   */
  private async authenticate(): Promise<EngineIdentity | undefined> {
    try {
      const reply = await this.ports.status();
      return authenticateEngineIdentity(reply, this.ports.roots().workspaceRoot);
    } catch {
      return undefined;
    }
  }

  /**
   * Read the ONE central trust gate and turn a refusal into the structured failure every ensureEngine
   * caller already handles. Returns undefined when the action may proceed.
   *
   * The refusal reports DAEMON_SPAWN_FAILED because that is already what an untrusted workspace produced
   * when the interpreter supplier refused inside trySpawn. Keeping one code means a revocation looks the
   * same whether or not an engine happens to be running: it adds nothing to the banner union and reveals
   * nothing about engine state to a workspace that is not trusted to learn it.
   */
  private refuseUntrusted(action: string): EngineEnsureResult | undefined {
    try {
      this.ports.assertExecutable(action);
      return undefined;
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      this.ports.log(`engine action refused: ${message}`);
      return { ok: false, code: "DAEMON_SPAWN_FAILED", message };
    }
  }

  /** Return the status owner when an AUTHENTICATED daemon/engine answers, else undefined. */
  private async tryAdopt(): Promise<"extension-silent" | "visible-terminal" | undefined> {
    // The adopt boundary reads the gate itself rather than inheriting the spawn path's read. Spawning is
    // gated only incidentally, because it needs an interpreter path and the supplier IS the gate; adopting
    // needs no interpreter, so without this it was ungated. Reading here also makes the read happen at the
    // instant of the adopt, which is what covers the second entry from trySpawn's spawn-race fallback.
    if (this.refuseUntrusted("Kaizen engine adoption")) return undefined;
    if (!this.ports.hasToken()) return undefined;
    let reply: LoopbackResponse;
    try {
      reply = await this.ports.status();
    } catch {
      return undefined;
    }
    const identity = authenticateEngineIdentity(reply, this.ports.roots().workspaceRoot);
    if (!identity) {
      if (reply.status === "OK") this.ports.log("engine adopt refused: status proved no identity");
      return undefined;
    }
    const owner = statusOwner(reply);
    this.ports.trackEngine?.(identity);
    this.ports.log(`engine adopt owner=${owner} pid=${identity.pid}`);
    return owner;
  }

  /** Spawn the engine child, drain its streams, hold stdin open, and await readiness. */
  private async trySpawn(): Promise<EngineEnsureResult> {
    const { kaizenRoot, workspaceRoot } = this.ports.roots();
    // Carry the owning extension-host pid so the daemon's parent-death watch tracks the real owner; a
    // bare --parent-watch (no owner pid) watches the construction-time parent.
    const ownerPid = this.ports.ownerPid?.();
    const parentWatchArgs = typeof ownerPid === "number" && ownerPid > 0 ? ["--parent-watch", String(ownerPid)] : ["--parent-watch"];
    const args = [path.join(kaizenRoot, "kaizen.py"), "daemon", "run", "--workspace-root", workspaceRoot, ...parentWatchArgs];
    let child: EngineChildPort;
    let python = "";
    try {
      // Obtaining the interpreter IS a gated executable action: an untrusted workspace or an
      // absent managed environment refuses here. That refusal must surface as an ordinary spawn failure,
      // not as a rejected ensureEngine(), because every caller treats this call as total.
      python = this.ports.resolvePython();
      child = this.ports.spawn(python, args, this.ports.environment());
    } catch (error) {
      const message = `${error instanceof Error ? error.message : String(error)}${python ? ` (interpreter ${python})` : ""}`;
      this.ports.log(`engine spawn failed: ${message}`);
      return { ok: false, code: "DAEMON_SPAWN_FAILED", message };
    }
    this.child = child;
    // The spawned child's pid is deliberately NOT persisted here: at this moment nothing has proven
    // it is an engine, or that it governs this workspace. Persistence happens below, from the
    // identity the engine proves once it is ready.
    let earlyExitDenied = false;
    let earlyStdout = "";
    child.stdout?.on("data", (chunk) => {
      const text = String(chunk);
      if (earlyStdout.length < 8_192) earlyStdout += text;
      if (text.includes("DENIED_DAEMON_ALREADY_RUNNING")) earlyExitDenied = true;
      for (const line of text.split(/\r?\n/)) if (line.trim()) this.ports.log(`engine: ${line.trim().slice(0, 512)}`);
    });
    child.stderr?.on("data", (chunk) => {
      const text = String(chunk);
      // The real `daemon run` child (no --output_json) emits the spawn-race denial via emit_error as human text
      // `DENIED_DAEMON_ALREADY_RUNNING: <detail>` on STDERR, not the stdout JSON drain. Detect the marker on
      // either stream so the spawn-race loser still falls back to the adopt path.
      if (text.includes("DENIED_DAEMON_ALREADY_RUNNING")) earlyExitDenied = true;
      for (const line of text.split(/\r?\n/)) if (line.trim()) this.ports.log(`engine[err]: ${line.trim().slice(0, 512)}`);
    });
    child.on("error", (error) => this.ports.log(`engine process error: ${error.message}`));
    child.on("exit", (code) => {
      this.ports.log(`engine process exit code=${code ?? "null"}`);
      if (this.child === child) {
        this.child = undefined;
        this.ports.trackEngine?.(undefined); // the tracked engine is gone; clear it so nothing adopts it.
      }
    });
    // stdin is deliberately NOT ended: the child's --parent-watch stdin-EOF thread must see EOF only
    // when the extension host itself exits, which triggers the immediate exit-rule evaluation.
    const ready = await this.ports.waitForReady();
    if (ready) {
      // Cross-activation record: written from the identity the READY engine proves about itself, so a
      // later activation recognises this exact run. An engine that cannot authenticate is still a
      // usable engine for this activation; it simply leaves nothing behind for the next one.
      const identity = await this.authenticate();
      if (identity) this.ports.trackEngine?.(identity);
      else this.ports.log("engine spawn ready but proved no identity; nothing persisted");
      this.ports.log("engine spawn ready");
      return { ok: true, owner: "extension-silent" };
    }
    // Spawn-race loser: the child refused because a daemon already owns the lock, so adopt it instead.
    if (earlyExitDenied) {
      const adopted = await this.tryAdopt();
      if (adopted) return { ok: true, owner: adopted };
    }
    this.ports.log("engine spawn readiness probe exhausted");
    return { ok: false, code: "DAEMON_UNREACHABLE", message: "The on-demand engine did not become ready." };
  }

  /** Open (or reuse) the persistent keepalive; a drop marks the connection unavailable for next ensure. */
  private async bindKeepalive(owner: "extension-silent" | "visible-terminal"): Promise<EngineEnsureResult> {
    if (this.keepaliveAlive) return { ok: true, owner };
    try {
      const connection = await this.ports.openKeepalive(this.windowId);
      if (connection.reply.status !== "OK") {
        connection.close();
        return { ok: false, code: "DAEMON_UNREACHABLE", message: `keepalive refused (${connection.reply.code ?? connection.reply.status})` };
      }
      return this.activateKeepalive(connection, "registered");
    } catch (error) {
      return { ok: false, code: "DAEMON_UNREACHABLE", message: error instanceof Error ? error.message : String(error) };
    }
  }

  /** Install one accepted keepalive and ignore close notifications from a replaced predecessor. */
  private activateKeepalive(connection: PersistentConnection, action: "registered" | "refreshed"): EngineEnsureResult {
    this.keepalive = connection;
    this.keepaliveAlive = true;
    const registeredOwner = connection.reply.owner === "visible-terminal" ? "visible-terminal" : "extension-silent";
    this.ports.log(`engine keepalive ${action} window=${this.windowId} owner=${registeredOwner}`);
    void connection.closed.then(() => {
      if (this.keepalive === connection) {
        this.keepaliveAlive = false;
        this.keepalive = undefined;
        this.ports.log(`engine keepalive dropped window=${this.windowId}`);
      }
    });
    return { ok: true, owner: registeredOwner };
  }

  /**
   * Stop-escalation: force-kill the tracked engine child when a graceful `shutdown` did not stop it
   * (null transport reply or unaccepted/unclean proof). Returns true only when a live tracked child was
   * killed. Idempotent: with no tracked child it returns false so the caller can escalate to the terminal.
   * This is the ONLY force-kill path in the extension: there is no pid-based cross-activation
   * reap, so the sole termination authority is the child handle THIS activation is holding, which can
   * never name a process this activation did not start (dispose still relies on stdin-EOF + refcount).
   */
  killChild(): boolean {
    const child = this.child;
    if (!child) return false;
    // An engine that exited while its exit event is still queued answers false: nothing was killed.
    const killed = child.kill();
    this.keepaliveAlive = false;
    this.keepalive?.close();
    this.keepalive = undefined;
    this.child = undefined;
    this.ports.trackEngine?.(undefined); // the tracked engine is killed or already gone; clear it.
    const outcome = killed ? "force-killed" : "kill not delivered";
    this.ports.log(`engine child ${outcome} on stop escalation window=${this.windowId}`);
    return killed;
  }

  /** Drop the keepalive (deregisters this window) and release the child reference on host teardown. */
  dispose(): void {
    this.keepaliveAlive = false;
    this.keepalive?.close();
    this.keepalive = undefined;
    // Do not force-kill the child: its stdin-EOF watch and refcount rule quiesce it after the linger.
    this.child?.stdin?.end?.();
    this.child = undefined;
  }
}

/** Build the readiness probe used by ensureEngine from the existing bounded daemon-readiness contract. */
export function engineReadinessOptions(): { attempts: number; intervalMs: number } {
  return { attempts: DAEMON_READINESS_ATTEMPTS, intervalMs: DAEMON_READINESS_INTERVAL_MS };
}
