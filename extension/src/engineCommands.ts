/**
 * Fleet-daemon start/stop command handlers (plan v6 D21 / P1R), extracted from extension.ts. Under
 * D21 the visible-terminal daemon is the FLEET/multi-machine surface only; the silent on-demand engine
 * has no chat-side Start. Start Daemon therefore becomes fleet-scoped ("Kaizen: Start Fleet Daemon"),
 * and clicking it while a silent engine already serves this workspace (status.owner=="extension-silent")
 * refuses with guidance instead of a handoff. Stop Daemon is unchanged mechanically — it gracefully
 * stops whichever process holds the loopback lock (engine or fleet daemon) — and keeps its generic title.
 *
 * The module is vscode-free: activation injects the message/terminal/readiness/shutdown ports so the
 * fleet-refusal and start/stop control flow is unit-testable under node:test.
 */

import type { LoopbackResponse } from "./protocol";
import { DaemonShutdownProof, shutdownProof } from "./daemonConnection";

/** Shown when Start Fleet Daemon is clicked while the silent on-demand engine owns the lock. */
export const FLEET_ENGINE_ACTIVE_MESSAGE =
  "An on-demand engine is serving this workspace; stop it first (Agent Kaizen: Stop Daemon), then start the fleet daemon.";

/** Injected side-effects for the fleet start handler; kept narrow so tests can fake each one. */
export interface FleetStartPorts {
  /** True when kaizenRoot and workspaceRoot both resolve; false surfaces the master-select guidance. */
  rootsAvailable(): boolean;
  /** Master-select/installer guidance when roots are unavailable; returns after any user follow-up. */
  requireRoots(): Promise<void>;
  /** One `status` loopback request, or null on transport outage. */
  status(): Promise<LoopbackResponse | null>;
  /** Informational refusal message (fleet-scoped guidance); no state change. */
  informRefused(message: string): void;
  /** Perform the existing visible-terminal start + bounded readiness probe + refresh. */
  startVisibleFleetDaemon(): Promise<void>;
  /** Sanitized operational log sink. */
  log(message: string): void;
}

/**
 * True when the fleet-daemon start must refuse: a live silent on-demand engine
 * (status.owner=="extension-silent") already owns the workspace lock. Exported so both the reusable
 * helper and the extension.ts inline handler share one predicate.
 */
export function fleetStartRefusedForSilentEngine(reply: LoopbackResponse | null): boolean {
  return reply?.status === "OK" && reply.owner === "extension-silent";
}

/**
 * Fleet-scoped Start Daemon handler. Refuses when a silent engine already owns the workspace lock;
 * otherwise performs the unchanged visible-terminal start. Requires resolved roots first.
 */
export async function runStartFleetDaemon(ports: FleetStartPorts): Promise<void> {
  if (!ports.rootsAvailable()) {
    await ports.requireRoots();
    return;
  }
  const reply = await ports.status();
  if (fleetStartRefusedForSilentEngine(reply)) {
    ports.log("fleet daemon start refused: on-demand engine owns the workspace lock");
    ports.informRefused(FLEET_ENGINE_ACTIVE_MESSAGE);
    return;
  }
  await ports.startVisibleFleetDaemon();
}

/** The surfaced outcome of a Stop action; the caller renders it to the user (never a silent return). */
export type StopDaemonOutcome = "stopped-gracefully" | "force-stopped" | "force-killed" | "nothing-found";

/** Injected side-effects for the generic Stop handler; graceful-first then process-kill escalation. */
export interface StopDaemonPorts {
  /** Modal confirmation (active conversations/runs will be finalized); false aborts the stop. */
  confirm(): Promise<boolean>;
  /** Cancel any in-flight readiness probe before shutting down. */
  cancelReadiness(): void;
  /** Send the graceful `shutdown` loopback op; null on transport outage. */
  shutdown(): Promise<LoopbackResponse | null>;
  /** Apply the resolved shutdown proof (connection relabel + scheduled refresh). */
  applyProof(proof: DaemonShutdownProof): void;
  /** Force-kill the tracked silent engine child; true only when a live child was killed. */
  killEngineChild(): boolean;
  /** Dispose the visible daemon terminal (the terminal IS the fleet daemon process); true when found. */
  disposeVisibleTerminal(): boolean;
  /** Surface the resolved outcome to the user (graceful | repeated immediate | escalation | absent). */
  report(outcome: StopDaemonOutcome): void;
  /** Sanitized operational log sink. */
  log(message: string): void;
}

