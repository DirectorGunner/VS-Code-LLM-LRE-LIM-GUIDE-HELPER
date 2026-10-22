/** Deterministic workflow list/event projection with hostile provider strings treated as plain data. */

import type { WireEvent, WorkflowRecordView } from "./webviewProtocol";

const TERMINAL = new Set<WorkflowRecordView["state"]>(["completed", "failed", "killed", "failed_to_start"]);
const STATES = new Set<WorkflowRecordView["state"]>([
  "launching", "running", "paused", "stopping", "completed", "failed", "killed", "failed_to_start", "control_lost", "unknown",
]);
const PROJECTION_SOURCES = new Map<string, { source: "kaizen" | "external"; authority: "owned" | "observational" }>([
  ["workflow_projection_v1", { source: "kaizen", authority: "owned" }],
  ["workflow_external_projection_v1", { source: "external", authority: "observational" }],
]);
const WORKFLOW_RECORD_LIMIT = 2_000;

/** Own stable workflow rows and deduplicate replayed event occurrences. */
export class WorkflowProjection {
  private readonly records = new Map<string, WorkflowRecordView>();
  private readonly seenEvents = new Set<string>();
  private omittedRecords = 0;
  private static readonly SEEN_EVENT_LIMIT = 20_000;

  /** Return defensive newest-first rows. */
  snapshot(): WorkflowRecordView[] {
    return [...this.records.values()]
      .sort((left, right) => right.sequenceNo - left.sequenceNo || left.id.localeCompare(right.id))
      .map((record) => ({ ...record, controls: { ...record.controls } }));
  }

  /** Merge a durable list without deleting cached rows omitted by pagination or disconnection. */
  mergeList(value: unknown, ownerSessionId?: string, ownerRunId?: string): void {
    if (!Array.isArray(value)) return;
    const normalized: WorkflowRecordView[] = [];
    for (const raw of value) {
      const record = normalizeRecord(raw, ownerSessionId, ownerRunId);
      if (record) normalized.push(record);
    }
    const retained = normalized.slice(-WORKFLOW_RECORD_LIMIT);
    this.omittedRecords = Math.max(this.omittedRecords, normalized.length - retained.length);
    for (const record of retained) {
      const prior = this.records.get(record.id);
      this.store(record.id, prior ? mergeRecord(prior, record) : record);
    }
  }

  /** Fold ordered workflow wire events; unrelated events and duplicate sequence identities are ignored. */
  ingest(events: readonly WireEvent[], fallbackSessionId?: string, fallbackRunId?: string): void {
    for (const event of events) {
      const body = eventBody(event);
      const projection = PROJECTION_SOURCES.get(bounded(body.schema, 64) ?? "");
      if (event.event_kind !== "verification" || !projection) continue;
      const id = bounded(body.workflow_id ?? body.id ?? event.workflow_id, 128);
      if (!id) continue;
      const runId = bounded(body.agent_run_id, 128);
      const sessionId = bounded(body.session_id, 128);
      if (!runId || !sessionId || (event.agent_run_id !== undefined && event.agent_run_id !== runId)) continue;
      if ((fallbackRunId && runId !== fallbackRunId) || (fallbackSessionId && sessionId !== fallbackSessionId)) continue;
      const occurrence = `${runId}:${event.sequence_no}`;
      if (this.seenEvents.has(occurrence)) continue;
      this.seenEvents.add(occurrence);
      while (this.seenEvents.size > WorkflowProjection.SEEN_EVENT_LIMIT) this.seenEvents.delete(this.seenEvents.values().next().value as string);
      const prior = this.records.get(id) ?? baseRecord(id, projection.source, projection.authority, sessionId, runId);
      if (safeSequence(event.sequence_no) <= prior.sequenceNo) continue;
      const nextState = eventState(event, body, prior.state);
      const controls = projection.source === "external" ? {} : Object.hasOwn(body, "controls") ? normalizeControls(body.controls) : prior.controls;
      const next: WorkflowRecordView = {
        ...prior,
        state: TERMINAL.has(prior.state) && !TERMINAL.has(nextState) ? prior.state : nextState,
        source: projection.source,
        authority: projection.authority,
        controlConfidence: projection.source === "external" ? "none" : bounded(body.control_confidence, 64) ?? prior.controlConfidence,
        controls,
        sequenceNo: Math.max(prior.sequenceNo, safeSequence(event.sequence_no)),
        ...(bounded(body.task_id ?? body.provider_task_id, 128) ? { providerTaskId: bounded(body.task_id ?? body.provider_task_id, 128) } : {}),
        ...(bounded(body.run_id ?? body.provider_run_id, 128) ? { providerRunId: bounded(body.run_id ?? body.provider_run_id, 128) } : {}),
        ...(bounded(body.title ?? body.name, 256) ? { title: bounded(body.title ?? body.name, 256) as string } : {}),
        ...(bounded(body.description ?? body.summary ?? event.summary, 4_096) ? { description: bounded(body.description ?? body.summary ?? event.summary, 4_096) } : {}),
        ...(bounded(body.last_tool, 256) ? { lastTool: bounded(body.last_tool, 256) } : {}),
        ...(safeNumber(body.duration_ms) !== undefined ? { durationMs: safeNumber(body.duration_ms) } : {}),
        ...(bounded(body.revision_id ?? body.source_revision_id, 128) ? { revisionId: bounded(body.revision_id ?? body.source_revision_id, 128) } : {}),
      };
      this.store(id, next);
    }
  }

