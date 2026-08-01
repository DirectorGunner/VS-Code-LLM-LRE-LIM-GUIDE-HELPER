/** Small display and session-index projections shared by panel manager layers. */

import type { PanelMetadata } from "./panelState";
import type { SessionIndexUpdate } from "./sessionIndex";
import type { AcceptedSessionBinding } from "./chat-panel-manager-types";

export function panelTitle(record: PanelMetadata): string {
  return record.title || "Agent Kaizen Chat";
}

/** Derive a compact viewer label from the trailing path segment without importing host path modules. */
export function fileLabel(sourcePath: string): string {
  const segments = sourcePath.split(/[\\/]/).filter((segment) => segment.length > 0);
  return segments.at(-1) ?? sourcePath;
}

/** Reduce any host read/save failure to one visible message, appending a typed code when present. */
export function errorMessage(error: unknown): string {
  const base = error instanceof Error ? error.message : String(error);
  const code = error && typeof error === "object" && "code" in error && typeof error.code === "string" ? ` [${error.code}]` : "";
  return `${base}${code}`;
}

/** Prove that one authoritative session/list response contains the accepted session/run pair. */
export function sessionIndexContains(update: SessionIndexUpdate, binding: AcceptedSessionBinding): boolean {
  if (update.error || !update.response || !Array.isArray(update.response.sessions)) return false;
  return update.response.sessions.some((value) => {
    if (!value || typeof value !== "object" || Array.isArray(value)) return false;
    const row = value as Record<string, unknown>;
    if (row.session_id !== binding.sessionId) return false;
    if (row.latest_run_id === binding.agentRunId) return true;
    return Array.isArray(row.runs) && row.runs.some((run) => !!run && typeof run === "object" && !Array.isArray(run) && (run as Record<string, unknown>).id === binding.agentRunId);
  });
}
