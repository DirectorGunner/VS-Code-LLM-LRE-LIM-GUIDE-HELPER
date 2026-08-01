/** Capability normalization and portable workspace comparison for the session wire. */
import * as path from "node:path";
import type {
  AuthMode,
  CapabilityModel,
  EngineCapability,
  LocalPlatformId,
  LocalPlatformCapability,
  MaxTurnsBounds,
  ObservationState,
  PermissionMode,
  ProviderTargetCapability,
  RuntimeCapability,
  WorkspaceTargetingCapability,
} from "./sessionClient";
export const WORKFLOW_ROUTES = [
  "launch", "status", "stop", "pause", "resume", "restart", "save", "rerun", "edit", "external_discovery", "private_transcript_scan",
] as const;

export type WorkflowRoute = typeof WORKFLOW_ROUTES[number];

const WORKFLOW_ROUTE_AUTHORITIES: Record<WorkflowRoute, string> = {
  launch: "sdk_workflow", status: "sdk_workflow", stop: "query.stopTask", pause: "none",
  resume: "model_mediated_workflow", restart: "model_mediated_workflow", save: "kaizen_revision",
  rerun: "model_mediated_workflow", edit: "kaizen_revision", external_discovery: "read_only_observation",
  private_transcript_scan: "read_only_observation",
};

export interface WorkflowCapabilityResult {
  available: boolean;
  code?: string;
  reason?: string;
  authority: string;
}

export interface EngineFeatures {
  streaming: boolean;
  image_attachments: boolean;
  governed_context: boolean | undefined;
  diff_snapshots: boolean;
  writer_leasing: boolean;
  subscription_auth: boolean;
  controlled_tools: boolean;
  process_execution: boolean;
  workflows: boolean;
  audit_output: boolean;
}

/** Fail closed while preserving the governed-context missing-metadata state. */
export function normalizeFeatures(value: unknown): EngineFeatures {
  const source = typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
  return {
    streaming: source.streaming === true,
    image_attachments: source.image_attachments === true,
    governed_context: source.governed_context === true ? true : source.governed_context === false ? false : undefined,
    diff_snapshots: source.diff_snapshots === true,
    writer_leasing: source.writer_leasing === true,
    subscription_auth: source.subscription_auth === true,
    controlled_tools: source.controlled_tools === true,
    process_execution: source.process_execution === true,
    workflows: source.workflows === true,
    audit_output: source.audit_output === true,
  };
}

/** Accept only the exact canonical workspace-targeting attestation shape. */
export function normalizeWorkspaceTargeting(value: unknown): WorkspaceTargetingCapability | undefined {
  const source = recordOf(value);
  if (Object.keys(source).sort().join("\0") !== "available\0workspace_root" || source.available !== true) return undefined;
  const workspaceRoot = boundedText(source.workspace_root, 4_096);
  return workspaceRoot && path.isAbsolute(workspaceRoot) ? { available: true, workspace_root: path.resolve(workspaceRoot) } : undefined;
}

/** Compare absolute workspace identities using the host filesystem's case contract. */
export function sameWorkspaceRoot(left: string, right: string): boolean {
  const a = path.resolve(left);
  const b = path.resolve(right);
  return process.platform === "win32" ? a.toLowerCase() === b.toLowerCase() : a === b;
}

/** Serialize one finite JSON-compatible value deterministically for revision upload hashing. */
export function canonicalRevisionJson(value: unknown, ancestors: Set<object> = new Set()): string {
  if (value === null) return "null";
  if (typeof value === "string" || typeof value === "boolean") return JSON.stringify(value);
  if (typeof value === "number") {
    if (!Number.isFinite(value)) throw new Error("DENIED_MODEL_IO_SERIALIZATION");
    return JSON.stringify(value);
  }
  if (typeof value !== "object") throw new Error("DENIED_MODEL_IO_SERIALIZATION");
  if (ancestors.has(value)) throw new Error("DENIED_MODEL_IO_SERIALIZATION");
  ancestors.add(value);
  try {
    if (Array.isArray(value)) return `[${value.map((entry) => canonicalRevisionJson(entry, ancestors)).join(",")}]`;
    const prototype = Object.getPrototypeOf(value);
    if (prototype !== Object.prototype && prototype !== null) throw new Error("DENIED_MODEL_IO_SERIALIZATION");
    const row = value as Record<string, unknown>;
    return `{${Object.keys(row).sort(compareUnicodeScalars).map((key) => `${JSON.stringify(key)}:${canonicalRevisionJson(row[key], ancestors)}`).join(",")}}`;
  } finally {
    ancestors.delete(value);
  }
}

