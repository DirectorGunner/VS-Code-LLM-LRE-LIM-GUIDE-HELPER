/** Pure Node client for the frozen Harness UI session wire. */

import * as path from "node:path";
import { DaemonUnreachable, LoopbackResponse, request } from "./protocol";
import type { ThreadRating, WireEvent } from "./webviewProtocol";
import { runSessionEventPump } from "./sessionEventPump";
import { reviseModelIo, reviseWorkflow, type ModelIoRevision } from "./session-revision-requests";
import { UI_TEXT } from "./uiText";
import {
  normalizeEngineCapability,
  normalizeProviderTargetCapabilities,
  normalizeWorkspaceTargeting,
  recordOf,
  safeInteger,
  sameWorkspaceRoot,
} from "./capability-normalization";
import type { EngineFeatures, WorkflowCapabilityResult, WorkflowRoute } from "./capability-normalization";
export {
  WORKFLOW_ROUTES,
  normalizeEngineCapability,
  normalizeFeatures,
  normalizeProviderTargetCapabilities,
  normalizeWorkflowCapabilities,
  normalizeWorkspaceTargeting,
  sameWorkspaceRoot,
} from "./capability-normalization";
export type { EngineFeatures, WorkflowCapabilityResult, WorkflowRoute } from "./capability-normalization";

const POLL_WAIT_SECONDS = 25;
const POLL_TIMEOUT_MS = 30_000;
const BACKOFF_START_MS = 500;
const BACKOFF_CAP_MS = 5_000;
const CONTROL_TIMEOUT_MS = 10_000;
// Worst bounded refresh: Ollama 2s + Codex 30s + Claude open 30s + catalog 30s + six 5s feature
// probes + 15s fail-closed teardown = 137s. Keep one 210s transport envelope for startup overhead.
const CAPABILITY_REFRESH_TIMEOUT_MS = 210_000;

export type PermissionMode = "plan" | "ask" | "agent" | "full";
export type AuthMode = "none" | "subscription" | "api-key";
export type LocalPlatformId = "ollama" | "openai_compatible" | "transformers";

export interface ImageRef {
  id: string;
  kind: "image";
  artifact_ref: string;
  sha256: string;
  bytes: number;
  media_type: "image/png" | "image/jpeg" | "image/webp" | "image/gif";
  name?: string;
}

export interface ContextRange {
  start: { line: number; character: number };
  end: { line: number; character: number };
}

export type ContextRef =
  | { id: string; kind: "file"; source_path: string }
  | {
      id: string;
      kind: "selection";
      source_path: string;
      range: ContextRange;
      snapshot_ref: string;
      sha256: string;
      bytes: number;
      encoding: "utf-8";
    };

export interface ConversationProfile {
  platform?: LocalPlatformId;
  model?: string;
  reasoning_effort?: string;
  max_turns?: number;
  permission_mode: PermissionMode;
  auth_mode: AuthMode;
}

export interface StartRequest {
  engine: string;
  client_request_id?: string;
  provider_target_id?: string;
  prompt: string;
  workspace_root: string;
  profile: ConversationProfile;
  full_opt_in?: boolean;
  model?: string;
  max_turns?: number;
  title?: string;
  attachments?: ImageRef[];
  context_refs?: ContextRef[];
  client_features?: { diff_snapshots?: boolean };
  continuation?: { session_id: string; agent_run_id: string };
}

export interface StartOptions {
  allowMissingWorkspaceEcho?: boolean;
}

export interface TurnEnvelope {
  client_request_id?: string;
  attachments?: ImageRef[];
  context_refs?: ContextRef[];
}

export interface StartResult extends LoopbackResponse {
  status: string;
  client_request_id?: string;
  session_id?: string;
  agent_run_id?: string;
  engine?: string;
  provider_target_id?: string;
  profile?: ConversationProfile;
  profile_hash?: string;
  workspace_root?: string;
}

export interface WorkspaceTargetingCapability {
  available: true;
  workspace_root: string;
}

export interface CapabilityModel {
  id: string;
  label: string;
  description?: string;
  reasoning_efforts?: string[];
  default_effort?: string;
  supports_adaptive_thinking?: boolean;
  supports_fast_mode?: boolean;
  storage_kind?: "ollama_manifest" | "gguf" | "huggingface_snapshot";
  runtime_ids?: Array<"ollama" | "llama_cpp" | "transformers" | "vllm">;
  locations?: string[];
  source_ref?: string;
  checked_at?: string;
  compatibility?: "chat" | "non_chat" | "unknown";
  availability?: { state: "available" | "unavailable"; code: string; message?: string };
}

