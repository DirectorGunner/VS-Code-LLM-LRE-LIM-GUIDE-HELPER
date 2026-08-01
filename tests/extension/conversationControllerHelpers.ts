import assert from "node:assert/strict";

import { ConversationController, ControllerEnvironment, ControllerPrompts, EnsureEngineResult, MementoPort, RendererPort, SessionPort } from "../../extension/src/conversationController";
import type { StagedContext } from "../../extension/src/contextStager";
import type { ConversationSnapshot, HostToWebview, ThreadRating, WireEvent } from "../../extension/src/webviewProtocol";
import type { CapabilitiesResult, EngineCapability, EngineFeatures, ProviderTargetCapability, SessionClientCallbacks, StartOptions, StartRequest, StartResult, TurnEnvelope } from "../../extension/src/sessionClient";
import type { StagedImage } from "../../extension/src/imageStager";

export class MemoryMemento implements MementoPort {
  readonly values = new Map<string, unknown>();

  get<T>(key: string, defaultValue?: T): T | undefined {
    return (this.values.has(key) ? this.values.get(key) : defaultValue) as T | undefined;
  }

  update(key: string, value: unknown): PromiseLike<void> {
    if (value === undefined) this.values.delete(key);
    else this.values.set(key, value);
    return Promise.resolve();
  }
}

export class Renderer implements RendererPort {
  readonly messages: HostToWebview[] = [];

  constructor(readonly id: string) {}

  postMessage(message: HostToWebview): void {
    this.messages.push(message);
  }

  get snapshot(): ConversationSnapshot | undefined {
    const message = [...this.messages].reverse().find((entry) => entry.type === "snapshot");
    return message?.type === "snapshot" ? message.snapshot : undefined;
  }
}

export function engineFeatures(overrides: Partial<EngineFeatures> = {}): EngineFeatures {
  return {
    streaming: false,
    image_attachments: false,
    governed_context: false,
    diff_snapshots: false,
    writer_leasing: false,
    subscription_auth: false,
    controlled_tools: false,
    process_execution: false,
    workflows: false,
    audit_output: false,
    ...overrides,
  };
}

export type CapabilityOverrides = Partial<Omit<EngineCapability, "features">> & { features?: Partial<EngineFeatures> };

export function localCapability(overrides: CapabilityOverrides = {}): EngineCapability {
  const { features, ...rest } = overrides;
  return {
    id: "local_llm",
    label: "Local LLM",
    drivable: true,
    availability: { state: "available" },
    models: [{ id: "qwen", label: "Qwen", reasoning_efforts: [] }],
    default_model: "qwen",
    auth_modes: ["none"],
    permission_modes: ["plan", "ask", "agent", "full"],
    warnings: [],
    features: engineFeatures(features),
    ...rest,
  };
}

export function platformCapability(): EngineCapability {
  const ollamaModels = [{ id: "ollama-a", label: "Ollama A", reasoning_efforts: [] }];
  const genericModels = [{ id: "generic-a", label: "Generic A", reasoning_efforts: [] }];
  return localCapability({
    label: "Local Model", models: ollamaModels, default_model: undefined, default_platform: "ollama",
    platforms: [
      { id: "ollama", label: "Ollama", protocol: "ollama", availability: { state: "available" }, models: ollamaModels },
      { id: "openai_compatible", label: "OpenAI-compatible server", protocol: "openai_compatible", availability: { state: "available" }, models: genericModels },
    ],
  });
}

export function claudeCapability(overrides: CapabilityOverrides = {}): EngineCapability {
  const { features, ...rest } = overrides;
  return {
    id: "claude",
    label: "Claude",
    drivable: true,
    availability: { state: "available" },
    models: [
      { id: "account-model-a", label: "Account A", reasoning_efforts: ["low", "high"] },
      { id: "account-model-b", label: "Account B", reasoning_efforts: ["medium", "max"] },
    ],
    auth_modes: ["subscription"],
    permission_modes: ["plan", "ask", "agent", "full"],
    warnings: [],
    runtime: { kind: "claude-agent-sdk", version: "0.3.207", status: "ready" },
    max_turns: { min: 1, default: 8, max: 32 },
    features: engineFeatures({
      streaming: true,
      image_attachments: true,
      governed_context: true,
      diff_snapshots: true,
      writer_leasing: true,
      subscription_auth: true,
      controlled_tools: true,
      process_execution: true,
      workflows: false,
      audit_output: false,
      ...features,
    }),
    ...rest,
  };
}

