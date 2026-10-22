/** Bounded protocol decoding and timeline mutation helpers for durable events. */

import type { ApprovalQuestionView, CorrelationId, WireEvent } from "./webviewProtocol";
import {
  PROVIDER_ACTIVITY_KINDS,
  type ApprovalCard,
  type ProcessCard,
  type ProviderActivityCard,
  type ProviderActivityKind,
  type ProviderActivityRevision,
  type ReducerState,
  type TimelineItem,
  type ToolCard,
  type ToolCardStatus,
  type TranscriptMessage,
} from "./event-reducer-types";

/** Accept only bounded protocol-style codewords; raw exception names/messages never become terminal diagnostics. */
export function symbolicTerminalCode(value: unknown): string | undefined {
  if (typeof value !== "string") return undefined;
  const code = value.trim();
  return code.length <= 128 && /^[A-Z][A-Z0-9_]{2,127}$/.test(code) ? code : undefined;
}

export function timelineIdentity(agentRunId: string, sequenceNo: number): string {
  return `${agentRunId}:${sequenceNo}`;
}

/** Scope a correlation id to its run with an unambiguous NUL delimiter. */
export function scopedCorrelation(agentRunId: string, correlationId: string): string {
  return `${agentRunId}\u0000${correlationId}`;
}

export function decodeBody(ev: WireEvent): Record<string, unknown> {
  if (typeof ev.body !== "string" || ev.body.length === 0) return {};
  try {
    const parsed: unknown = JSON.parse(ev.body);
    return parsed && typeof parsed === "object" ? (parsed as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}

export function approvalQuestionsOf(body: Record<string, unknown>): ApprovalQuestionView[] | undefined {
  if (!Array.isArray(body.questions) || body.questions.length === 0) return undefined;
  const questions: ApprovalQuestionView[] = [];
  const ids = new Set<string>();
  for (const value of body.questions) {
    if (!value || typeof value !== "object" || Array.isArray(value)) return undefined;
    const question = value as Record<string, unknown>;
    if (typeof question.id !== "string" || !question.id || typeof question.question !== "string" || !question.question) return undefined;
    if (ids.has(question.id)) return undefined;
    ids.add(question.id);
    if (question.header !== undefined && typeof question.header !== "string") return undefined;
    const options: ApprovalQuestionView["options"] = [];
    if (question.options !== undefined) {
      if (!Array.isArray(question.options)) return undefined;
      for (const optionValue of question.options) {
        if (!optionValue || typeof optionValue !== "object" || Array.isArray(optionValue)) return undefined;
        const option = optionValue as Record<string, unknown>;
        if (typeof option.label !== "string" || !option.label ||
            (option.description !== undefined && typeof option.description !== "string")) return undefined;
        options.push({ label: option.label, ...(typeof option.description === "string" ? { description: option.description } : {}) });
      }
    }
    questions.push({
      id: question.id,
      question: question.question,
      ...(typeof question.header === "string" ? { header: question.header } : {}),
      options,
    });
  }
  return questions;
}

/** Parse the reference-only Audit Output gate body; exact original bytes remain in model-I/O history. */
export function approvalAuditOf(body: Record<string, unknown>): ApprovalCard["audit"] | undefined {
  if (body.audit_output !== true || body.callback !== "tool") return undefined;
  const tool = processText(body.tool, 256);
  const callId = processText(body.call_id, 512);
  const originalModelIoId = processText(body.original_model_io_id, 512);
  return tool && callId && originalModelIoId ? { enabled: true, tool, callId, originalModelIoId } : undefined;
}

export function toolNameOf(ev: WireEvent, body: Record<string, unknown>): string {
  const tool = body.tool ?? body.name;
  if (typeof tool === "string" && tool) return tool;
  const match = /tool call (\S+)/.exec(ev.summary ?? "");
  return match ? match[1] : "tool";
}

export function chatMessageOf(body: Record<string, unknown>, event: WireEvent): TranscriptMessage | null {
  const role = body.role;
  const text = body.text;
  const source = body.source;
  if ((role !== "user" && role !== "assistant" && role !== "system") || typeof text !== "string") return null;
  if (source !== "driven" && source !== "observed") return null;
  const turnId = typeof body.turn_id === "string" && body.turn_id ? body.turn_id : undefined;
  const provenance = role === "assistant" ? replyProvenanceOf(event) : undefined;
  return { role, text, source, ...(turnId ? { turnId } : {}), ...provenance };
}

/** Keep reply attribution only when the durable event proves a complete bounded pair. */
function replyProvenanceOf(event: WireEvent): { provider: string; model: string } | undefined {
  const provider = exactEventText(event.provider, 128);
  const model = exactEventText(event.model, 512);
  return provider && model ? { provider, model } : undefined;
}

function exactEventText(value: unknown, maxLength: number): string | undefined {
  if (typeof value !== "string" || value.length < 1 || value.length > maxLength || value !== value.trim()) return undefined;
  return /[\u0000-\u001f\u007f]/.test(value) ? undefined : value;
}

/** Parse one safe semantic projection; exact private provider bytes are never exposed here. */
export function providerActivityOf(body: Record<string, unknown>, event: WireEvent, key: string): ProviderActivityRevision | undefined {
  const providerIoId = activityText(body.provider_io_id, 512);
  const captureKind = activityText(body.capture_kind, 64);
  const visibility = body.visibility;
  const providerId = activityText(body.provider_id, 128);
  const transportId = activityText(body.transport_id, 128);
  if (!providerIoId || !captureKind || !PROVIDER_ACTIVITY_KINDS.has(captureKind as ProviderActivityKind) ||
      (visibility !== "displayed_to_user" && visibility !== "capture_gap") || !providerId || !transportId) return undefined;
  const text = activityText(body.display_text, 1024 * 1024);
  const sourceTimestamp = activityText(body.source_timestamp, 128);
  const partial = visibility === "capture_gap" || captureKind === "gap" || body.partial_capture === true;
  return {
    key,
    sequenceNo: event.sequence_no,
    providerIoId,
    captureKind: captureKind as ProviderActivityKind,
    visibility,
    providerId,
    transportId,
    ...(text ? { text } : {}),
    ...(sourceTimestamp ? { sourceTimestamp } : {}),
    partial,
  };
}

/** Group revisions by the provider turn id when one is reported, otherwise by the durable Kaizen run. */
export function providerActivityGroup(
  body: Record<string, unknown>,
  event: WireEvent,
  revision: ProviderActivityRevision,
): string {
  return activityText(body.vendor_turn_id, 512) ?? activityText(event.turn_id, 512) ?? `${revision.providerId}:${revision.transportId}`;
}

function activityText(value: unknown, maxLength: number): string | undefined {
  return typeof value === "string" && value.length > 0 && value.length <= maxLength && !value.includes("\u0000") ? value : undefined;
}

export function updateCard(
  state: ReducerState,
  agentRunId: string,
  correlationId: CorrelationId,
  status: ToolCardStatus,
  ev: WireEvent,
  body: Record<string, unknown>,
  eventKey: string,
): ToolCard {
  const correlationKey = scopedCorrelation(agentRunId, correlationId);
  const prior = state.cards.get(correlationKey);
  const tool = prior?.tool ?? toolNameOf(ev, body);
  const card: ToolCard = {
    timelineKey: prior?.timelineKey ?? eventKey,
    agentRunId,
    sequenceNo: prior?.sequenceNo ?? ev.sequence_no,
    correlationId,
    tool,
    status,
    summary: ev.summary ?? prior?.summary ?? "",
    code: ev.code ?? undefined,
    ...processCardOf(tool, body, prior?.process, status),
  };
  state.cards.set(correlationKey, card);
  if (prior) replaceCard(state, prior.timelineKey, card);
  else appendTimeline(state, { kind: "tool", key: eventKey, agentRunId, sequenceNo: ev.sequence_no, card });
  return card;
}

/** Return process details only for kaizen_run_process cards or an existing process card. */
export function processCardOf(
  tool: string,
  body: Record<string, unknown>,
  prior: ProcessCard | undefined,
  status: ToolCardStatus,
): { process: ProcessCard } | Record<string, never> {
  if (tool !== "kaizen_run_process" && !prior) return {};
  const request = objectOf(body.request ?? body.input ?? body.arguments);
  const result = objectOf(body.result);
  const field = (name: string): unknown => body[name] ?? request[name] ?? result[name];
  const executable = processText(field("executable"), 2_048) ?? prior?.executable;
  if (!executable) return {};
  const rawArgv = field("argv");
  const argv = Array.isArray(rawArgv) && rawArgv.length <= 256 && rawArgv.every(processArgument)
    ? rawArgv
    : prior?.argv ?? [];
  const cwd = processText(field("cwd"), 2_048) ?? prior?.cwd ?? ".";
  const timeout = safeProcessInteger(field("timeout_ms"), 1, 1_800_000) ?? prior?.timeoutMs ?? 120_000;
  const reportedDecision = processDecision(field("decision") ?? field("policy_decision"));
  const decision = reportedDecision
    ?? (prior?.decision && prior.decision !== "pending" ? prior.decision : statusDecision(status));
  const exitCode = safeProcessInteger(field("exit_code"), -2_147_483_648, 2_147_483_647) ?? prior?.exitCode;
  const timedOut = booleanField(field("timed_out"), prior?.timedOut);
  const truncated = booleanField(field("truncated") ?? field("output_truncated"), prior?.truncated);
  const stdoutSha256 = processDigest(field("stdout_sha256")) ?? prior?.stdoutSha256;
  const stdoutBytes = safeProcessInteger(field("stdout_bytes"), 0, 64 * 1024 * 1024) ?? prior?.stdoutBytes;
  return {
    process: {
      executable,
      argv,
      cwd,
      timeoutMs: timeout,
      decision,
      ...(exitCode !== undefined ? { exitCode } : {}),
      ...(timedOut !== undefined ? { timedOut } : {}),
      ...(truncated !== undefined ? { truncated } : {}),
      ...(stdoutSha256 !== undefined ? { stdoutSha256 } : {}),
      ...(stdoutBytes !== undefined ? { stdoutBytes } : {}),
      effectsUnknown: true,
    },
  };
}

function processDigest(value: unknown): string | undefined {
  return typeof value === "string" && /^[0-9a-f]{64}$/.test(value) ? value : undefined;
}

function objectOf(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

function processText(value: unknown, max: number): string | undefined {
  return typeof value === "string" && value.length > 0 && value.length <= max && !value.includes("\u0000") ? value : undefined;
}

function processArgument(value: unknown): value is string {
  return typeof value === "string" && value.length <= 8_192 && !value.includes("\u0000");
}

function safeProcessInteger(value: unknown, min: number, max: number): number | undefined {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= min && value <= max ? value : undefined;
}

/** Normalize an engine-reported process decision through a closed allowlist. */
function processDecision(value: unknown): string | undefined {
  if (typeof value !== "string") return undefined;
  const decision = value.trim().toLowerCase();
  return ["pending", "ask", "approve", "approved", "allow", "allowed", "deny", "denied", "blocked", "error"]
    .includes(decision) ? decision : undefined;
}

function statusDecision(status: ToolCardStatus): string {
  return status === "running" ? "pending" : status === "blocked" ? "denied" : status === "ok" ? "allowed" : "error";
}

function booleanField(value: unknown, prior: boolean | undefined): boolean | undefined {
  return typeof value === "boolean" ? value : prior;
}

function replaceCard(state: ReducerState, key: string, card: ToolCard): void {
  const position = state.timelineIndex.get(key);
  if (position !== undefined && state.timeline[position]?.kind === "tool") state.timeline[position] = { kind: "tool", key, agentRunId: card.agentRunId, sequenceNo: card.sequenceNo, card };
}

export function replaceApproval(state: ReducerState, key: string, approval: ApprovalCard): void {
  const position = state.timelineIndex.get(key);
  if (position !== undefined && state.timeline[position]?.kind === "approval") state.timeline[position] = { kind: "approval", key, agentRunId: approval.agentRunId, sequenceNo: approval.sequenceNo, approval };
}

export function replaceProviderActivity(state: ReducerState, key: string, activity: ProviderActivityCard): void {
  const position = state.timelineIndex.get(key);
  if (position !== undefined && state.timeline[position]?.kind === "providerActivity") {
    state.timeline[position] = { kind: "providerActivity", key, agentRunId: activity.agentRunId, sequenceNo: activity.sequenceNo, activity };
  }
}

export function appendTimeline(state: ReducerState, item: TimelineItem): void {
  state.timelineIndex.set(item.key, state.timeline.length);
  state.timeline.push(item);
}

export function turnTerminalState(ev: WireEvent, body: Record<string, unknown>): string {
  const status = body.status;
  if (typeof status === "string" && status) return status;
  if (ev.marker === "close_ok") return "completed";
  if (ev.marker === "close_canceled") return "canceled";
  return ev.code?.trim() || "failed";
}

export function finalTerminalState(ev: WireEvent, body: Record<string, unknown>): string {
  if (ev.marker === "close_fail") {
    const code = symbolicTerminalCode(ev.code) ?? symbolicTerminalCode(ev.body);
    if (code) return code;
  }
  const state = terminalIdentifier(body.terminal_state);
  if (state) return state;
  if (ev.marker === "close_ok") return "success";
  if (ev.marker === "close_canceled") return "canceled";
  return terminalIdentifier(ev.code) ?? "failed";
}

/** Accept a lowercase state label or an uppercase protocol code, rejecting mixed-case exception identifiers. */
function terminalIdentifier(value: unknown): string | undefined {
  if (typeof value !== "string") return undefined;
  const state = value.trim();
  return state.length <= 128 && (/^[a-z][a-z0-9_-]{0,127}$/.test(state) || symbolicTerminalCode(state)) ? state : undefined;
}

export function legacyFinalizationText(ev: WireEvent, body: Record<string, unknown>): string | undefined {
  for (const key of ["assistant_text", "final_text", "text", "message"]) {
    const value = body[key];
    if (typeof value === "string" && value.trim()) return value;
  }
  if (typeof ev.body !== "string" || !ev.body.trim()) return undefined;
  try {
    const parsed: unknown = JSON.parse(ev.body);
    return typeof parsed === "string" && parsed.trim() ? parsed : undefined;
  } catch {
    return ev.body;
  }
}

export function cleanRunId(value: unknown): string | undefined {
  return typeof value === "string" && value.trim() ? value : undefined;
}