/**
 * Generic Stop Daemon handler. Confirms, cancels readiness, and sends a graceful `shutdown` (stops
 * whichever process — engine or fleet daemon — holds the lock). ESCALATION (fix daemon-lifecycle): when
 * the transport gives no reply (daemon unreachable while a process is alive) OR the proof is unaccepted or
 * unclean, it force-kills the tracked engine child and disposes the visible daemon terminal so a wedged or
 * duplicate daemon is actually stopped rather than left running. The outcome is always surfaced to the
 * user — the handler never silently returns after the confirmation.
 */
export async function runStopDaemon(ports: StopDaemonPorts): Promise<void> {
  if (!(await ports.confirm())) return;
  await runConfirmedStopDaemon(ports);
}

/** Create one shared repeat-aware command: first invocation is graceful; a repeat forces immediately. */
export function createStopDaemonHandler(ports: StopDaemonPorts): () => Promise<void> {
  let active: { forceRequested: boolean; promise: Promise<void> } | undefined;
  const forceActive = (operation: { forceRequested: boolean }): void => {
    if (operation.forceRequested) return;
    operation.forceRequested = true;
    ports.cancelReadiness();
    const killedChild = ports.killEngineChild();
    const disposedTerminal = ports.disposeVisibleTerminal();
    ports.log(`daemon repeated Stop forced immediately killedChild=${killedChild} disposedTerminal=${disposedTerminal}`);
    ports.report(killedChild || disposedTerminal ? "force-stopped" : "nothing-found");
  };
  return async (): Promise<void> => {
    if (active) {
      forceActive(active);
      return;
    }
    if (!(await ports.confirm())) return;
    if (active) {
      forceActive(active);
      return;
    }
    const operation = { forceRequested: false, promise: Promise.resolve() };
    active = operation;
    operation.promise = runConfirmedStopDaemon(ports, () => operation.forceRequested).finally(() => {
      if (active === operation) active = undefined;
    });
    await operation.promise;
  };
}

/** Execute one already-confirmed graceful attempt, suppressing its late result after a repeated force. */
async function runConfirmedStopDaemon(ports: StopDaemonPorts, forceRequested: () => boolean = () => false): Promise<void> {
  ports.cancelReadiness();
  const response = await ports.shutdown();
  if (forceRequested()) return;
  const proof = response === null ? null : shutdownProof(response);
  if (proof) {
    ports.log(`daemon shutdown accepted=${proof.accepted} childrenClean=${proof.childrenClean} recoveryRequired=${proof.recoveryRequired}`);
    ports.applyProof(proof);
  } else {
    ports.log("daemon shutdown produced no transport reply; escalating to process kill");
  }
  // Graceful stop is proven only by an accepted, cleanly-reaped shutdown. Anything else (null reply,
  // unaccepted, or unclean children) escalates to a force kill of the tracked child + visible terminal.
  if (proof?.accepted && proof.childrenClean) {
    // Settlement is proven at this point; the visible terminal only holds a dying shell, so dispose it
    // now rather than leaving a dead panel behind the graceful path.
    ports.disposeVisibleTerminal();
    ports.report("stopped-gracefully");
    return;
  }
  const killedChild = ports.killEngineChild();
  const disposedTerminal = ports.disposeVisibleTerminal();
  if (killedChild || disposedTerminal) {
    ports.log(`daemon stop escalation killedChild=${killedChild} disposedTerminal=${disposedTerminal}`);
    ports.report("force-killed");
    return;
  }
  ports.report("nothing-found");
}
