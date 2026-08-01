/** Shared controller contracts and pure projections. */

import {
  ContextLimitsConfig,
} from "./contextStager";
import {
  NegotiatedDiff,
} from "./diffModel";
import {
  ModelIoReplyAttribution,
} from "./conversationHistory";
import {
  ModelIoReadPort,
} from "./conversationModelIo";
import {
  type ComposerPersistedState,
  type ComposerProfileAuthMode,
} from "./composerControlChart";
import {
  cleanOptional,
} from "./conversationControllerSupport";
import {
  CapabilitiesResult,
  CapabilityModel,
  ConversationProfile,
  ProviderTargetCapability,
  SessionClientCallbacks,
  StartOptions,
  StartRequest,
  StartResult,
  TurnEnvelope,
} from "./sessionClient";
import type {
  ComposerRuntimePlatform,
  ComposerRuntimeRunState,
  ConversationSnapshot,
  HostToWebview,
  ProviderTargetView,
  ThreadRating,
} from "./webviewProtocol";



export const RUN_CURSORS_KEY = "kaizen.runCursors";
/** Last-good capability catalog cache (D21): renders the composer with a stale label when no engine answers. */
export const CAPABILITY_CACHE_KEY = "kaizen.capabilityCatalog";
export const CAPABILITY_DISCOVERY_PENDING = "CAPABILITY_DISCOVERY_PENDING";
/** UIX-035: the folded status strip is bounded to the most recent steps so a long session cannot grow it. */
export const STATUS_FEED_LIMIT = 200;
export type CapabilityLoadState = "complete" | "pending" | "failed";
export type CapabilityHydration = { hydrated: boolean; failure?: { message: string; code?: string } };

/** Return true only when an engine explicitly reports the daemon's progressive-discovery code. */
export function capabilityDiscoveryPending(response: CapabilitiesResult): boolean {
  return (response.engines ?? []).some((engine) => engine.availability.state === "discovering" && engine.availability.code === CAPABILITY_DISCOVERY_PENDING) ||
    (response.provider_targets ?? []).some((target) => target.availability.state === "discovering" || target.observation.state === "discovering");
}

/** Project one validated direct provider surface without inventing optional model metadata. */
export function providerTargetView(target: ProviderTargetCapability): ProviderTargetView {
  return {
    ...target,
    availability: { ...target.availability },
    observation: { ...target.observation },
    models: target.models.map((model) => ({
      id: model.id,
      label: model.label,
      ...(model.description ? { description: model.description } : {}),
      reasoning_efforts: [...(model.reasoning_efforts ?? [])],
      ...(model.default_effort ? { default_effort: model.default_effort } : {}),
      supports_adaptive_thinking: model.supports_adaptive_thinking === true,
      supports_fast_mode: model.supports_fast_mode === true,
      ...(model.storage_kind ? { storage_kind: model.storage_kind } : {}),
      ...(model.runtime_ids ? { runtime_ids: [...model.runtime_ids] } : {}),
      ...(model.locations ? { locations: [...model.locations] } : {}),
      ...(model.source_ref ? { source_ref: model.source_ref } : {}),
      ...(model.checked_at ? { checked_at: model.checked_at } : {}),
      ...(model.compatibility ? { compatibility: model.compatibility } : {}),
      ...(model.availability ? { availability: { ...model.availability } } : {}),
    })),
  };
}

/** Compare one complete capability-normalized profile without conflating absent optional fields. */
export function sameProfile(left: ConversationProfile | null, right: ConversationProfile): boolean {
  return !!left && left.platform === right.platform && left.model === right.model &&
    left.reasoning_effort === right.reasoning_effort && left.max_turns === right.max_turns &&
    left.permission_mode === right.permission_mode && left.auth_mode === right.auth_mode;
}

/** Bind an ephemeral reply label to the immutable active run profile, never the staged selector. */
export function activeReplyAttribution(engine: string | undefined, profile: ConversationProfile | null): ModelIoReplyAttribution | undefined {
  const model = cleanOptional(profile?.model);
  const provider = engine === "local_llm" ? cleanOptional(profile?.platform) : cleanOptional(engine);
  return provider && model ? { provider, model } : undefined;
}

export interface ThreadRatingMetadata {
  threadRating?: ThreadRating;
  ratingUpdatedAt?: string;
}

/** ARC-068 receipt lifecycle. `claimed` means durable and still in flight, never "nothing happened". */
export type DurableReceiptState = "claimed" | "accepted" | "terminal";

export interface DurableRequestReceipt {
  clientRequestId: string;
  sessionId: string;
  agentRunId: string;
  /** Absent when the daemon derived the receipt from chat events (a conversation predating the table). */
  state?: DurableReceiptState;
  /** Bounded status token the daemon settled the request with; never a response body. */
  code?: string;
}

function receiptState(value: unknown): DurableReceiptState | undefined {
  return value === "claimed" || value === "accepted" || value === "terminal" ? value : undefined;
}