/** Match Python's locale-independent Unicode scalar ordering for canonical object keys. */
function compareUnicodeScalars(left: string, right: string): number {
  const a = [...left];
  const b = [...right];
  for (let index = 0; index < Math.min(a.length, b.length); index += 1) {
    const delta = (a[index].codePointAt(0) ?? 0) - (b[index].codePointAt(0) ?? 0);
    if (delta) return delta;
  }
  return a.length - b.length;
}

/** Validate exact UTF-8 text without truncation or replacement-code-point encoding. */
export function validUtf8Text(value: string, maximumBytes: number): boolean {
  if (!value.trim() || value.includes("\0") || Buffer.byteLength(value, "utf8") > maximumBytes) return false;
  for (let index = 0; index < value.length; index += 1) {
    const code = value.charCodeAt(index);
    if (code >= 0xd800 && code <= 0xdbff) {
      const next = value.charCodeAt(index + 1);
      if (next < 0xdc00 || next > 0xdfff) return false;
      index += 1;
    } else if (code >= 0xdc00 && code <= 0xdfff) return false;
  }
  return true;
}

const PERMISSION_MODES = new Set<PermissionMode>(["plan", "ask", "agent", "full"]);
const AUTH_MODES = new Set<AuthMode>(["none", "subscription", "api-key"]);
const RUNTIME_STATES = new Set<RuntimeCapability["status"]>(["ready", "auth_required", "unavailable"]);
const OBSERVATION_STATES = new Set<ObservationState>(["available", "partial", "discovering", "unavailable"]);
const LOCAL_PLATFORM_PROTOCOLS = new Map<LocalPlatformId, LocalPlatformId>([
  ["ollama", "ollama"], ["openai_compatible", "openai_compatible"], ["transformers", "transformers"],
]);
const MAX_LOCAL_PLATFORMS = LOCAL_PLATFORM_PROTOCOLS.size;
const MAX_PLATFORM_MODELS = 256;
const MAX_TURNS_CEILING = 32;

/** Fail-closed normalization for additive capability fields; malformed optional fields disappear. */
export function normalizeEngineCapability(value: unknown): EngineCapability[] {
  if (!value || typeof value !== "object" || Array.isArray(value)) return [];
  const source = value as Record<string, unknown>;
  const id = boundedText(source.id, 128);
  const label = boundedText(source.label, 256);
  if (!id || !label || typeof source.drivable !== "boolean") return [];
  const availabilitySource = recordOf(source.availability);
  const state = boundedText(availabilitySource.state, 64) ?? "unavailable";
  const code = boundedText(availabilitySource.code, 128);
  const message = boundedText(availabilitySource.message, 512);
  const models = Array.isArray(source.models) ? source.models.flatMap(normalizeModel) : [];
  const defaultModel = boundedText(source.default_model, 256);
  const platforms = id === "local_llm" ? normalizeLocalPlatforms(source.platforms) : undefined;
  const defaultPlatform = boundedText(source.default_platform, 128);
  const platformDefault = platforms?.find((platform) => platform.id === defaultPlatform)?.id;
  const defaultEffort = boundedText(source.default_reasoning_effort, 64);
  const normalizedRuntime = normalizeRuntime(source.runtime);
  const runtime = normalizedRuntime && state === "auth_required"
    ? { ...normalizedRuntime, status: "auth_required" as const }
    : normalizedRuntime;
  const maxTurns = normalizeMaxTurns(source.max_turns);
  const probedAt = boundedText(source.probed_at, 64);
  return [{
    id,
    label,
    drivable: source.drivable,
    availability: { state, ...(code ? { code } : {}), ...(message ? { message } : {}) },
    models,
    ...(defaultModel && models.some((model) => model.id === defaultModel) ? { default_model: defaultModel } : {}),
    ...(platforms && platformDefault ? { platforms, default_platform: platformDefault } : {}),
    ...(defaultEffort ? { default_reasoning_effort: defaultEffort } : {}),
    auth_modes: arrayOf(source.auth_modes, AUTH_MODES),
    permission_modes: arrayOf(source.permission_modes, PERMISSION_MODES),
    warnings: Array.isArray(source.warnings)
      ? source.warnings.flatMap((warning) => boundedText(warning, 512) ?? []).slice(0, 16)
      : [],
    features: normalizeFeatures(source.features),
    workflow_capabilities: normalizeWorkflowCapabilities(source.workflow_capabilities),
    ...(runtime ? { runtime } : {}),
    ...(maxTurns ? { max_turns: maxTurns } : {}),
    ...(probedAt ? { probed_at: probedAt } : {}),
  }];
}