  /** Enter stopping after one accepted Stop request without fabricating killed terminal state. */
  markStopping(id: string): void {
    const record = this.records.get(id);
    if (record && !TERMINAL.has(record.state)) this.records.set(id, { ...record, state: "stopping" });
  }

  /** Restore one request-admission snapshot after a definitive Stop denial. */
  restore(record: WorkflowRecordView): void {
    const current = this.records.get(record.id);
    if (current?.state === "stopping" && current.sequenceNo === record.sequenceNo) this.records.set(record.id, { ...record, controls: { ...record.controls } });
  }

  /** Retain readable rows but mark owned nonterminal controls lost after query disconnection. */
  markControlLost(ownerRunId?: string): void {
    for (const [id, record] of this.records) {
      if (record.source === "kaizen" && (!ownerRunId || record.agentRunId === ownerRunId)) {
        this.records.set(id, { ...record, state: TERMINAL.has(record.state) ? record.state : "control_lost", controlConfidence: "lost", controls: {} });
      }
    }
  }

  /** Read one defensive record by stable Kaizen occurrence identity. */
  get(id: string): WorkflowRecordView | undefined {
    const record = this.records.get(id);
    return record ? { ...record, controls: { ...record.controls } } : undefined;
  }

  /** Return the number of records evicted by the global local-memory bound. */
  omittedCount(): number { return this.omittedRecords; }

  /** Store one record and evict oldest-discovered rows while retaining explicit omission truth. */
  private store(id: string, record: WorkflowRecordView): void {
    this.records.set(id, record);
    while (this.records.size > WORKFLOW_RECORD_LIMIT) {
      const oldest = this.records.keys().next().value as string | undefined;
      if (!oldest) break;
      this.records.delete(oldest);
      this.omittedRecords = Math.min(Number.MAX_SAFE_INTEGER, this.omittedRecords + 1);
    }
  }
}

/** Normalize a list row and force external observations to read-only authority. */
function normalizeRecord(value: unknown, ownerSessionId?: string, ownerRunId?: string): WorkflowRecordView | undefined {
  if (!value || typeof value !== "object" || Array.isArray(value)) return undefined;
  const row = value as Record<string, unknown>;
  const id = bounded(row.workflow_id ?? row.id, 128);
  if (!id) return undefined;
  if (row.source !== "external" && row.source !== "kaizen") return undefined;
  const source = row.source;
  const authority = row.authority === "owned" || row.authority === "observational" ? row.authority : undefined;
  if (!authority) return undefined;
  if ((source === "external" && authority !== "observational") || (source === "kaizen" && authority !== "owned")) return undefined;
  const sessionId = bounded(row.session_id, 128);
  const runId = bounded(row.agent_run_id, 128);
  if ((ownerSessionId && sessionId !== ownerSessionId) || (ownerRunId && runId !== ownerRunId)) return undefined;
  const rawState = bounded(row.state, 64);
  const state = rawState && STATES.has(rawState as WorkflowRecordView["state"]) ? rawState as WorkflowRecordView["state"] : "unknown";
  const controls = source === "external" ? {} : normalizeControls(row.controls);
  const controlConfidence = source === "external" ? "none" : bounded(row.control_confidence, 64);
  return {
    id,
    title: bounded(row.title ?? row.name ?? row.workflow_name, 256) ?? `Workflow ${id.slice(0, 8)}`,
    state,
    source,
    authority,
    freshness: bounded(row.freshness, 64) ?? (row.stale === true ? "stale" : "current"),
    ...(controlConfidence ? { controlConfidence } : {}),
    controls,
    sequenceNo: safeSequence(row.sequence_no),
    ...(sessionId ? { sessionId } : {}),
    ...(runId ? { agentRunId: runId } : {}),
    ...(bounded(row.task_id ?? row.provider_task_id, 128) ? { providerTaskId: bounded(row.task_id ?? row.provider_task_id, 128) } : {}),
    ...(bounded(row.run_id ?? row.provider_run_id, 128) ? { providerRunId: bounded(row.run_id ?? row.provider_run_id, 128) } : {}),
    ...(bounded(row.description ?? row.summary, 4_096) ? { description: bounded(row.description ?? row.summary, 4_096) } : {}),
    ...(bounded(row.last_tool ?? row.last_tool_name, 256) ? { lastTool: bounded(row.last_tool ?? row.last_tool_name, 256) } : {}),
    ...(safeNumber(row.duration_ms) !== undefined ? { durationMs: safeNumber(row.duration_ms) } : {}),
    ...(bounded(row.revision_id ?? row.source_revision_id, 128) ? { revisionId: bounded(row.revision_id ?? row.source_revision_id, 128) } : {}),
  };
}