/** Model one slow engine row from the daemon's local-first capability response. */
export function discoveringCapability(id: "codex" | "claude"): EngineCapability {
  return localCapability({
    id,
    label: id === "codex" ? "Codex" : "Claude",
    drivable: false,
    availability: { state: "discovering", code: "CAPABILITY_DISCOVERY_PENDING", message: "Capability discovery is running" },
    models: [],
    default_model: undefined,
    auth_modes: id === "claude" ? ["subscription"] : ["none"],
  });
}

export function directTarget(
  id: ProviderTargetCapability["id"],
  engineId: string,
  overrides: Partial<ProviderTargetCapability> = {},
): ProviderTargetCapability {
  return {
    id,
    label: id,
    engine_id: engineId,
    provider_id: engineId === "local_llm" ? id : engineId,
    transport_id: id.replaceAll("_", "-"),
    detected: true,
    availability: { state: "available" },
    observation: { state: "available" },
    drivable: true,
    models: [{ id: "qwen", label: "Qwen", reasoning_efforts: [] }],
    default_model: "qwen",
    ...overrides,
  };
}

/** Return the exact status-OK local-first catalog used by progressive discovery tests. */
export function progressiveCatalog(): CapabilitiesResult {
  return {
    status: "OK",
    engines: [localCapability(), discoveringCapability("codex"), discoveringCapability("claude")],
    workspace_targeting: { available: true, workspace_root: process.cwd() },
  };
}

/** Return one completed catalog that atomically replaces both discovering rows. */
export function completedCatalog(): CapabilitiesResult {
  return {
    status: "OK",
    engines: [localCapability(), localCapability({ id: "codex", label: "Codex" }), claudeCapability()],
    workspace_targeting: { available: true, workspace_root: process.cwd() },
  };
}

/** Scriptable in-memory daemon that records controller calls and emits deterministic pump events. */
export class Backend {
  callbacks: SessionClientCallbacks[] = [];
  clients = 0;
  boundStarts = 0;
  starts: StartRequest[] = [];
  turns: string[] = [];
  turnEnvelopes: TurnEnvelope[] = [];
  streamingSettings: boolean[] = [];
  startResponse: StartResult | undefined;
  startGate: Promise<StartResult> | undefined;
  echoWorkspaceRoot = true;
  turnResponse: Record<string, unknown> = { status: "OK" };
  turnGate: Promise<Record<string, unknown>> | undefined;
  ratingRequests: Array<{ sessionId: string; rating: ThreadRating | null }> = [];
  ratingResponse: Record<string, unknown> | Error = { status: "OK" };
  pruneRequests: string[] = [];
  pruneResponse: Record<string, unknown> | Error = { status: "OK" };
  interrupts: Array<string | null> = [];
  interruptResponse: Record<string, unknown> = { status: "OK" };
  closes = 0;
  resumes: Array<[string, string | null | undefined]> = [];
  approvals: Array<[string, string]> = [];
  approvalRequests: Array<{ correlationId: string; decision: "approve" | "deny"; sessionId?: string; confirmation?: { expected_revision: number; snapshot_set_sha256: string; metadata_confirmed: boolean }; answers?: Record<string, string> }> = [];
  listResponse: Record<string, unknown> = { status: "OK", sessions: [] };
  listResponses = new Map<string, Record<string, unknown>>();
  events = new Map<string, WireEvent[]>();
  eventTerminal = new Map<string, { terminal: boolean; terminalState?: string; turnState?: string }>();
  eventResponses = new Map<string, Record<string, unknown>>();
  eventCalls: Array<{ runId: string; since: number; limit: number | undefined; deltaSince: number | undefined }> = [];
  approveError: Error | undefined;
  closeError: Error | undefined;
  closeResponse: Record<string, unknown> = { status: "OK" };
  controlError: Error | undefined;
  resumeError: Error | undefined;
  capabilitiesResponse: CapabilitiesResult | Error = { status: "OK", engines: [localCapability()], workspace_targeting: { available: true, workspace_root: process.cwd() } };
  capabilityResponses: Array<CapabilitiesResult | Error | Promise<CapabilitiesResult>> = [];
  capabilityRequests: boolean[] = [];
  capabilityForceRequests: boolean[] = [];
  modelIoSupported = false;
  modelIoRows = new Map<string, Array<Record<string, unknown>>>();
  modelIoPayloads = new Map<string, Buffer>();
  modelIoCalls: Array<{ runId: string; afterId?: string; limit: number }> = [];
  modelIoChunkCalls: Array<{ runId: string; modelIoId: string; index: number }> = [];