/** Preserve bounded daemon-truthed provider surfaces; reject partial or duplicate target identities. */
export function normalizeProviderTargetCapabilities(value: unknown): ProviderTargetCapability[] {
  if (!Array.isArray(value) || value.length > 32) return [];
  const targets = value.flatMap(normalizeProviderTargetCapability);
  if (targets.length !== value.length || new Set(targets.map((target) => target.id)).size !== targets.length) return [];
  return targets;
}

function normalizeProviderTargetCapability(value: unknown): ProviderTargetCapability[] {
  const source = recordOf(value);
  const id = boundedText(source.id, 128);
  const label = boundedText(source.label, 256);
  const engineId = boundedText(source.engine_id, 128);
  const providerId = boundedText(source.provider_id, 128);
  const transportId = boundedText(source.transport_id, 128);
  if (!id || !label || !engineId || !providerId || !transportId || typeof source.detected !== "boolean" || typeof source.drivable !== "boolean"
    || (source.provider_default_preflight !== undefined && typeof source.provider_default_preflight !== "boolean")) return [];
  if (!Array.isArray(source.models) || source.models.length > MAX_PLATFORM_MODELS) return [];
  const models = source.models.flatMap(normalizeModel);
  if (models.length !== source.models.length || new Set(models.map((model) => model.id)).size !== models.length) return [];
  const availabilitySource = recordOf(source.availability);
  const availabilityState = boundedText(availabilitySource.state, 64);
  const observationSource = recordOf(source.observation);
  const observationState = boundedText(observationSource.state, 64) as ObservationState | undefined;
  if (!availabilityState || !observationState || !OBSERVATION_STATES.has(observationState)) return [];
  const availabilityCode = boundedText(availabilitySource.code, 128);
  const availabilityMessage = boundedText(availabilitySource.message, 512);
  const observationCode = boundedText(observationSource.code, 128);
  const observationMessage = boundedText(observationSource.message, 512);
  const defaultModel = boundedText(source.default_model, 256);
  return [{
    id,
    label,
    engine_id: engineId,
    provider_id: providerId,
    transport_id: transportId,
    detected: source.detected,
    ...(source.provider_default_preflight === true ? { provider_default_preflight: true } : {}),
    availability: {
      state: availabilityState,
      ...(availabilityCode ? { code: availabilityCode } : {}),
      ...(availabilityMessage ? { message: availabilityMessage } : {}),
    },
    observation: {
      state: observationState,
      ...(observationCode ? { code: observationCode } : {}),
      ...(observationMessage ? { message: observationMessage } : {}),
    },
    drivable: source.drivable,
    models,
    ...(defaultModel && models.some((model) => model.id === defaultModel) ? { default_model: defaultModel } : {}),
  }];
}