/** Accept only an exact C7/session-list receipt whose filtered session/run row is present.
 *
 * The daemon's `request_receipt` is a SUPERSET as of ARC-068: `state`/`operation`/`code` are added and
 * the original three keys are unchanged, so this reader accepts both the row-backed and the legacy
 * derived shape and simply reports `state` as undefined for the latter.
 */
export function durableRequestReceipt(response: Record<string, unknown>, clientRequestId: string): DurableRequestReceipt | undefined {
  const receipt = response.request_receipt;
  if (!receipt || typeof receipt !== "object" || Array.isArray(receipt)) return undefined;
  const row = receipt as Record<string, unknown>;
  if (row.client_request_id !== clientRequestId || typeof row.session_id !== "string" || !row.session_id
    || typeof row.agent_run_id !== "string" || !row.agent_run_id) return undefined;
  const sessions = Array.isArray(response.sessions) ? response.sessions : [];
  const sessionMatches = sessions.some((value) => {
    if (!value || typeof value !== "object" || Array.isArray(value)) return false;
    const session = value as Record<string, unknown>;
    return session.session_id === row.session_id && Array.isArray(session.runs)
      && session.runs.some((run) => !!run && typeof run === "object" && !Array.isArray(run)
        && (run as Record<string, unknown>).id === row.agent_run_id);
  });
  if (!sessionMatches) return undefined;
  const state = receiptState(row.state);
  const code = typeof row.code === "string" && row.code ? row.code : undefined;
  return {
    clientRequestId,
    sessionId: row.session_id,
    agentRunId: row.agent_run_id,
    ...(state ? { state } : {}),
    ...(code ? { code } : {}),
  };
}

/** Read one canonical rating projection; null means absent row and undefined means malformed authority. */
export function threadRatingMetadata(response: Record<string, unknown>, sessionId: string): ThreadRatingMetadata | null | undefined {
  const rows = Array.isArray(response.sessions) ? response.sessions : [];
  const row = rows.find((value) => value && typeof value === "object" && !Array.isArray(value) && (value as Record<string, unknown>).session_id === sessionId);
  if (!row || typeof row !== "object" || Array.isArray(row)) return null;
  const data = row as Record<string, unknown>;
  const rating = data.thread_rating;
  const updatedAt = data.rating_updated_at;
  if (rating === null || rating === undefined) return updatedAt === null || updatedAt === undefined ? {} : undefined;
  if (rating !== "poor" && rating !== "acceptable" && rating !== "excellent") return undefined;
  if (typeof updatedAt !== "string" || !updatedAt.trim() || updatedAt.length > 128) return undefined;
  return { threadRating: rating, ratingUpdatedAt: updatedAt };
}

export interface PersistedRun {
  session_id: string;
  agent_run_id: string;
  profile_hash?: string;
}

export interface MementoPort {
  get<T>(key: string, defaultValue?: T): T | undefined;
  update(key: string, value: unknown): PromiseLike<void>;
  updateCursor?(cursor: number): void;
}

export interface SessionIndexPort {
  current(): Record<string, unknown> | undefined;
}

/** Pure history reads that retain loopback shapes while falling back to the direct control-database CLI reads when unavailable. */
export interface SessionHistoryReadPort extends ModelIoReadPort {
  list(args?: { controller?: "driven" | "observed"; limit?: number; clientRequestId?: string }): Promise<Record<string, unknown>>;
  eventsOnce(agentRunId: string, since?: number, limit?: number): Promise<Record<string, unknown>>;
}

/**
 * UIX-019/020: read-through of the two user settings the composer resolves against. Read live so a
 * settings change lands on the next snapshot without reconstruction. Absent (tests, minimal hosts) =>
 * built-in language and no configured limits (the composer falls back to the governed context envelope).
 */
export interface ConversationSettingsPort {
  /** kaizen.language: the selected text-map language pack id (built-in English when unset). */
  language(): string | undefined;
  /** kaizen.contextLimits: the per-scope governed-context upload limits map (empty when unset). */
  contextLimits(): ContextLimitsConfig | undefined;
}

export interface RendererPort {
  id: string;
  postMessage(message: HostToWebview): PromiseLike<boolean> | void;
}

