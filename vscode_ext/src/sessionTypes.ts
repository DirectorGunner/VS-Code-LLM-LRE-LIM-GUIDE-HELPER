/** The types of the frozen Harness UI session wire: requests, capabilities, events, listings and results of the session client. */

import type { LoopbackResponse } from "./protocol";
import type { ThreadRating, WireEvent } from "./webviewProtocol";
import type { EngineFeatures, WorkflowCapabilityResult, WorkflowRoute } from "./capability-normalization";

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
  /** UTC ISO instant the persisted snapshot was probed, surfaced as a staleness label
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
  request_receipt?: {
    client_request_id: string;
    session_id: string;
    turn_id: string;
    model_execution_id?: string;
  };
}

export interface SessionRatingResult extends LoopbackResponse {
  status: string;
  session_id?: string;
  rating?: ThreadRating | null;
  rating_updated_at?: string | null;
}

// The deletion closure is the six typed session-attachment links plus the
// session-owned record tables.
export const SESSION_PRUNE_DELETE_KEYS = [
  "session_goal", "session_plan", "session_task", "session_gotcha",
  "session_learning", "session_learned",
  "user_instructions", "approval_requests", "operation_receipt", "kaizen_agent_sessions",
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
