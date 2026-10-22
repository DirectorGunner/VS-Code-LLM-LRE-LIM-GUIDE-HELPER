/** Stateless validation, cloning, replay, and metadata helpers for the conversation coordinator. */

import { historyFromSessionList } from "./historyModel";
import type { ModelIoReplyAttribution } from "./conversationHistory";
import type { StagedContext } from "./contextStager";
import type { StagedImage } from "./imageStager";
import { symbolicTerminalCode, type ToolCard } from "./eventReducer";
import type { NegotiatedDiff } from "./diffModel";
import { SessionResponseError } from "./sessionClient";
import type { ConversationProfile, LocalPlatformId, TurnEnvelope } from "./sessionTypes";
import type { ApprovalView, WireEvent } from "./webviewProtocol";

export const MODEL_IO_LINKED_RUNS = 64;

export interface ActiveConversation {
  sessionId: string;
  agentRunId: string;
  engine: string;
  providerTargetId?: string;
  profileHash?: string;
  controller: "kaizen_controlled" | "externally_controlled";
  state: "running" | "idle" | "terminal";
  terminalState?: string;
  readOnly: boolean;
  profileLegacy?: boolean;
  resumable?: boolean;
  continuationNotice?: {
    mode: "reduced";
    message: string;
    omittedMessages?: number;
    runsOmitted?: number;
    expiredArtifacts?: Array<{ kind: string; name?: string; sha256?: string; bytes?: number }>;
  };
}

export interface CatchUpRunRecord {
  id: string;
  terminal: boolean;
  terminalState?: string;
  turnState?: string;
}

export interface CatchUpRecord {
  sessionId: string;
  engine: string;
  label: string;
  runs: CatchUpRunRecord[];
  runsOmitted: number;
}

export interface ReplayStatus {
  cursor: number;
  terminal?: boolean;
  terminalState?: string;
  turnState?: string;
}

interface DiffApprovalLike {
  diff: NegotiatedDiff;
  corrupt: boolean;
}

/** Project an internal negotiated diff into the bounded webview approval shape without copying snapshot bytes. */
export function diffView(approval: DiffApprovalLike | undefined): { diff: NonNullable<ApprovalView["diff"]> } | Record<string, never> {
  if (!approval) return {};
  return {
    diff: {
      status: approval.corrupt ? "corrupt" : "pending",
      revision: approval.diff.revision,
      snapshotSetSha256: approval.diff.snapshotSetSha256,
      metadataConfirmationRequired: approval.diff.metadataConfirmationRequired,
      files: approval.diff.fileChanges.map((change) => ({
        changeId: change.changeId,
        path: change.path,
        oldPath: change.oldPath,
        kind: change.kind,
        previewMode: change.previewMode,
        previewReason: change.previewReason,
        beforeSha256: change.before?.sha256 ?? null,
        proposedSha256: change.proposed?.sha256 ?? null,
      })),
    },
  };
}

/** Project a validated diff error into the webview shape while preserving its denial code and message. */
export function diffErrorView(error: { code: string; message: string } | undefined): { diffError: { code: string; message: string } } | Record<string, never> {
  return error ? { diffError: { ...error } } : {};
}

/** Validate explicit free-text approval answers and return an exact answer map, or undefined on any bound or encoding violation. */
export function explicitAnswerMap(value: unknown): Record<string, string> | undefined {
  if (value === undefined) return undefined;
  if (!value || typeof value !== "object" || Array.isArray(value)) return undefined;
  const entries = Object.entries(value as Record<string, unknown>);
  if (entries.length === 0 || entries.length > 32) return undefined;
  let totalBytes = 0;
  const answers: Array<[string, string]> = [];
  for (const [id, answer] of entries) {
    if (!id || Buffer.byteLength(id, "utf8") > 256 || typeof answer !== "string" || !answer.trim() ||
        Buffer.byteLength(answer, "utf8") > 64 * 1024 || answer.includes("\0") || hasUnpairedSurrogate(answer)) return undefined;
    totalBytes += Buffer.byteLength(id, "utf8") + Buffer.byteLength(answer, "utf8");
    if (totalBytes > 256 * 1024) return undefined;
    answers.push([id, answer]);
  }
  return Object.fromEntries(answers);
}