  factory = (callbacks: SessionClientCallbacks): SessionPort => {
    this.clients += 1;
    this.callbacks.push(callbacks);
    return new FakeSession(this, callbacks);
  };

  /** Deliver one synchronous event batch and a nonterminal turn-state transition to the latest client. */
  emit(events: WireEvent[], turnState = "idle"): void {
    const callbacks = this.callbacks.at(-1);
    assert.ok(callbacks, "Backend.emit called before a session client registered");
    callbacks.onEvents?.(events, events.at(-1)?.sequence_no ?? 0);
    callbacks.onTurnState?.(turnState, false);
  }
}

export class FakeSession implements SessionPort {
  runId: string | null = null;
  session: string | null = null;

  constructor(
    private readonly backend: Backend,
    private readonly callbacks: SessionClientCallbacks,
  ) {}

  capabilities(refresh = false, force = false): Promise<CapabilitiesResult> {
    this.backend.capabilityRequests.push(refresh);
    this.backend.capabilityForceRequests.push(force);
    const response = this.backend.capabilityResponses.shift() ?? this.backend.capabilitiesResponse;
    return response instanceof Error ? Promise.reject(response) : Promise.resolve(response);
  }

  list(args: { controller?: "driven" | "observed" } = {}): Promise<Record<string, unknown>> {
    return Promise.resolve(this.backend.listResponses.get(args.controller ?? "") ?? this.backend.listResponse);
  }

  eventsOnce(agentRunId: string, since = 0, limit?: number, deltaSince?: number): Promise<Record<string, unknown>> {
    this.backend.eventCalls.push({ runId: agentRunId, since, limit, deltaSince });
    const override = this.backend.eventResponses.get(agentRunId);
    if (override) return Promise.resolve(override);
    const events = (this.backend.events.get(agentRunId) ?? [])
      .filter((event) => event.sequence_no > since)
      .slice(0, limit);
    const terminal = this.backend.eventTerminal.get(agentRunId) ?? { terminal: true, terminalState: "success", turnState: "terminal" };
    return Promise.resolve({
      status: "OK",
      agent_run_id: agentRunId,
      events,
      cursor: events.at(-1)?.sequence_no ?? since,
      terminal: terminal.terminal,
      ...(terminal.terminalState ? { terminal_state: terminal.terminalState } : {}),
      turn_state: terminal.turnState ?? (terminal.terminal ? "terminal" : "open"),
    });
  }

  modelIo(agentRunId: string, afterId?: string, limit = 100): Promise<Record<string, unknown>> {
    this.backend.modelIoCalls.push({ runId: agentRunId, ...(afterId ? { afterId } : {}), limit });
    if (!this.backend.modelIoSupported) return Promise.resolve({ status: "DENIED", code: "DENIED_UNKNOWN_OP" });
    const rows = this.backend.modelIoRows.get(agentRunId) ?? [];
    const start = afterId ? Math.max(0, rows.findIndex((row) => row.id === afterId) + 1) : 0;
    const entries = rows.slice(start, start + limit);
    return Promise.resolve({ status: "OK", agent_run_id: agentRunId, entries, after_id: afterId ?? null, next_after_id: entries.at(-1)?.id ?? afterId ?? null });
  }

  modelIoChunk(agentRunId: string, modelIoId: string, index: number): Promise<Record<string, unknown>> {
    this.backend.modelIoChunkCalls.push({ runId: agentRunId, modelIoId, index });
    if (!this.backend.modelIoSupported) return Promise.resolve({ status: "DENIED", code: "DENIED_UNKNOWN_OP" });
    const entry = (this.backend.modelIoRows.get(agentRunId) ?? []).find((row) => row.id === modelIoId);
    const payload = this.backend.modelIoPayloads.get(`${agentRunId}\0${modelIoId}`);
    if (!entry || !payload) return Promise.resolve({ status: "DENIED", code: "DENIED_MODEL_IO_NOT_FOUND" });
    const chunkBytes = 192 * 1024;
    const count = Math.max(1, Math.ceil(payload.byteLength / chunkBytes));
    const data = payload.subarray(index * chunkBytes, Math.min(payload.byteLength, (index + 1) * chunkBytes));
    return Promise.resolve({
      status: "OK", agent_run_id: agentRunId, entry,
      chunk: {
        type: "model_io_chunk", transfer_id: modelIoId, index, count, payload_bytes: payload.byteLength,
        payload_sha256: entry.payload_sha256, data_b64: data.toString("base64"),
      },
    });
  }