/** Create the minimum explicitly sourced row for an event-first workflow. */
function baseRecord(id: string, source: "kaizen" | "external", authority: "owned" | "observational", sessionId?: string, agentRunId?: string): WorkflowRecordView {
  return { id, title: `Workflow ${id.slice(0, 8)}`, state: "unknown", source, authority, freshness: "current", ...(source === "external" ? { controlConfidence: "none" } : {}), controls: {}, sequenceNo: 0, ...(sessionId ? { sessionId } : {}), ...(agentRunId ? { agentRunId } : {}) };
}

/** Merge a list refresh without regressing terminal or higher-sequence state. */
function mergeRecord(prior: WorkflowRecordView, next: WorkflowRecordView): WorkflowRecordView {
  if (prior.sequenceNo > next.sequenceNo || (TERMINAL.has(prior.state) && !TERMINAL.has(next.state))) return { ...prior, ...next, state: prior.state, sequenceNo: prior.sequenceNo, controls: { ...next.controls } };
  return { ...prior, ...next, controls: { ...next.controls } };
}

/** Derive state only from named workflow/task evidence and bounded patch status. */
function eventState(event: WireEvent, body: Record<string, unknown>, previous: WorkflowRecordView["state"]): WorkflowRecordView["state"] {
  const marker = `${body.event_marker ?? event.marker ?? ""}`.toLowerCase();
  const raw = bounded(body.state ?? body.status ?? record(body.patch).status, 64)?.toLowerCase();
  if (raw === "completed" || raw === "success") return "completed";
  if (raw === "failed" || raw === "error") return "failed";
  if (raw === "killed" || raw === "canceled" || raw === "cancelled" || raw === "stopped") return "killed";
  if (raw === "paused") return "paused";
  if (marker === "task_started") return "running";
  if (marker === "task_progress") return TERMINAL.has(previous) ? previous : "running";
  if (marker === "control_lost") return "control_lost";
  if (marker === "launch" || marker === "tool_use") return body.error ? "failed_to_start" : "launching";
  if (body.error) return "failed_to_start";
  return previous;
}

/** Parse only a durable JSON body; top-level event fields never confer workflow authority. */
function eventBody(event: WireEvent): Record<string, unknown> {
  if (typeof event.body !== "string") return {};
  try { return record(JSON.parse(event.body)); } catch { return {}; }
}

/** Normalize a per-row control map to strict booleans. */
function normalizeControls(value: unknown): Record<string, boolean> {
  const row = record(value);
  return Object.fromEntries(Object.entries(row).filter(([key, available]) => /^[a-z_]{1,32}$/.test(key) && available === true).map(([key]) => [key, true]));
}

/** Narrow non-array objects. */
function record(value: unknown): Record<string, unknown> { return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {}; }

/** Trim hostile provider strings to a bounded plain-text value. */
function bounded(value: unknown, maximum: number): string | undefined { return typeof value === "string" && value.trim() ? [...value.trim()].slice(0, maximum).join("") : undefined; }

/** Normalize event sequence identity to a nonnegative safe integer. */
function safeSequence(value: unknown): number { return typeof value === "number" && Number.isSafeInteger(value) && value >= 0 ? value : 0; }

/** Normalize optional finite nonnegative metrics. */
function safeNumber(value: unknown): number | undefined { return typeof value === "number" && Number.isFinite(value) && value >= 0 ? value : undefined; }