export interface SessionPort {
  readonly runId: string | null;
  readonly session: string | null;
  capabilities(refresh?: boolean, force?: boolean): Promise<CapabilitiesResult>;
  list(args?: { controller?: "driven" | "observed"; limit?: number; clientRequestId?: string }): Promise<Record<string, unknown>>;
  eventsOnce(agentRunId: string, since?: number, limit?: number): Promise<Record<string, unknown>>;
  modelIo?(agentRunId: string, afterId?: string, limit?: number): Promise<Record<string, unknown>>;
  modelIoChunk?(agentRunId: string, modelIoId: string, index: number): Promise<Record<string, unknown>>;
  start(request: StartRequest, options?: StartOptions): Promise<StartResult>;
  resume(agentRunId: string, sessionId?: string | null): void;
  setStreaming(enabled: boolean): void;
  turn(prompt: string, envelope?: TurnEnvelope): Promise<Record<string, unknown>>;
  rating(sessionId: string, rating: ThreadRating | null): Promise<Record<string, unknown>>;
  prune(sessionId: string): Promise<Record<string, unknown>>;
  steer(instruction: string): Promise<Record<string, unknown>>;
  interrupt(): Promise<Record<string, unknown>>;
  close(): Promise<Record<string, unknown>>;
  kill(): Promise<Record<string, unknown>>;
  approve(
    correlationId: string,
    decision: "approve" | "deny",
    sessionId?: string,
    confirmation?: { expected_revision: number; snapshot_set_sha256: string; metadata_confirmed: boolean },
    answers?: Record<string, string>,
    sourceRevisionId?: string,
  ): Promise<Record<string, unknown>>;
  revise?(args: { revises_model_io_id: string; edited_payload: unknown; reason: string; correlation_id?: string; turn_id?: string }): Promise<Record<string, unknown>>;
  auditMode?(enabled: boolean): Promise<Record<string, unknown>>;
  workflowList?(args?: Record<string, unknown>): Promise<Record<string, unknown>>;
  workflowControl?(workflowId: string, action: string, args?: Record<string, unknown>): Promise<Record<string, unknown>>;
  workflowRevise?(workflowId: string, source: string, reason: string, revisionRoute: "save" | "edit", expectedSourceRevisionId?: string): Promise<Record<string, unknown>>;
  workflowDiscover?(args?: Record<string, unknown>): Promise<Record<string, unknown>>;
  dispose(): void;
}

export type SessionFactory = (callbacks: SessionClientCallbacks) => SessionPort;

export interface ControllerPrompts {
  confirmFull(): Promise<boolean>;
  confirmNewConversation(): Promise<boolean>;
  confirmPrune(target: { sessionId: string; title?: string; active: boolean }): Promise<boolean>;
  confirmEphemeralLoss?(state: { hasDraft: boolean; queuedCount: number; contextCount: number; imageCount: number }): Promise<boolean>;
}

export interface ModelRecoveryRequest {
  action: "relink" | "redownload" | "delete";
  targetId: string;
  model: CapabilityModel;
}

export interface ControllerEnvironment {
  root: ConversationSnapshot["root"];
  connection: ConversationSnapshot["connection"];
  /** Shared Fleet/engine truth; Chat Stop must not depend on whether a conversation turn is active. */
  engineStoppable?: boolean;
  localRuntimeActivity?: ConversationSnapshot["localRuntimeActivity"];
  localRuntimeStates?: Partial<Record<ComposerRuntimePlatform, ComposerRuntimeRunState>>;
  startLocalRuntime?: (platform: ComposerRuntimePlatform) => Promise<boolean>;
  stopLocalRuntime?: (platform: ComposerRuntimePlatform) => Promise<boolean>;
  recoverModel?: (request: ModelRecoveryRequest) => Promise<boolean>;
  pickComposerChoice?: (request: {
    control: "profile" | "service" | "model";
    title: string;
    selectedValue?: string;
    items: Array<{ value: string; label: string; title: string; unavailable?: boolean }>;
  }) => Promise<string | undefined>;
  promptComposerProfile?: (request: {
    serviceLabel: string;
    authModes: ComposerProfileAuthMode[];
  }) => Promise<{ name: string; authMode: ComposerProfileAuthMode } | undefined>;
  loadComposerState?: () => Promise<unknown>;
  saveComposerState?: (state: ComposerPersistedState) => Promise<void>;
  manageComposerProfileTransfer?: (state: ComposerPersistedState) => Promise<unknown | undefined>;
}

/** Structured result of a turn-starting engine-ensure attempt (mirrors EngineSupervisor). */
export interface EnsureEngineResult {
  ok: boolean;
  code?: "DAEMON_SPAWN_FAILED" | "DAEMON_UNREACHABLE";
  message?: string;
}

/**
 * Turn-starting engine guard (D21). Called before startConversation/turn, steer, interrupt, approval
 * resolution, rating write, prune, and workflow ops — never from initialize, capability discovery,
 * history browse, or the observed poll. When absent (tests, non-engine hosts), the controller behaves
 * as before and every action goes straight to loopback.
 */
export type EnsureEngine = () => Promise<EnsureEngineResult>;

/**
 * ARC-039 daemon-less capability hydration (C9). Reads the persisted capability snapshot for the activation
 * workspace root, returning the SAME wire shape session/capabilities serves. Called only when the live path
 * is unreachable or non-OK and no live catalog exists yet, before the last-resort memento cache — so a VSIX reinstall
 * (which clears the memento) still restores the discovered providers from the durable DB. When absent (tests,
 * non-engine hosts), the controller falls straight through to the memento fallback as before.
 */
export type SnapshotCapabilityReader = (workspaceRoot: string, forceModelCatalogCheck?: boolean) => Promise<CapabilitiesResult>;

export interface PendingDiffApproval {
  agentRunId: string;
  correlationId: string;
  sequenceNo: number;
  diff: NegotiatedDiff;
  corrupt: boolean;
}