  start(request: StartRequest, options: StartOptions = {}) {
    this.backend.starts.push(request);
    if (this.backend.startGate) {
      return this.backend.startGate.then((response) => this.bindStart(response, request, options));
    }
    if (this.backend.startResponse) return Promise.resolve(this.bindStart(this.backend.startResponse, request, options));
    return Promise.resolve(this.bindStart({
      status: "OK",
      session_id: "session-1",
      agent_run_id: "run-1",
      engine: request.engine,
      ...(request.provider_target_id ? { provider_target_id: request.provider_target_id } : {}),
      profile: request.profile,
      profile_hash: "hash-1",
      ...(this.backend.echoWorkspaceRoot ? { workspace_root: request.workspace_root } : {}),
    }, request, options));
  }

  private bindStart(response: StartResult, request: StartRequest, options: StartOptions): StartResult {
    const workspaceBound = response.workspace_root === request.workspace_root || (response.workspace_root === undefined && options.allowMissingWorkspaceEcho === true);
    if (response.status === "OK" && workspaceBound) {
      this.backend.boundStarts += 1;
      this.runId = response.agent_run_id ?? null;
      this.session = response.session_id ?? null;
    }
    return response;
  }

  resume(agentRunId: string, sessionId?: string | null): void {
    this.runId = agentRunId;
    this.session = sessionId ?? null;
    this.backend.resumes.push([agentRunId, sessionId]);
    if (this.backend.resumeError) this.callbacks.onError?.(this.backend.resumeError);
  }

  setStreaming(enabled: boolean): void {
    this.backend.streamingSettings.push(enabled);
  }

  turn(prompt: string, envelope: TurnEnvelope = {}): Promise<Record<string, unknown>> {
    this.backend.turns.push(prompt);
    this.backend.turnEnvelopes.push(structuredClone(envelope));
    if (this.backend.turnGate) return this.backend.turnGate.then((response) => response.status === "OK" ? { agent_run_id: this.runId, ...response } : response);
    return Promise.resolve(this.backend.turnResponse.status === "OK" ? { agent_run_id: this.runId, ...this.backend.turnResponse } : this.backend.turnResponse);
  }

  rating(sessionId: string, rating: ThreadRating | null): Promise<Record<string, unknown>> {
    this.backend.ratingRequests.push({ sessionId, rating });
    return this.backend.ratingResponse instanceof Error ? Promise.reject(this.backend.ratingResponse) : Promise.resolve(this.backend.ratingResponse);
  }

  prune(sessionId: string): Promise<Record<string, unknown>> {
    this.backend.pruneRequests.push(sessionId);
    return this.backend.pruneResponse instanceof Error ? Promise.reject(this.backend.pruneResponse) : Promise.resolve(this.backend.pruneResponse);
  }

  steer(): Promise<Record<string, unknown>> {
    if (this.backend.controlError) return Promise.reject(this.backend.controlError);
    return Promise.resolve({ status: "OK" });
  }

  interrupt(): Promise<Record<string, unknown>> {
    this.backend.interrupts.push(this.runId);
    if (this.backend.controlError) return Promise.reject(this.backend.controlError);
    return Promise.resolve(this.backend.interruptResponse);
  }

  close(): Promise<Record<string, unknown>> {
    this.backend.closes += 1;
    if (this.backend.closeError) return Promise.reject(this.backend.closeError);
    return Promise.resolve(this.backend.closeResponse);
  }

  kill(): Promise<Record<string, unknown>> {
    return Promise.resolve({ status: "OK" });
  }