/** Return true when a string contains an unmatched UTF-16 surrogate and therefore cannot be treated as valid Unicode input. */
export function hasUnpairedSurrogate(value: string): boolean {
  for (let index = 0; index < value.length; index += 1) {
    const code = value.charCodeAt(index);
    if (code >= 0xd800 && code <= 0xdbff) {
      if (index + 1 >= value.length) return true;
      const next = value.charCodeAt(index + 1);
      if (next < 0xdc00 || next > 0xdfff) return true;
      index += 1;
    } else if (code >= 0xdc00 && code <= 0xdfff) {
      return true;
    }
  }
  return false;
}

/** Convert a daemon denial response into a user-visible banner with a stable fallback message. */
export function responseBanner(response: Record<string, unknown>, fallback: string): { message: string; code?: string } {
  const code = typeof response.code === "string" ? response.code : undefined;
  const message = typeof response.message === "string" && response.message ? response.message : fallback;
  return { message, ...(code ? { code } : {}) };
}

/** Sanitize Claude start denials so vendor-owned authentication and runtime details never enter extension UI. */
export function sanitizedClaudeStartBanner(response: Record<string, unknown>): { message: string; code?: string } {
  const code = typeof response.code === "string" ? response.code : undefined;
  const message = code === "DENIED_AUTH_UNAVAILABLE" || code === "DENIED_AUTH_MODE_MISMATCH"
    ? "Claude subscription authentication is unavailable"
    : code === "DENIED_MODEL_UNAVAILABLE"
      ? "The selected Claude model is no longer available; use Detect Services"
      : code === "DENIED_EFFORT_UNSUPPORTED"
        ? "The selected effort is no longer available for this Claude model; use Detect Services"
        : code === "MODEL_CALL_BUDGET_EXHAUSTED"
          ? "The Claude round-trip ceiling is invalid or exhausted"
          : code === "DENIED_SDK_UNAVAILABLE"
            ? "Claude subscription runtime is unavailable"
            : "Claude session start denied";
  return { message, ...(code ? { code } : {}) };
}

const PUBLIC_TERMINAL_STATES = new Set(["success", "completed", "failure", "failed", "canceled", "killed", "orphaned", "max_turns", "unavailable"]);

/** Keep a committed symbolic failure code when a later terminal poll supplies only a generic state. */
export function preferredTerminalState(current: unknown, incoming: unknown): string {
  const currentCode = symbolicTerminalCode(current);
  const incomingCode = symbolicTerminalCode(incoming);
  if (incomingCode) return incomingCode;
  if (currentCode) return currentCode;
  if (typeof incoming === "string" && PUBLIC_TERMINAL_STATES.has(incoming)) return incoming;
  return typeof current === "string" && PUBLIC_TERMINAL_STATES.has(current) ? current : "failure";
}

/** Build an actionable local-model terminal banner from sanitized state/code identifiers only. */
export function terminalFailureBanner(engine: string, state: unknown): { message: string; code: string } {
  const code = symbolicTerminalCode(state) ?? (typeof state === "string" && PUBLIC_TERMINAL_STATES.has(state) ? state : "failure");
  const localAdapterFailure = engine === "local_llm" && (code === "ERROR_ADAPTER_TURN" || code === "BACKEND_ERROR" || code.startsWith("DENIED_BACKEND_") || code.startsWith("ERROR_BACKEND_") || code.startsWith("DENIED_MODEL_"));
  const message = localAdapterFailure
    ? "Local model turn failed. Verify Ollama is running and the selected model is installed, then start a new conversation"
    : `Conversation ended: ${code}`;
  return { message, code };
}

/** Normalize a non-empty string field, returning undefined for absent or whitespace-only values. */
export function cleanOptional(value: unknown): string | undefined {
  return typeof value === "string" && value.trim() ? value.trim() : undefined;
}