/** Normalize the complete bounded local-platform catalog or omit the additive feature as malformed. */
function normalizeLocalPlatforms(value: unknown): LocalPlatformCapability[] | undefined {
  if (!Array.isArray(value) || value.length < 1 || value.length > MAX_LOCAL_PLATFORMS) return undefined;
  const platforms = value.map(normalizeLocalPlatform);
  if (platforms.some((platform) => platform === undefined)) return undefined;
  const rows = platforms as LocalPlatformCapability[];
  return new Set(rows.map((platform) => platform.id)).size === rows.length ? rows : undefined;
}

/** Retain only the two truthful MVP platform descriptors and their existing model metadata. */
function normalizeLocalPlatform(value: unknown): LocalPlatformCapability | undefined {
  const source = recordOf(value);
  const id = boundedText(source.id, 128) as LocalPlatformId | undefined;
  const protocol = boundedText(source.protocol, 128) as LocalPlatformId | undefined;
  const label = boundedText(source.label, 256);
  if (!id || !protocol || !label || LOCAL_PLATFORM_PROTOCOLS.get(id) !== protocol) return undefined;
  if (!Array.isArray(source.models) || source.models.length > MAX_PLATFORM_MODELS) return undefined;
  const models = source.models.flatMap(normalizeModel);
  if (models.length !== source.models.length || new Set(models.map((model) => model.id)).size !== models.length) return undefined;
  const availabilitySource = recordOf(source.availability);
  const state = boundedText(availabilitySource.state, 64) ?? "unavailable";
  const code = boundedText(availabilitySource.code, 128);
  const message = boundedText(availabilitySource.message, 512);
  const defaultModel = boundedText(source.default_model, 256);
  return {
    id,
    label,
    protocol,
    availability: { state, ...(code ? { code } : {}), ...(message ? { message } : {}) },
    models,
    ...(defaultModel && models.some((model) => model.id === defaultModel) ? { default_model: defaultModel } : {}),
  };
}

/** Materialize every supported workflow route; absent or malformed descriptors remain unavailable. */
export function normalizeWorkflowCapabilities(value: unknown): Record<WorkflowRoute, WorkflowCapabilityResult> {
  const source = recordOf(value);
  return Object.fromEntries(WORKFLOW_ROUTES.map((route) => {
    const descriptor = recordOf(source[route]);
    const code = boundedText(descriptor.code, 128);
    const reason = boundedText(descriptor.reason, 512);
    const authority = boundedText(descriptor.authority, 64);
    const available = descriptor.available;
    const expectedAuthority = WORKFLOW_ROUTE_AUTHORITIES[route];
    const brightCodeValid = !Object.hasOwn(descriptor, "code") || descriptor.code === null;
    const darkAuthorityValid = authority === expectedAuthority || authority === "none";
    const reasonValid = !Object.hasOwn(descriptor, "reason") || descriptor.reason === null || typeof descriptor.reason === "string";
    const tupleValid = typeof available === "boolean" && reasonValid && (available
      ? route !== "pause" && authority === expectedAuthority && brightCodeValid
      : darkAuthorityValid && !!code);
    if (!tupleValid) return [route, { available: false, authority: "unavailable" }];
    return [route, {
      available,
      ...(code ? { code } : {}),
      ...(reason ? { reason } : {}),
      authority: authority as string,
    }];
  })) as Record<WorkflowRoute, WorkflowCapabilityResult>;
}