  approve(
    correlationId: string,
    decision: "approve" | "deny",
    sessionId?: string,
    confirmation?: { expected_revision: number; snapshot_set_sha256: string; metadata_confirmed: boolean },
    answers?: Record<string, string>,
  ): Promise<Record<string, unknown>> {
    this.backend.approvals.push([correlationId, decision]);
    this.backend.approvalRequests.push({ correlationId, decision, ...(sessionId ? { sessionId } : {}), ...(confirmation ? { confirmation } : {}), ...(answers ? { answers } : {}) });
    if (this.backend.approveError) return Promise.reject(this.backend.approveError);
    return Promise.resolve({ status: "OK" });
  }

  dispose(): void {
    void this.callbacks;
  }
}


export function prompts(overrides: Partial<ControllerPrompts> = {}): ControllerPrompts {
  return {
    confirmFull: async () => true,
    confirmNewConversation: async () => true,
    confirmPrune: async () => true,
    ...overrides,
  };
}

export function pruneReceipt(sessionId: string): Record<string, unknown> {
  return {
    status: "OK",
    session_id: sessionId,
    deleted: {
      eval_scores: 0, trace_events: 0, model_io_entries: 2, agent_events: 3, agent_runs: 1,
      user_instructions: 0, goals: 0, approval_requests: 0, agent_sessions: 1,
    },
  };
}

export function historySession(sessionId: string, title: string, state: "idle" | "running" | "terminal" = "idle"): Record<string, unknown> {
  const runId = `${sessionId}-run`;
  const terminal = state === "terminal";
  return {
    session_id: sessionId,
    thread_id: sessionId,
    controller: "driven",
    title,
    latest_run_id: runId,
    latest_run_state: state,
    ...(terminal ? { latest_terminal_state: "success" } : {}),
    resumable: false,
    runs: [{ id: runId, engine: "local_llm", terminal, turn_state: state, ...(terminal ? { terminal_state: "success" } : {}), profile: { model: "qwen", permission_mode: "plan", auth_mode: "none" } }],
  };
}

export async function settleUntil(predicate: () => boolean): Promise<void> {
  for (let attempt = 0; attempt < 100; attempt += 1) {
    if (predicate()) return;
    await new Promise<void>((resolve) => setImmediate(resolve));
  }
  assert.fail("controller effect did not settle");
}

/** Create one manually resolved or rejected request promise for controller race tests. */
export function deferred<T>(): { promise: Promise<T>; resolve(value: T): void; reject(error: Error): void } {
  let resolve!: (value: T) => void;
  let reject!: (error: Error) => void;
  return { promise: new Promise<T>((done, fail) => { resolve = done; reject = fail; }), resolve, reject };
}

export function chat(sequence_no: number, role: "user" | "assistant", text: string, source: "driven" | "observed" = "driven"): WireEvent {
  return {
    sequence_no,
    event_kind: "chat_message",
    marker: "point",
    body: JSON.stringify({ role, text, source }),
  };
}

export function fileContext(id = "ctx-file"): StagedContext {
  return { ref: { id, kind: "file", source_path: "src/app.ts" }, label: "app.ts", bytes: 12, tokensEstimate: 3, absolutePath: "/abs/src/app.ts", modifiedAt: 1_700_000_000_000 };
}

export function stagedImage(id = "image-1"): StagedImage {
  return {
    ref: {
      id, kind: "image", artifact_ref: `sha256:${"b".repeat(64)}`, sha256: "b".repeat(64), bytes: 12,
      media_type: "image/png", name: "capture.png",
    },
    label: "capture.png",
  };
}

export function rootEnvironment(source: "seeded" | "configured-master", workspaceRoot: string, kaizenRoot = process.cwd()): ControllerEnvironment {
  return {
    root: { available: true, source, kaizenRoot, workspaceRoot },
    connection: { state: "connected", changedAt: 1 },
  };
}

/** Records ensureEngine invocations and returns a scriptable result (default: adopt/reachable OK). */
export class EnsureSpy {
  calls = 0;
  result: EnsureEngineResult = { ok: true };
  error: Error | undefined;

  ensure = (): Promise<EnsureEngineResult> => {
    this.calls += 1;
    if (this.error) return Promise.reject(this.error);
    return Promise.resolve(this.result);
  };
}

/** Build a controller with an injected ensureEngine spy in the 6th constructor slot. */
export function guardedController(backend: Backend, ensure: EnsureSpy, memory = new MemoryMemento()): ConversationController {
  return new ConversationController(memory, backend.factory, prompts(), undefined, undefined, ensure.ensure);
}
