/**
 * Pure UI-state logic (v8 M8, plan §D) — no vscode/net imports so every rule here is unit-testable:
 * unowned-session read-only gating, the dynamic engine-lane list (absent reserved lane greys out,
 * never a hard-coded engine set), and the persisted pane↔session bindings + per-session replay
 * cursors that make panes survive a VS Code reload.
 */

import { UI_TEXT } from "./uiText";

/** Session fence metadata; node_epoch is authoritative only at the server attach boundary. */
export interface SessionInfo {
  id: string;
  title?: string | null;
  owning_node?: string | null;
  node_epoch?: number | null;
  state?: string;
  summary?: string;
  engine?: string;
}

const SESSION_LABEL_CODE_POINTS = 48;

/** Full human-facing session name; the opaque durable id remains identity only. */
export function sessionFullName(session: SessionInfo): string {
  return cleanSessionText(session.title) ?? cleanSessionText(session.summary) ?? UI_TEXT.sessions.untitled;
}

/** Tree label bounded by Unicode code points, with one ellipsis inside the 48-code-point limit. */
export function sessionDisplayName(session: SessionInfo): string {
  const fullName = sessionFullName(session);
  const codePoints = Array.from(fullName);
  return codePoints.length <= SESSION_LABEL_CODE_POINTS
    ? fullName
    : `${codePoints.slice(0, SESSION_LABEL_CODE_POINTS - 1).join("")}…`;
}

/** Full native tooltip: copy affordance first, then the untruncated human-facing name. */
export function sessionDisplayTooltip(sessionId: string, fullName: string): string {
  return UI_TEXT.sessions.copyTooltip(sessionId, fullName);
}

/** Pure presentation contract used by the tree renderer and exact-copy tests. */
export function sessionTreePresentation(sessionId: string, session: SessionInfo): {
  label: string;
  fullName: string;
  tooltip: string;
  copyId: string;
  copyTitle: string;
} {
  const fullName = sessionFullName(session);
  return {
    label: sessionDisplayName(session),
    fullName,
    tooltip: sessionDisplayTooltip(sessionId, fullName),
    copyId: sessionId,
    copyTitle: UI_TEXT.sessions.copyCommandTitle,
  };
}

function cleanSessionText(value: unknown): string | undefined {
  return typeof value === "string" && value.trim() ? value.trim() : undefined;
}

/** §D: unowned sessions are READ-ONLY. A session is owned here iff it carries no fence at all
 * (single-node plane) or its owning_node IS this daemon's fleet node. */
export function isReadOnly(session: SessionInfo, myNodeId: string | null): boolean {
  const owner = session.owning_node ?? null;
  if (owner === null) return false;
  return owner !== myNodeId;
}

/** UIX-021 (fix F2/F4): truthful per-platform runtime row state. "owned" = a live visible Agent Kaizen
 * terminal owns the process (Stop is offered); "external" = the configured endpoint answers but no owned
 * terminal exists (Agent Kaizen uses it, never manages or stops it); false = stopped. */
export type RuntimeRunState = "owned" | "external" | false;

/** Fold terminal ownership and the last observed endpoint externality into one row state; ownership wins. */
export function runtimeRunState(ownedTerminalLive: boolean, externalEndpointObserved: boolean): RuntimeRunState {
  if (ownedTerminalLive) return "owned";
  return externalEndpointObserved ? "external" : false;
}

export interface Lane {
  engine: string;
  present: boolean;
}

/** The reserved-but-not-yet-registered lane set (§2 reserved Claude value space; M-CLAUDE registers
 * the adapter, at which point the daemon reports it and the lane un-greys with ZERO UI change). */
export const RESERVED_LANES = ["claude"];

/** Engine lanes from the daemon's ADAPTER REGISTRATION (status.engines), plus reserved lanes greyed
 * when absent. Never hard-codes the registered set. */
export function laneItems(engines: string[], reserved: string[] = RESERVED_LANES): Lane[] {
  const present = new Set(engines);
  const all = [...new Set([...engines, ...reserved])];
  return all.map((engine) => ({ engine, present: present.has(engine) }));
}

/** Persisted pane bindings; each cursor is the high-water rendered timeline length. */
export interface Bindings {
  sessions: string[];
  cursors: Record<string, number>;
}

/** Empty persisted bindings and cursor watermarks. */
export const EMPTY_BINDINGS: Bindings = { sessions: [], cursors: {} };

/** Append a session binding idempotently. */
export function bindSession(b: Bindings, sessionId: string): Bindings {
  return b.sessions.includes(sessionId) ? b : { ...b, sessions: [...b.sessions, sessionId] };
}

/** Remove a session binding and its replay cursor. */
export function unbindSession(b: Bindings, sessionId: string): Bindings {
  const cursors = { ...b.cursors };
  delete cursors[sessionId];
  return { sessions: b.sessions.filter((s) => s !== sessionId), cursors };
}

/** Advance a session's replay cursor to the rendered timeline length; returns how many events were
 * NEW since the last render (the reload-survival contract: cursors persist, so a reloaded pane knows
 * what it has already shown). */
export function advanceCursor(b: Bindings, sessionId: string, timelineLength: number): { bindings: Bindings; newEvents: number } {
  const seen = b.cursors[sessionId] ?? 0;
  const highWater = Math.max(seen, timelineLength);
  return {
    bindings: { ...b, cursors: { ...b.cursors, [sessionId]: highWater } },
    newEvents: Math.max(0, timelineLength - seen),
  };
}