function normalizeModel(value: unknown): CapabilityModel[] {
  const source = recordOf(value);
  const id = boundedText(source.id, 256);
  const label = boundedText(source.label, 256);
  if (!id || !label) return [];
  const reasoningEfforts = Array.isArray(source.reasoning_efforts)
    ? [...new Set(source.reasoning_efforts.flatMap((effort) => boundedText(effort, 64) ?? []))]
    : [];
  const defaultEffort = boundedText(source.default_effort, 64);
  const description = boundedText(source.description, 1024);
  const storageKind = boundedText(source.storage_kind, 64);
  const compatibility = boundedText(source.compatibility, 32);
  const runtimeIds = Array.isArray(source.runtime_ids) && source.runtime_ids.length <= 8
    ? source.runtime_ids.flatMap((runtime) => boundedText(runtime, 64) ?? [])
      .filter((runtime): runtime is "ollama" | "llama_cpp" | "transformers" | "vllm" =>
        runtime === "ollama" || runtime === "llama_cpp" || runtime === "transformers" || runtime === "vllm")
    : undefined;
  const locations = Array.isArray(source.locations) && source.locations.length <= 32
    ? source.locations.flatMap((location) => boundedText(location, 4096) ?? [])
    : undefined;
  const sourceRef = boundedText(source.source_ref, 1024);
  const checkedAt = boundedText(source.checked_at, 64);
  const modelAvailability = recordOf(source.availability);
  const modelAvailabilityState = boundedText(modelAvailability.state, 32);
  const modelAvailabilityCode = boundedText(modelAvailability.code, 128);
  const modelAvailabilityMessage = boundedText(modelAvailability.message, 512);
  return [{
    id,
    label,
    ...(description ? { description } : {}),
    reasoning_efforts: reasoningEfforts,
    ...(defaultEffort && reasoningEfforts.includes(defaultEffort) ? { default_effort: defaultEffort } : {}),
    supports_adaptive_thinking: source.supports_adaptive_thinking === true,
    supports_fast_mode: source.supports_fast_mode === true,
    ...(storageKind === "ollama_manifest" || storageKind === "gguf" || storageKind === "huggingface_snapshot"
      ? { storage_kind: storageKind } : {}),
    ...(runtimeIds ? { runtime_ids: [...new Set(runtimeIds)] } : {}),
    ...(locations ? { locations } : {}),
    ...(sourceRef ? { source_ref: sourceRef } : {}),
    ...(checkedAt ? { checked_at: checkedAt } : {}),
    ...(compatibility === "chat" || compatibility === "non_chat" || compatibility === "unknown"
      ? { compatibility } : {}),
    ...(modelAvailabilityCode && (modelAvailabilityState === "available" || modelAvailabilityState === "unavailable")
      ? { availability: {
        state: modelAvailabilityState, code: modelAvailabilityCode,
        ...(modelAvailabilityMessage ? { message: modelAvailabilityMessage } : {}),
      } } : {}),
  }];
}

function normalizeRuntime(value: unknown): RuntimeCapability | undefined {
  const source = recordOf(value);
  const kind = boundedText(source.kind, 128);
  const status = boundedText(source.status, 32);
  if (!kind || !status || !RUNTIME_STATES.has(status as RuntimeCapability["status"])) return undefined;
  const version = boundedText(source.version, 128);
  return { kind, status: status as RuntimeCapability["status"], ...(version ? { version } : {}) };
}

function normalizeMaxTurns(value: unknown): MaxTurnsBounds | undefined {
  const source = recordOf(value);
  const minimum = safeInteger(source.min);
  const fallback = safeInteger(source.default);
  const maximum = safeInteger(source.max);
  if (minimum === undefined || fallback === undefined || maximum === undefined) return undefined;
  if (minimum < 1 || minimum > fallback || fallback > maximum || maximum > MAX_TURNS_CEILING) return undefined;
  return { min: minimum, default: fallback, max: maximum };
}

export function recordOf(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

function boundedText(value: unknown, max: number): string | undefined {
  if (typeof value !== "string") return undefined;
  const text = value.trim();
  return text && text.length <= max ? text : undefined;
}

export function safeInteger(value: unknown): number | undefined {
  return typeof value === "number" && Number.isSafeInteger(value) ? value : undefined;
}

function arrayOf<T extends string>(value: unknown, allowed: ReadonlySet<T>): T[] {
  return Array.isArray(value)
    ? [...new Set(value.filter((entry): entry is T => typeof entry === "string" && allowed.has(entry as T)))]
    : [];
}