export interface LocalPlatformCapability {
  id: LocalPlatformId;
  label: string;
  protocol: LocalPlatformId;
  availability: { state: string; code?: string; message?: string };
  models: CapabilityModel[];
  default_model?: string;
}

export interface RuntimeCapability {
  kind: string;
  version?: string;
  status: "ready" | "auth_required" | "unavailable";
}

export interface MaxTurnsBounds {
  min: number;
  default: number;
  max: number;
}

export interface EngineCapability {
  id: string;
  label: string;
  drivable: boolean;
  availability: { state: string; code?: string; message?: string };
  models: CapabilityModel[];
  default_model?: string;
  platforms?: LocalPlatformCapability[];
  default_platform?: LocalPlatformId;
  default_reasoning_effort?: string;
  auth_modes: AuthMode[];
  permission_modes: PermissionMode[];
  warnings: string[];
  features: EngineFeatures;
  workflow_capabilities?: Record<WorkflowRoute, WorkflowCapabilityResult>;
  runtime?: RuntimeCapability;
  max_turns?: MaxTurnsBounds;
  /** ARC-039/UIX-035: UTC ISO instant the persisted snapshot was probed, surfaced as a staleness label
   * until a live revalidation pass confirms the entry. Absent on a freshly live-probed catalog. */
  probed_at?: string;
}

export type ObservationState = "available" | "partial" | "discovering" | "unavailable";

export interface ProviderTargetCapability {
  id: string;
  label: string;
  engine_id: string;
  provider_id: string;
  transport_id: string;
  detected: boolean;
  provider_default_preflight?: boolean;
  availability: { state: string; code?: string; message?: string };
  observation: { state: ObservationState; code?: string; message?: string };
  drivable: boolean;
  models: CapabilityModel[];
  default_model?: string;
}

export interface CapabilitiesResult extends LoopbackResponse {
  engines?: EngineCapability[];
  provider_targets?: ProviderTargetCapability[];
  workspace_targeting?: WorkspaceTargetingCapability;
}

export interface SessionDelta {
  seq: number;
  turn_id: string;
  text: string;
}

export interface SessionEventsResult extends LoopbackResponse {
  events?: WireEvent[];
  cursor?: number;
  terminal?: boolean;
  terminal_state?: string;
  turn_state?: string;
  deltas?: SessionDelta[];
  delta_cursor?: number;
  delta_dropped?: boolean;
}

export interface SessionListEntry {
  session_id: string;
  title: string | null;
  snippet: string | null;
  thread_rating?: ThreadRating | null;
  rating_updated_at?: string | null;
  [key: string]: unknown;
}

export interface SessionListResult extends LoopbackResponse {
  sessions?: SessionListEntry[];
  request_receipt?: { client_request_id: string; session_id: string; agent_run_id: string };
}

export interface SessionRatingResult extends LoopbackResponse {
  status: string;
  session_id?: string;
  rating?: ThreadRating | null;
  rating_updated_at?: string | null;
}

const SESSION_PRUNE_DELETE_KEYS = [
  "eval_scores", "trace_events", "model_io_entries", "agent_events", "agent_runs",
  "user_instructions", "goals", "approval_requests", "agent_sessions",
] as const;

export type SessionPruneDeleted = Record<typeof SESSION_PRUNE_DELETE_KEYS[number], number>;

export interface SessionPruneResult extends LoopbackResponse {
  status: string;
  session_id?: string;
  deleted?: SessionPruneDeleted;
}

export interface ModelIoHistoryResult extends LoopbackResponse {
  entries?: unknown[];
  next_after_id?: string;
}

export interface ModelIoChunkResult extends LoopbackResponse {
  agent_run_id?: string;
  entry?: unknown;
  chunk?: unknown;
}

export type Decision = "approve" | "deny";

/** A structured non-OK daemon answer. Unlike a transport outage, retrying the same cursor is unsafe. */
export class SessionResponseError extends Error {
  readonly code?: string;

  constructor(readonly response: LoopbackResponse) {
    const code = typeof response.code === "string" ? response.code : undefined;
    const detail =
      typeof response.message === "string"
        ? response.message
        : typeof response.required_action === "string"
          ? response.required_action
          : code ?? String(response.status ?? "session request failed");
    super(detail);
    this.name = "SessionResponseError";
    this.code = code;
  }
}