/** Clone one staged context item so queued turns cannot mutate composer-owned objects. */
export function cloneContext(item: StagedContext): StagedContext {
  return {
    ref: structuredClone(item.ref),
    label: item.label,
    bytes: item.bytes,
    // staging metadata must survive queueing so the snapshot chips stay truthful for queued turns.
    tokensEstimate: item.tokensEstimate,
    absolutePath: item.absolutePath,
    ...(item.importedFrom !== undefined ? { importedFrom: item.importedFrom } : {}),
    ...(item.modifiedAt !== undefined ? { modifiedAt: item.modifiedAt } : {}),
  };
}

/** Clone one staged image item so queued turns cannot mutate composer-owned objects. */
export function cloneImage(item: StagedImage): StagedImage {
  return { ref: structuredClone(item.ref), label: item.label };
}

/** Clone a tool card including mutable process arguments before publishing it to a renderer snapshot. */
export function cloneToolCard(card: ToolCard): ToolCard {
  return { ...card, ...(card.process ? { process: { ...card.process, argv: [...card.process.argv] } } : {}) };
}

/** Build the exact optional context and attachment envelope for a start or turn request. */
export function composerEnvelope(context: readonly StagedContext[], images: readonly StagedImage[]): TurnEnvelope {
  return {
    ...(context.length ? { context_refs: context.map((item) => structuredClone(item.ref)) } : {}),
    ...(images.length ? { attachments: images.map((item) => structuredClone(item.ref)) } : {}),
  };
}

/** Create the fixed disclosure shown when durable text, rather than vendor session state, seeds a continuation. */
export function reducedFidelityNotice(): NonNullable<ActiveConversation["continuationNotice"]> {
  return {
    mode: "reduced",
    message: "This continuation was seeded from durable transcript text; original vendor context and old artifact bytes were not replayed.",
  };
}

/** Return a safe non-negative integer, collapsing malformed values to zero. */
export function nonNegativeInteger(value: unknown): number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0 ? value : 0;
}

/** Normalize bounded artifact metadata from daemon history without retaining historical artifact bytes. */
export function metadataArtifacts(value: unknown): Array<{ kind: string; name?: string; sha256?: string; bytes?: number }> {
  if (!Array.isArray(value)) return [];
  return value.flatMap((entry) => {
    if (!entry || typeof entry !== "object" || Array.isArray(entry)) return [];
    const row = entry as Record<string, unknown>;
    const kind = cleanOptional(row.kind ?? row.media_type) ?? "artifact";
    const name = cleanOptional(row.name);
    const sha256 = /^[0-9a-f]{64}$/i.test(cleanOptional(row.sha256) ?? "") ? cleanOptional(row.sha256) : undefined;
    const bytes = nonNegativeInteger(row.bytes);
    return [{ kind, ...(name ? { name } : {}), ...(sha256 ? { sha256 } : {}), ...(bytes ? { bytes } : {}) }];
  });
}

