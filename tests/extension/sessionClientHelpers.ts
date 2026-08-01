/**
 * Shared fixtures for the SessionClient test family (sessionClient.*.test.ts). Two layers exist:
 *   REAL TRANSPORT (fakeDaemon over the true pipe/UDS): session/start binds the run then the long-poll
 *     pump streams scripted session/events batches, advances the gapless cursor, stops on terminal, and
 *     approve() sends the exact {correlation_id, session_id, decision} wire shape (asserted off the
 *     daemon's request recorder).
 *   INJECTED RequestFn (deterministic, no sockets): DaemonUnreachable -> backoff+resume from the same
 *     cursor (no skips/dupes), and dispose() stops polling.
 */

import type { WireEvent } from "../../extension/src/webviewProtocol";

export const WORKSPACE_ROOT = process.cwd();
export const startRequest = (engine = "local_llm", prompt = "hi") => ({
  engine,
  prompt,
  workspace_root: WORKSPACE_ROOT,
  profile: {
    permission_mode: "plan" as const,
    auth_mode: engine === "local_llm" ? ("none" as const) : ("subscription" as const),
  },
});
export const startOk = (agentRunId = "run1") => ({ status: "OK", session_id: "s1", agent_run_id: agentRunId, workspace_root: WORKSPACE_ROOT });

/** Flush one macrotask turn so tests can prove a deferred pump has not started. */
export const tick = (): Promise<void> => new Promise((r) => setImmediate(r));
/** Await a predicate with a hard cap so a stuck pump fails the test instead of hanging. */
export async function until(pred: () => boolean, label: string, capMs = 3000): Promise<void> {
  const start = Date.now();
  while (!pred()) {
    if (Date.now() - start > capMs) throw new Error(`until() timed out waiting for ${label}`);
    await new Promise((r) => setTimeout(r, 5));
  }
}

export function evt(sequence_no: number, kind: string, marker: string): WireEvent {
  return { sequence_no, event_kind: kind, marker, summary: `${kind}/${marker}` };
}
