/**
 * Authenticated cross-activation adoption (CODEX A-05). The Python daemon already refuses a duplicate
 * with DENIED_DAEMON_ALREADY_RUNNING and the EngineSupervisor already single-flights spawns WITHIN one
 * activation. The gap this module closes is CROSS-activation: a VSIX reinstall/reload builds a fresh
 * supervisor with no memory of a daemon a prior activation started, so a later activation cannot tell
 * "the engine I started is still running" from "some engine is running" without persisting something.
 *
 * What may be persisted, and what that record may authorize, are both narrow. The record is written
 * only AFTER an engine has authenticated itself through a `status` reply carrying its own pid, its own
 * per-run nonce, and the workspace root it governs; and the record authorizes exactly one thing —
 * recognising that same engine on a later activation. It authorizes no termination of any kind. The
 * previous design proved identity by reading a pid's command line and matching `kaizen.py daemon run`
 * against it, then force-killed that pid: a command line is not an authenticated proof (a venv launcher
 * pair need not even show the same one), and a pid persisted at spawn time had been proven by nothing
 * at all. Both are gone. The only force-kill left in the extension is EngineSupervisor.killChild(),
 * which acts on the child handle this activation is holding and can therefore never reach a stranger.
 *
 * Pure and vscode-free: the store (context.workspaceState) is injected, so the decision logic is unit
 * testable under node:test with no real process, registry, or DB.
 */

import type { LoopbackResponse } from "./protocol";

/** The identity an engine proved about itself through an authenticated `status` reply. */
export interface EngineIdentity {
  /** The ENGINE's own pid as the engine reports it — never a spawned child handle's pid. */
  pid: number;
  /** Per-run nonce, minted by the engine at boot; a successor on a recycled pid mints a different one. */
  nonce: string;
}

/** The persisted identity of the engine a prior activation authenticated for one workspace root. */
export interface DaemonPidRecord extends EngineIdentity {
  workspaceRoot: string;
}

/** Per-workspace persistence of the tracked engine identity (backed by context.workspaceState). */
export interface DaemonPidStore {
  read(): DaemonPidRecord | undefined;
  write(record: DaemonPidRecord): void;
  clear(): void;
}

/** The decision for a persisted record on activation; no variant terminates anything. */
export type PriorDaemonAction =
  | { action: "adopt"; pid: number; nonce: string } // the engine answering is the one we recorded.
  | { action: "upgraded"; pid: number; nonce: string } // a pre-nonce legacy record, rewritten after proof.
  | { action: "none" }; // nothing recorded, nothing proven, or a record the live engine contradicts.

/** Windows paths are case-insensitive; one workspace can surface as `D:\ws` and `d:\ws` across activations. */
const canonicalRoot = (root: string): string => {
  // The engine reports `str(Path)` (backslashes on Windows) while VS Code reports uri.fsPath, so the
  // separator and any trailing one are normalized before the comparison, not just the casing.
  const normalized = root.replace(/[\\/]+/g, "/").replace(/\/+$/, "");
  return process.platform === "win32" ? normalized.toLowerCase() : normalized;
};

const usablePid = (pid: unknown): pid is number => typeof pid === "number" && Number.isInteger(pid) && pid > 0;

/**
 * Extract the engine identity a `status` reply proves, or undefined when it proves none.
 *
 * All four conditions are load-bearing: `status === "OK"` because a denial answers on the same socket;
 * pid and nonce because together they survive pid reuse; and the workspace root because one machine
 * runs one engine per workspace and adopting another workspace's engine would silently govern the
 * wrong tree. Every field is supplied by `runtime_loop.status_payload`.
 */
export function authenticateEngineIdentity(
  reply: LoopbackResponse | undefined,
  workspaceRoot: string,
): EngineIdentity | undefined {
  if (!reply || reply.status !== "OK") return undefined;
  const { pid, nonce, workspace_root: reported } = reply as { pid?: unknown; nonce?: unknown; workspace_root?: unknown };
  if (!usablePid(pid)) return undefined;
  if (typeof nonce !== "string" || !nonce.trim()) return undefined;
  if (typeof reported !== "string" || canonicalRoot(reported) !== canonicalRoot(workspaceRoot)) return undefined;
  return { pid, nonce };
}

/**
 * Decide what to do with the record a prior activation persisted for this workspace root.
 *
 * `identity` is what the engine currently answering has PROVEN about itself (undefined when nothing
 * answered or the reply failed authentication). With no proof there is no decision to make: the record
 * is left untouched, because it authorizes nothing and a transport outage must not cost the next
 * activation its adoption hint. With proof, the record must agree on pid AND nonce to be adopted; a
 * legacy record from before nonces existed may be upgraded once the engine confirms its pid, which is
 * the one migration A-05 permits. Anything else is a record the live engine contradicts, and it is
 * cleared — never acted on.
 */
export function adoptPriorDaemon(
  store: DaemonPidStore,
  workspaceRoot: string,
  identity: EngineIdentity | undefined,
): PriorDaemonAction {
  const record = store.read();
  if (!record) return { action: "none" };
  if (canonicalRoot(record.workspaceRoot ?? "") !== canonicalRoot(workspaceRoot)) {
    store.clear(); // a record for a different root is never this workspace's engine.
    return { action: "none" };
  }
  if (!identity) return { action: "none" };
  if (!usablePid(record.pid) || record.pid !== identity.pid) {
    store.clear();
    return { action: "none" };
  }
  if (typeof record.nonce !== "string" || !record.nonce.trim()) {
    const upgraded: DaemonPidRecord = { pid: identity.pid, workspaceRoot, nonce: identity.nonce };
    store.write(upgraded);
    return { action: "upgraded", pid: identity.pid, nonce: identity.nonce };
  }
  if (record.nonce !== identity.nonce) {
    // Same pid, different run: the OS recycled the number, or the engine restarted. Not ours.
    store.clear();
    return { action: "none" };
  }
  return { action: "adopt", pid: identity.pid, nonce: identity.nonce };
}