export interface SessionClientCallbacks {
  onEvents?: (events: WireEvent[], cursor: number) => void;
  onDeltas?: (deltas: SessionDelta[], deltaCursor: number, dropped: boolean) => void;
  onTurnState?: (turnState: string, terminal: boolean) => void;
  onTerminal?: (terminalState: string | undefined) => void;
  onError?: (err: Error) => void;
}

export type RequestFn = (op: string, args: Record<string, unknown>, timeoutMs?: number) => Promise<LoopbackResponse>;

/** Own one active run and one generation-scoped event pump; replace the client to re-drive. */
export class SessionClient {
  private readonly req: RequestFn;
  private readonly cb: SessionClientCallbacks;
  private agentRunId: string | null = null;
  private sessionId: string | null = null;
  private cursor = 0;
  private deltaCursor = 0;
  private streamingEnabled = false;
  private disposed = false;
  private runGeneration = 0;
  private pumpingGeneration: number | undefined;

  constructor(repoRootOrReq: string | RequestFn, callbacks: SessionClientCallbacks = {}) {
    this.req =
      typeof repoRootOrReq === "string"
        ? (op, args, timeoutMs) => request(repoRootOrReq, op, args, timeoutMs)
        : repoRootOrReq;
    this.cb = callbacks;
  }

  get runId(): string | null {
    return this.agentRunId;
  }

  get session(): string | null {
    return this.sessionId;
  }

  /** Use the 210-second probe envelope only for an explicit heavy refresh. `force` (only with `refresh`)
   * bypasses the daemon TTL fresh-gate so an explicit user-driven discovery re-probes a stale-but-fresh
   * snapshot (fix glue-shutdown / PART A #1). */
  async capabilities(refresh = false, force = false): Promise<CapabilitiesResult> {
    const timeout = refresh ? CAPABILITY_REFRESH_TIMEOUT_MS : CONTROL_TIMEOUT_MS;
    const args = force && refresh ? { refresh, force: true } : { refresh };
    const result = (await this.req("session/capabilities", args, timeout)) as CapabilitiesResult;
    if (Array.isArray(result.engines)) {
      result.engines = result.engines
        .flatMap((engine) => normalizeEngineCapability(engine));
    } else {
      result.engines = [];
    }
    result.provider_targets = normalizeProviderTargetCapabilities(result.provider_targets);
    const workspaceTargeting = normalizeWorkspaceTargeting(result.workspace_targeting);
    if (workspaceTargeting) result.workspace_targeting = workspaceTargeting;
    else delete result.workspace_targeting;
    return result;
  }

  async list(args: { controller?: "driven" | "observed"; limit?: number; clientRequestId?: string } = {}): Promise<SessionListResult> {
    const wireArgs = {
      ...(args.controller ? { controller: args.controller } : {}),
      ...(args.limit !== undefined ? { limit: args.limit } : {}),
      ...(args.clientRequestId ? { client_request_id: args.clientRequestId } : {}),
    };
    const result = await this.req("session/list", wireArgs, CONTROL_TIMEOUT_MS) as SessionListResult;
    if (Array.isArray(result.sessions)) {
      result.sessions = result.sessions
        .filter((session): session is SessionListEntry => typeof session === "object" && session !== null)
        .map((session) => ({
          ...session,
          title: typeof session.title === "string" ? session.title : null,
          snippet: typeof session.snippet === "string" ? session.snippet : null,
        }));
    } else {
      result.sessions = [];
    }
    return result;
  }

  async eventsOnce(agentRunId: string, since = 0, limit?: number, deltaSince?: number): Promise<SessionEventsResult> {
    const args: Record<string, unknown> = { agent_run_id: agentRunId, since, wait: 0 };
    if (limit !== undefined) args.limit = limit;
    if (deltaSince !== undefined) args.delta_since = deltaSince;
    return this.req("session/events", args, CONTROL_TIMEOUT_MS) as Promise<SessionEventsResult>;
  }

