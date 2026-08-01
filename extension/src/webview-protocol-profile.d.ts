/** Types-only contract shared by the extension host and both chat renderers. */

export type CorrelationId = string;
export type PermissionMode = "plan" | "ask" | "agent" | "full";
export type AuthMode = "none" | "subscription" | "api-key";
export type LocalPlatformId = "ollama" | "openai_compatible" | "transformers";
export type ThreadRating = "poor" | "acceptable" | "excellent";

export interface ProfileSelection {
  platform?: LocalPlatformId;
  model?: string;
  reasoning_effort?: string;
  max_turns?: number;
  permission_mode: PermissionMode;
  auth_mode: AuthMode;
}

export type ComposerSelectControlId = "profile" | "service" | "model" | "effort" | "permission";
export type ComposerRuntimePlatform = "ollama" | "llama.cpp";
export type ComposerRuntimeRunState = "owned" | "external" | false;

export interface ComposerChoiceView {
  value: string;
  label: string;
  title: string;
  unavailable?: boolean;
}

export interface ComposerControlActionView {
  id: "create-profile" | "transfer-profiles" | "recover-model-location" | "redownload-model" | "delete-model-record";
  label: string;
  title: string;
}

export interface ComposerSelectControlView {
  id: ComposerSelectControlId;
  label: "Profile" | "Service" | "Model" | "Effort" | "Permissions";
  applicable: boolean;
  enabled: boolean;
  disabledReason?: string;
  selectedValue?: string;
  selectedLabel?: string;
  options: ComposerChoiceView[];
  actions: ComposerControlActionView[];
  totalOptions: number;
  hasMore: boolean;
}

/** Persistent Service-runtime action rendered between Service and Model. */
export interface ComposerRuntimeControlView {
  id: "runtime";
  applicable: boolean;
  enabled: boolean;
  action: "start" | "stop";
  state: "unavailable" | "stopped" | "starting" | "owned" | "external" | "stopping" | "cancelled" | "failed";
  platform?: ComposerRuntimePlatform;
  title: string;
  ariaLabel: string;
}

/** Host-owned selected-profile readiness; color is supplemental to the explicit label/title. */
export interface ComposerReadinessView {
  state: "ready" | "not-ready";
  code: string;
  label: string;
  title: string;
}

/** Host-owned legend for the two-row composer; the webview renders this authority without re-deriving control behavior. */
export interface ComposerControlChartView {
  version: 1;
  shortListLimit: 7;
  rows: {
    primary: readonly ["profile", "service", "runtime", "model", "effort", "files"];
    secondarySummary: readonly ["profile", "service", "model"];
    secondaryActions: readonly ["permission", "send"];
  };
  controls: {
    profile: ComposerSelectControlView;
    service: ComposerSelectControlView;
    runtime: ComposerRuntimeControlView;
    model: ComposerSelectControlView;
    effort: ComposerSelectControlView;
    permission: ComposerSelectControlView;
  };
  selectionSummary: { text: string; title: string; parts: string[]; readiness: ComposerReadinessView };
  submission: { enabled: boolean; code: string; title: string };
}

export interface CapabilityModelView {
  id: string;
  label: string;
  description?: string;
  reasoning_efforts: string[];
  default_effort?: string;
  supports_adaptive_thinking: boolean;
  supports_fast_mode: boolean;
  storage_kind?: "ollama_manifest" | "gguf" | "huggingface_snapshot";
  runtime_ids?: Array<"ollama" | "llama_cpp" | "transformers" | "vllm">;
  locations?: string[];
  source_ref?: string;
  checked_at?: string;
  compatibility?: "chat" | "non_chat" | "unknown";
  availability?: { state: "available" | "unavailable"; code: string; message?: string };
}

export type ProviderObservationState = "available" | "partial" | "discovering" | "unavailable";

export interface ProviderTargetView {
  /** Stable surface identity; surfaces sharing one vendor or engine remain separate choices. */
  id: string;
  label: string;
  engine_id: string;
  provider_id: string;
  transport_id: string;
  detected: boolean;
  /** The provider resolves and attests its default model before the first prompt crosses the boundary. */
  provider_default_preflight?: boolean;
  availability: { state: string; code?: string; message?: string };
  observation: { state: ProviderObservationState; code?: string; message?: string };
  drivable: boolean;
  models: CapabilityModelView[];
  default_model?: string;
}

export interface LocalPlatformCapabilityView {
  id: LocalPlatformId;
  label: string;
  protocol: LocalPlatformId;
  availability: { state: string; code?: string; message?: string };
  models: CapabilityModelView[];
  default_model?: string;
}

export interface EngineCapabilityView {
  id: string;
  label: string;
  drivable: boolean;
  availability: { state: string; code?: string; message?: string };
  models: CapabilityModelView[];
  default_model?: string;
  platforms?: LocalPlatformCapabilityView[];
  default_platform?: LocalPlatformId;
  default_reasoning_effort?: string;
  auth_modes: AuthMode[];
  permission_modes: PermissionMode[];
  warnings: string[];
  /** Governed context, leases, tools, workflows, and Audit Output are daemon-enforced capability gates. */
  features: {
    streaming: boolean;
    image_attachments: boolean;
    /** Tri-state (UIX-012/016): absent = metadata not advertised; only an explicit false degrades staging. */
    governed_context?: boolean;
    diff_snapshots: boolean;
    writer_leasing: boolean;
    subscription_auth: boolean;
    controlled_tools: boolean;
    process_execution: boolean;
    workflows: boolean;
    audit_output: boolean;
  };
  workflowCapabilities: Record<string, { available: boolean; code?: string; reason?: string; authority: string }>;
  runtime?: {
    kind: string;
    version?: string;
    status: "ready" | "auth_required" | "unavailable";
  };
  maxTurns?: { min: number; default: number; max: number };
  /** UIX-035: compact "validated Nh ago" suffix when this entry was hydrated from a persisted snapshot
   * (ARC-039); absent (cleared) the moment a live revalidation pass confirms the entry. */
  snapshotLabel?: string;
}