/** Deduplicate artifact metadata by kind, hash, and name while preserving first-seen order. */
export function uniqueArtifactMetadata(values: Array<{ kind: string; name?: string; sha256?: string; bytes?: number }>): Array<{ kind: string; name?: string; sha256?: string; bytes?: number }> {
  const seen = new Set<string>();
  return values.filter((value) => {
    const key = `${value.kind}\u0000${value.sha256 ?? ""}\u0000${value.name ?? ""}`;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

/** Render an unknown thrown value as a diagnostic string without assuming an Error instance. */
export function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

/** Convert daemon response errors and transport failures into the controller banner contract. */
export function errorBanner(error: unknown, fallback: string): { message: string; code?: string } {
  if (error instanceof SessionResponseError) return { message: error.message || fallback, ...(error.code ? { code: error.code } : {}) };
  return { message: `${fallback}: ${errorText(error)}`, code: "DAEMON_UNREACHABLE" };
}

/** Require an OK daemon response and throw the typed response error used by controller failure paths. */
export function assertOk(response: Record<string, unknown>, fallback: string): void {
  if (response.status !== "OK") throw new SessionResponseError({ ...response, message: response.message ?? fallback });
}

/** Validate one exact gapless replay page before any reducer or cursor mutation. */
export function verifyReplayPage(response: Record<string, unknown>, runId: string, priorCursor: number): { events: WireEvent[]; cursor: number } {
  if (response.agent_run_id !== runId || !Array.isArray(response.events) || typeof response.cursor !== "number" || !Number.isSafeInteger(response.cursor) || response.cursor < priorCursor) {
    throw new Error("DENIED_SESSION_EVENT_RUN_MISMATCH");
  }
  const events: WireEvent[] = [];
  let expectedSequence = priorCursor + 1;
  for (const raw of response.events) {
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) throw new Error("DENIED_SESSION_EVENT_FORMAT");
    const event = raw as Record<string, unknown>;
    if (event.agent_run_id !== undefined && event.agent_run_id !== runId) throw new Error("DENIED_SESSION_EVENT_RUN_MISMATCH");
    if (event.sequence_no !== expectedSequence || typeof event.event_kind !== "string" || typeof event.marker !== "string") throw new Error("DENIED_SESSION_EVENT_CURSOR");
    events.push(event as unknown as WireEvent);
    expectedSequence += 1;
  }
  const expectedCursor = events.at(-1)?.sequence_no ?? priorCursor;
  if (response.cursor !== expectedCursor) throw new Error("DENIED_SESSION_EVENT_CURSOR");
  return { events, cursor: expectedCursor };
}

/** Project one observed history record into the read-only active-conversation state used by the coordinator. */
export function catchUpConversation(record: CatchUpRecord): ActiveConversation {
  const latest = record.runs.at(-1);
  return {
    sessionId: record.sessionId,
    agentRunId: latest?.id ?? "",
    engine: record.engine,
    controller: "externally_controlled",
    state: latest?.terminal === false ? "running" : "terminal",
    ...(latest?.terminalState ? { terminalState: latest.terminalState } : {}),
    readOnly: true,
    ...(record.runsOmitted ? { continuationNotice: { mode: "reduced", message: "Some linked run history was omitted at the safety bound.", runsOmitted: record.runsOmitted } } : {}),
  };
}

/** Parse bounded observed-session rows, discarding malformed identities and retaining newest linked runs. */
export function catchUpRecords(response: Record<string, unknown>): Map<string, CatchUpRecord> {
  const out = new Map<string, CatchUpRecord>();
  const rows = Array.isArray(response.sessions) ? response.sessions : Array.isArray(response.records) ? response.records : [];
  for (const raw of rows) {
    if (!raw || typeof raw !== "object") continue;
    const row = raw as Record<string, unknown>;
    if (row.controller !== undefined && row.controller !== "externally_controlled") continue;
    const session = row.session && typeof row.session === "object" ? (row.session as Record<string, unknown>) : row;
    const sessionId = cleanOptional(session.id ?? row.session_id);
    if (!sessionId) continue;
    const engine = cleanOptional(row.engine) ?? cleanOptional(session.engine) ?? "observed";
    const runs = Array.isArray(row.runs) ? row.runs : [];
    const allRunRecords = runs
      .map((run): CatchUpRunRecord | undefined => {
        if (!run || typeof run !== "object") return undefined;
        const data = run as Record<string, unknown>;
        const id = cleanOptional(data.id ?? data.agent_run_id);
        if (!id) return undefined;
        const terminalState = cleanOptional(data.terminal_state);
        const turnState = cleanOptional(data.turn_state);
        return { id, terminal: data.terminal === true || turnState === "terminal" || terminalState !== undefined, ...(terminalState ? { terminalState } : {}), ...(turnState ? { turnState } : {}) };
      })
      .filter((run): run is CatchUpRunRecord => !!run);
    const runRecords = allRunRecords.slice(-MODEL_IO_LINKED_RUNS);
    const reportedOmitted = Math.max(nonNegativeInteger(row.runs_total) - nonNegativeInteger(row.runs_returned), row.runs_truncated === true ? 1 : 0);
    const runsOmitted = reportedOmitted + Math.max(0, allRunRecords.length - runRecords.length);
    const label = cleanOptional(session.title) ?? cleanOptional(row.title) ?? cleanOptional(session.summary) ?? cleanOptional(row.summary) ?? catchUpLabel(engine);
    out.set(sessionId, { sessionId, engine, label, runs: runRecords, runsOmitted });
  }
  return out;
}

/** Locate and validate authoritative driven-session metadata for one exact session/run identity. */
export function drivenMetadata(response: Record<string, unknown>, sessionId: string, agentRunId: string): {
  engine?: string;
  providerTargetId?: string;
  profile?: ConversationProfile;
  runAttributions?: Map<string, ModelIoReplyAttribution>;
  legacy?: boolean;
  terminal?: boolean;
  terminalState?: string;
  turnState?: string;
  linkedRunIds?: string[];
  resumable?: boolean;
  continuationNotice?: ActiveConversation["continuationNotice"];
} | undefined {
  const rows = Array.isArray(response.sessions) ? response.sessions : Array.isArray(response.records) ? response.records : [];
  for (const raw of rows) {
    if (!raw || typeof raw !== "object") continue;
    const row = raw as Record<string, unknown>;
    if (row.controller !== "kaizen_controlled" || cleanOptional(row.session_id) !== sessionId || cleanOptional(row.latest_run_id) !== agentRunId) continue;
    const runs = Array.isArray(row.runs) ? row.runs.filter((entry): entry is Record<string, unknown> => !!entry && typeof entry === "object" && !Array.isArray(entry)) : [];
    const runIds = runs.map((entry) => cleanOptional(entry.id ?? entry.agent_run_id));
    if (runIds.some((id) => !id) || new Set(runIds).size !== runIds.length || runIds.at(-1) !== agentRunId) continue;
    const run = runs.find((entry) => entry.id === agentRunId || entry.agent_run_id === agentRunId);
    if (!run) continue;
    const engine = cleanOptional(run.engine ?? row.engine);
    const runProfile = run.profile && typeof run.profile === "object" && !Array.isArray(run.profile) ? run.profile as Record<string, unknown> : {};
    const rowProfile = row.profile && typeof row.profile === "object" && !Array.isArray(row.profile) ? row.profile as Record<string, unknown> : {};
    const providerTargetId = cleanOptional(runProfile.provider_target_id ?? rowProfile.provider_target_id ?? run.provider_target_id ?? row.provider_target_id);
    const profile = conversationProfile(run.profile) ?? conversationProfile(row.profile ?? row.profile_summary ?? row);
    const terminalState = cleanOptional(run.terminal_state ?? row.latest_terminal_state);
    const turnState = cleanOptional(run.turn_state ?? row.latest_run_state);
    const terminal = run.terminal === true || row.latest_run_state === "terminal" || terminalState !== undefined;
    const allLinkedRunIds = runs.map((entry) => cleanOptional(entry.id ?? entry.agent_run_id)).filter((value): value is string => !!value);
    const linkedRunIds = allLinkedRunIds.slice(-MODEL_IO_LINKED_RUNS);
    const runAttributions = new Map<string, ModelIoReplyAttribution>();
    for (const entry of runs) {
      const id = cleanOptional(entry.id ?? entry.agent_run_id);
      const runEngine = cleanOptional(entry.engine) ?? cleanOptional(row.engine);
      const rawProfile = entry.profile && typeof entry.profile === "object" && !Array.isArray(entry.profile)
        ? entry.profile as Record<string, unknown>
        : {};
      const model = cleanOptional(rawProfile.model) ?? cleanOptional(rawProfile.requested_model);
      const provider = runEngine === "local_llm" ? cleanOptional(rawProfile.platform) : runEngine;
      if (id && provider && model) runAttributions.set(id, { provider, model });
    }
    const history = historyFromSessionList(response).entries.find((entry) => entry.sessionId === sessionId);
    const runsOmitted = (history?.runsOmitted ?? 0) + Math.max(0, allLinkedRunIds.length - linkedRunIds.length);
    const continuationNotice = history && (history.fidelity?.mode === "reduced" || history.omittedMessages || history.expiredArtifacts?.length || runsOmitted) ? {
      mode: "reduced" as const,
      message: history.fidelity?.message ?? "Some durable conversation metadata is unavailable; old bytes were not replayed.",
      ...(history.omittedMessages ? { omittedMessages: history.omittedMessages } : {}),
      ...(runsOmitted ? { runsOmitted } : {}),
      ...(history.expiredArtifacts?.length ? { expiredArtifacts: history.expiredArtifacts } : {}),
    } : undefined;
    return {
      ...(engine ? { engine } : {}),
      ...(providerTargetId ? { providerTargetId } : {}),
      ...(profile ? { profile } : { legacy: true }),
      ...(runAttributions.size ? { runAttributions } : {}),
      ...(terminal ? { terminal: true } : {}),
      ...(terminalState ? { terminalState } : {}),
      ...(turnState ? { turnState } : {}),
      ...(linkedRunIds.length ? { linkedRunIds } : {}),
      ...(typeof row.resumable === "boolean" ? { resumable: row.resumable } : {}),
      ...(continuationNotice ? { continuationNotice } : {}),
    };
  }
  return undefined;
}

/** Render a provider-correct observed-session fallback without exposing an opaque durable id. */
function catchUpLabel(engine: string): string {
  if (engine === "codex") return "Observed Codex";
  if (engine === "claude") return "Observed Claude";
  return "Observed provider";
}

/** Project one driven session row into a concise continuation-picker entry, or null for malformed/non-driven rows. */
export function conversationEntry(row: Record<string, unknown>): { sessionId: string; agentRunId: string; label: string } | null {
  if (row.controller !== undefined && row.controller !== "kaizen_controlled") return null;
  const sessionId = cleanOptional(row.session_id);
  const agentRunId = cleanOptional(row.latest_run_id);
  if (!sessionId || !agentRunId) return null;
  const runs = Array.isArray(row.runs) ? row.runs.filter((entry): entry is Record<string, unknown> => !!entry && typeof entry === "object" && !Array.isArray(entry)) : [];
  const latest = runs.find((entry) => cleanOptional(entry.id ?? entry.agent_run_id) === agentRunId);
  const profileSource = latest?.profile ?? row.profile;
  const profile = profileSource && typeof profileSource === "object" ? (profileSource as Record<string, unknown>) : {};
  const model = cleanOptional(profile.requested_model ?? profile.model);
  const engine = cleanOptional(latest?.engine ?? row.engine) ?? "engine?";
  const created = cleanOptional(row.created_at) ?? "";
  const stamp = created.length >= 16 ? `${created.slice(5, 10)} ${created.slice(11, 16)}` : created;
  return { sessionId, agentRunId, label: `${engine} · ${model ?? "default"}${stamp ? ` · ${stamp}` : ""}` };
}

/** Parse a daemon profile object into the exact supported user-facing profile modes. */
export function conversationProfile(value: unknown): ConversationProfile | undefined {
  if (!value || typeof value !== "object") return undefined;
  const row = value as Record<string, unknown>;
  const permissionMode = row.permission_mode;
  const authMode = row.auth_mode;
  if (!isPermissionMode(permissionMode) || !isAuthMode(authMode)) return undefined;
  const platformValue = row.platform ?? row.requested_platform;
  const platform = localPlatform(platformValue);
  if (platformValue !== undefined && platformValue !== null && !platform) return undefined;
  const model = cleanOptional(row.model ?? row.requested_model);
  const effort = cleanOptional(row.reasoning_effort ?? row.requested_reasoning_effort);
  const maxTurns = typeof row.max_turns === "number" && Number.isSafeInteger(row.max_turns) && row.max_turns >= 1 ? row.max_turns : undefined;
  return { ...(platform ? { platform } : {}), ...(model ? { model } : {}), ...(effort ? { reasoning_effort: effort } : {}), ...(maxTurns ? { max_turns: maxTurns } : {}), permission_mode: permissionMode, auth_mode: authMode };
}

/** Retain only the supported local platform identities from durable daemon metadata. */
function localPlatform(value: unknown): LocalPlatformId | undefined {
  return value === "ollama" || value === "openai_compatible" || value === "transformers" ? value : undefined;
}

/** Narrow an unknown value to one of the supported Kaizen permission modes. */
function isPermissionMode(value: unknown): value is ConversationProfile["permission_mode"] {
  return value === "plan" || value === "ask" || value === "agent" || value === "full";
}

/** Narrow an unknown value to one of the supported vendor authentication modes. */
function isAuthMode(value: unknown): value is ConversationProfile["auth_mode"] {
  return value === "none" || value === "subscription" || value === "api-key";
}