  /** Start a run, reset cursors, and defer pumping until the owner can persist identifiers. */
  async start(reqBody: StartRequest, options: StartOptions = {}): Promise<StartResult> {
    const resp = (await this.req("session/start", { ...reqBody }, CONTROL_TIMEOUT_MS)) as StartResult;
    const workspaceEchoed = typeof resp.workspace_root === "string" && path.isAbsolute(resp.workspace_root) && sameWorkspaceRoot(resp.workspace_root, reqBody.workspace_root);
    const legacyWorkspaceEcho = resp.workspace_root === undefined && options.allowMissingWorkspaceEcho === true;
    if (resp.status === "OK" && !workspaceEchoed && !legacyWorkspaceEcho) {
      return {
        status: "DENIED",
        code: resp.workspace_root === undefined ? "DENIED_WORKSPACE_TARGETING_UNSUPPORTED" : "DENIED_WORKSPACE_BINDING_MISMATCH",
        message: resp.workspace_root === undefined ? "Session start did not prove workspace targeting" : "Session start echoed a different workspace root",
      };
    }
    if (resp.status === "OK" && typeof resp.agent_run_id === "string") {
      this.agentRunId = resp.agent_run_id;
      this.sessionId = typeof resp.session_id === "string" ? resp.session_id : null;
      this.cursor = 0;
      this.deltaCursor = 0;
      const generation = ++this.runGeneration;
      // Let the owner bind/persist the returned identifiers before callbacks can arrive from a very
      // fast local daemon. resume() is already called only after the controller has restored its state.
      if (!this.disposed) setTimeout(() => void this.pump(generation), 0);
    }
    return resp;
  }

  resume(agentRunId: string, sessionId: string | null = null): void {
    this.agentRunId = agentRunId;
    this.sessionId = sessionId;
    this.cursor = 0;
    this.deltaCursor = 0;
    const generation = ++this.runGeneration;
    if (!this.disposed) void this.pump(generation);
  }

  setStreaming(enabled: boolean): void {
    this.streamingEnabled = enabled === true;
  }

  turn(prompt: string, envelope: TurnEnvelope = {}): Promise<LoopbackResponse> {
    return this.control("session/turn", { prompt, ...envelope });
  }

  /** Set or clear one durable session rating without injecting run-scoped fields. */
  rating(sessionId: string, rating: ThreadRating | null): Promise<SessionRatingResult> {
    return this.req("session/rating", { session_id: sessionId, rating }, CONTROL_TIMEOUT_MS) as Promise<SessionRatingResult>;
  }

  /** Permanently prune one session only after validating the daemon's complete commit receipt. */
  async prune(sessionId: string): Promise<SessionPruneResult> {
    const result = await this.req("session/prune", { session_id: sessionId }, CONTROL_TIMEOUT_MS) as SessionPruneResult;
    if (result.status !== "OK") return result;
    const deleted = recordOf(result.deleted);
    const exactKeys = Object.keys(deleted).length === SESSION_PRUNE_DELETE_KEYS.length &&
      Object.keys(deleted).every((key) => (SESSION_PRUNE_DELETE_KEYS as readonly string[]).includes(key));
    const validCounts = SESSION_PRUNE_DELETE_KEYS.every((key) => {
      const count = safeInteger(deleted[key]);
      return count !== undefined && count >= 0;
    });
    if (result.session_id !== sessionId || !exactKeys || !validCounts || deleted.agent_sessions !== 1) {
      return {
        status: "DENIED",
        code: "DENIED_SESSION_PRUNE_RESPONSE_INVALID",
        message: UI_TEXT.pruneConversation.errors.responseInvalid,
      };
    }
    return result;
  }

  /** Read byte-exact committed model-I/O history for the active or specified run. */
  modelIo(agentRunId: string, afterId?: string, limit = 100): Promise<ModelIoHistoryResult> {
    return this.req("session/model-io", {
      agent_run_id: agentRunId,
      ...(afterId ? { after_id: afterId } : {}),
      limit,
    }, CONTROL_TIMEOUT_MS) as Promise<ModelIoHistoryResult>;
  }

  /** Fetch one indexed bounded payload chunk; callers must assemble and verify before JSON use. */
  modelIoChunk(agentRunId: string, modelIoId: string, index: number): Promise<ModelIoChunkResult> {
    return this.req("session/model-io", { agent_run_id: agentRunId, model_io_id: modelIoId, index }, CONTROL_TIMEOUT_MS) as Promise<ModelIoChunkResult>;
  }

  /** Commit an immutable Audit Output revision, chunking before the one-line loopback ceiling. */
  async revise(args: ModelIoRevision): Promise<LoopbackResponse> {
    return reviseModelIo(
      args,
      this.agentRunId,
      (payload) => this.control("session/revise", payload),
      (payload, timeoutMs) => this.req("session/revise", payload, timeoutMs),
    );
  }

  /** Persist the explicit per-run Audit Output gate; feature availability and mode are independent. */
  auditMode(enabled: boolean): Promise<LoopbackResponse> {
    return this.control("session/audit-mode", { enabled });
  }

  /** List durable workflows owned by or observable from the active query. */
  workflowList(args: Record<string, unknown> = {}): Promise<LoopbackResponse> {
    return this.control("workflow/list", args);
  }

  /** Invoke one capability-proven workflow route through the owning query. */
  workflowControl(workflowId: string, action: string, args: Record<string, unknown> = {}): Promise<LoopbackResponse> {
    return this.control("workflow/control", { ...(workflowId ? { workflow_id: workflowId } : {}), action, ...args });
  }

  /** Save or edit one workflow as an immutable revision before relaunch. */
  workflowRevise(workflowId: string, source: string, reason: string, revisionRoute: "save" | "edit", expectedSourceRevisionId?: string): Promise<LoopbackResponse> {
    return reviseWorkflow(
      workflowId,
      source,
      reason,
      revisionRoute,
      expectedSourceRevisionId,
      (payload) => this.control("workflow/revise", payload),
    );
  }

  /** Discover bounded read-only external workflow observations without claiming control authority. */
  workflowDiscover(args: Record<string, unknown> = {}): Promise<LoopbackResponse> {
    return this.req("workflow/discover", {
      ...args,
      ...(this.agentRunId ? { agent_run_id: this.agentRunId } : {}),
      ...(this.sessionId ? { session_id: this.sessionId } : {}),
    }, CONTROL_TIMEOUT_MS);
  }

  steer(instruction: string): Promise<LoopbackResponse> {
    return this.control("session/steer", { instruction });
  }

  interrupt(): Promise<LoopbackResponse> {
    return this.control("session/interrupt", {});
  }

  close(): Promise<LoopbackResponse> {
    return this.control("session/close", {});
  }

  async kill(): Promise<LoopbackResponse> {
    const resp = await this.control("session/kill", {});
    if (resp.status === "OK") this.disposed = true;
    return resp;
  }

  /** Send confirmation only for approval; omit an unavailable session id. */
  approve(
    correlationId: string,
    decision: Decision,
    sessionId?: string,
    confirmation?: { expected_revision: number; snapshot_set_sha256: string; metadata_confirmed: boolean },
    answers?: Record<string, string>,
    sourceRevisionId?: string,
  ): Promise<LoopbackResponse> {
    const sid = sessionId ?? this.sessionId;
    return this.req(
      "approve",
      {
        correlation_id: correlationId,
        ...(sid ? { session_id: sid } : {}),
        decision,
        ...(decision === "approve" ? confirmation : undefined),
        ...(decision === "approve" && answers ? { answers } : {}),
        ...(decision === "approve" && sourceRevisionId ? { source_revision_id: sourceRevisionId } : {}),
      },
      CONTROL_TIMEOUT_MS,
    );
  }

  dispose(): void {
    this.disposed = true;
    this.runGeneration += 1;
  }

  /** Run one generation-scoped long poll with unreachable-only backoff and durable event authority. */
  private async pump(generation: number): Promise<void> {
    if (this.pumpingGeneration === generation || generation !== this.runGeneration || this.agentRunId === null) return;
    this.pumpingGeneration = generation;
    const agentRunId = this.agentRunId;
    try {
      await runSessionEventPump({
        agentRunId,
        isCurrent: () => !this.disposed && generation === this.runGeneration,
        streamingEnabled: () => this.streamingEnabled,
        cursor: () => this.cursor,
        setCursor: (value) => { this.cursor = value; },
        deltaCursor: () => this.deltaCursor,
        setDeltaCursor: (value) => { this.deltaCursor = value; },
        request: (args) => this.req("session/events", args, POLL_TIMEOUT_MS),
        retryable: (error) => error instanceof DaemonUnreachable,
        responseError: (response) => new SessionResponseError(response as LoopbackResponse),
        onEvents: this.cb.onEvents,
        onDeltas: this.cb.onDeltas,
        onTurnState: this.cb.onTurnState,
        onTerminal: this.cb.onTerminal,
        onError: this.cb.onError,
        waitSeconds: POLL_WAIT_SECONDS,
        backoffStartMs: BACKOFF_START_MS,
        backoffCapMs: BACKOFF_CAP_MS,
      });
    } finally {
      if (this.pumpingGeneration === generation) this.pumpingGeneration = undefined;
    }
  }

  /** Return NO_ACTIVE_RUN when unbound; otherwise inject the active run id. */
  private control(op: string, extra: Record<string, unknown>): Promise<LoopbackResponse> {
    if (this.agentRunId === null) {
      return Promise.resolve({ status: "ERROR", code: "NO_ACTIVE_RUN" });
    }
    return this.req(op, { ...extra, agent_run_id: this.agentRunId }, CONTROL_TIMEOUT_MS);
  }
}
