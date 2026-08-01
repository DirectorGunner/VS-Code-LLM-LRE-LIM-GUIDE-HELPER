/** Shared state, journaling, tool mediation, and profile invariants for one worker session. */
import {
  AsyncInput,
  JournalReceiver,
  MCP_TOOL_NAMES,
  PROTOCOL_VERSION,
  ProtocolFailure,
  SDK_TOOL_NAMES,
  TURN_EVENTS,
  WORKFLOW_TOOL_NAME,
  WorkflowProbeTracker,
  WorkflowRelaunchLatch,
  assertDisabledSurface,
  idValue,
  journalChunkBodies,
  objectValue,
  randomUUID,
  sendFrame,
  serializeJournal,
  stringValue,
  validateJournalAck,
  type Effort,
  type JournalBoundary,
  type JsonObject,
  type ModelEntry,
  type ModelIOAck,
  type PendingJournalAck,
  type PendingRelaunchTurn,
  type Query,
  type RequestFrame,
  type SDKUserMessage,
  type ToolCallResult,
  type ToolName,
  type ToolResolution,
  type WorkflowStopReceipt,
} from "./worker-support.js";

export abstract class WorkerBase {
  protected sessionId: string | undefined;
  protected activeTurnId: string | undefined;
  protected queryHandle: Query | undefined;
  protected readonly input = new AsyncInput();
  protected readonly sequences = new Map<string, number>();
  protected readonly pendingTools = new Map<string, { resolve: (value: ToolResolution) => void; reject: (reason: Error) => void }>();
  protected readonly pendingCompactions = new Map<string, { resolve: (value: JsonObject) => void; reject: (reason: Error) => void }>();
  protected readonly hostJournals = new JournalReceiver();
  protected readonly pendingJournalAcks = new Map<string, PendingJournalAck>();
  protected readonly workflowToolUseIds = new Set<string>();
  protected readonly usedToolCallIds = new Set<string>();
  protected readonly settledToolCallIds = new Set<string>();
  protected roots: { workspace: string; runtime: string; cache: string } | undefined;
  protected selectedModel: string | undefined;
  protected selectedEffort: Effort | undefined;
  protected selectedModelEfforts: Effort[] | undefined;
  protected maxTurns: number | undefined;
  protected turnModelEvidence = 0;
  protected workflowReported = false;
  protected readonly workflowProbe = new WorkflowProbeTracker();
  protected readonly workflowRelaunch = new WorkflowRelaunchLatch();
  protected pendingRelaunchTurn: PendingRelaunchTurn | undefined;
  protected workflowStopInFlight: Promise<WorkflowStopReceipt> | undefined;
  protected workflowStopReceipt: WorkflowStopReceipt | undefined;

  /** Create one isolated worker coordinator with a host-request termination callback. */
  constructor(protected readonly terminateRequests: () => void) {}
  protected initMessageResolve: ((value: JsonObject) => void) | undefined;
  protected initMessageReject: ((reason: Error) => void) | undefined;
  protected initMessagePromise: Promise<JsonObject> | undefined;
  protected closing = false;

  /** Serialize and send one complete SDK-visible boundary, then wait for the host's exact committed-row ACK. */
  protected async commitInbound(value: unknown, boundaryKind: JournalBoundary, turnId?: string,
                              sourceEventId = `sdk-${randomUUID()}`): Promise<string> {
    const payload = serializeJournal(value);
    const transferId = `ji-${randomUUID()}`;
    const acknowledgement = new Promise<ModelIOAck>((resolveAck, rejectAck) => {
      const timeout = setTimeout(() => {
        this.pendingJournalAcks.delete(transferId);
        rejectAck(new ProtocolFailure("DENIED_MODEL_IO_ACK_TIMEOUT", "journal.ack"));
      }, 30_000);
      timeout.unref();
      this.pendingJournalAcks.set(transferId, { payload, resolve: resolveAck, reject: rejectAck, timeout });
    });
    for (const body of journalChunkBodies(payload, transferId, boundaryKind, sourceEventId)) {
      this.event("journal.chunk", body as unknown as JsonObject, turnId);
    }
    try {
      await acknowledgement;
    } catch (error) {
      this.fail(error, true);
      throw error;
    }
    return transferId;
  }

  /** Accept one host-to-worker chunk and retain verified bytes only until a consuming SDK operation removes them. */
  protected putJournal(request: RequestFrame): void {
    if (!this.sessionId) this.sessionId = idValue(request.session_id, "session_id");
    else this.requireSession(request);
    const accepted = this.hostJournals.accept(request.body);
    const chunk = objectValue(request.body.chunk, "journal.chunk");
    this.respond(request, true, {
      transfer_id: accepted.transferId,
      index: chunk.index,
      complete: accepted.complete,
    });
  }

  /** Resolve one pending inbound boundary only after validating transfer identity, payload hash/count, and committed state. */
  protected acceptJournalAck(request: RequestFrame): void {
    this.requireSession(request);
    const transferId = stringValue(request.body.transfer_id, "transfer_id", 128);
    const pending = this.pendingJournalAcks.get(transferId);
    if (!pending) throw new ProtocolFailure("DENIED_MODEL_IO_REPLAY_MISMATCH", "transfer_id");
    const ack = validateJournalAck(request.body, transferId, pending.payload);
    clearTimeout(pending.timeout);
    this.pendingJournalAcks.delete(transferId);
    pending.resolve(ack);
    this.respond(request, true, { accepted: true });
  }

  /** Consume one completed host journal as a JSON object and enforce its expected boundary kind before SDK use. */
  protected consumeJournalObject(value: unknown): JsonObject {
    const transferId = stringValue(value, "journal_id", 128);
    const payload = this.hostJournals.consume(transferId);
    let decoded: unknown;
    try {
      decoded = JSON.parse(payload.toString("utf8"));
    } catch {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "journal.payload");
    }
    return objectValue(decoded, "journal.payload");
  }

  /** Consume one journaled control object exactly once and require its sole expected operation. */
  protected consumeControlRequest(value: unknown, expectedOperation: string): void {
    const control = this.consumeJournalObject(value);
    if (Object.keys(control).length !== 1 || control.op !== expectedOperation) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "control_request");
    }
  }

  /** Advance the monotonic sequence scoped to one turn or the session channel. */
  protected sequence(turnId?: string): number {
    const key = turnId ?? "session";
    const next = (this.sequences.get(key) ?? 0) + 1;
    this.sequences.set(key, next);
    return next;
  }

  /** Emit one correlated event after enforcing session/turn lineage and sequence ownership. */
  protected event(event: string, body: JsonObject, turnId?: string): void {
    if (!this.sessionId) throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "session_id");
    if (TURN_EVENTS.has(event) && (!this.activeTurnId || turnId !== this.activeTurnId)) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "turn_id");
    }
    if (event === "initialized" && (turnId !== undefined || this.activeTurnId !== undefined)) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "turn_id");
    }
    if (event === "fatal" && ((this.activeTurnId && turnId !== this.activeTurnId)
        || (!this.activeTurnId && turnId !== undefined))) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "turn_id");
    }
    sendFrame({
      v: PROTOCOL_VERSION,
      type: "event",
      event,
      session_id: this.sessionId ?? "worker",
      ...(turnId ? { turn_id: turnId } : {}),
      seq: this.sequence(turnId),
      body,
    });
  }

  /** Emit one response correlated to the request, selecting body or stable error shape. */
  protected respond(request: RequestFrame, ok: boolean, body: JsonObject): void {
    sendFrame({
      v: PROTOCOL_VERSION,
      type: "response",
      id: request.id,
      ok,
      ...(ok ? { body } : { error: body }),
    });
  }

  /** Reject requests that do not match the initialized worker session exactly. */
  protected requireSession(request: RequestFrame): void {
    if (!this.sessionId || request.session_id !== this.sessionId) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "session_id");
    }
  }

  /** Mediate one MCP tool execution through the host and terminate the worker on callback loss. */
  protected async invokeTool(name: ToolName, input: JsonObject): Promise<ToolCallResult> {
    const turnId = this.activeTurnId;
    if (!turnId) {
      const error = new ProtocolFailure("DENIED_TOOL_UNSUPPORTED", "turn_id");
      this.fail(error, true);
      throw error;
    }
    try {
      const outcome = await this.requestToolResolution(name, input, "execute");
      const text = JSON.stringify(outcome.body);
      return { content: [{ type: "text", text }], ...(outcome.ok ? {} : { isError: true }) };
    } catch (error) {
      this.fail(error, true);
      throw error;
    }
  }

  /** Persist one SDK permission/execution callback before asking the Kaizen host to resolve it. */
  protected async requestToolResolution(name: string, input: JsonObject, phase: string,
                                      suppliedCallId?: string, committedJournalId?: string,
                                      forcedCode?: string): Promise<ToolResolution> {
    const turnId = this.activeTurnId;
    if (!turnId) throw new ProtocolFailure("DENIED_TOOL_UNSUPPORTED", "turn_id");
    let callId = suppliedCallId;
    if (callId !== undefined) callId = idValue(callId, "call_id");
    else {
      do callId = `tool-${randomUUID()}`;
      while (this.usedToolCallIds.has(callId));
    }
    if (this.usedToolCallIds.has(`${callId}:${phase}`)) {
      throw new ProtocolFailure("DENIED_MODEL_IO_REPLAY_MISMATCH", "call_id");
    }
    this.usedToolCallIds.add(`${callId}:${phase}`);
    const journalId = committedJournalId ?? await this.commitInbound(
      { callback: "tool", name, input, call_id: callId },
      "callback_input",
      turnId,
      `cb-${callId}-${phase}`,
    );
    const resolution = new Promise<ToolResolution>((resolveTool, rejectTool) => {
      this.pendingTools.set(callId!, { resolve: resolveTool, reject: rejectTool });
    });
    const callbackBody = { call_id: callId, name, phase, journal_id: journalId,
      ...(forcedCode ? { forced_code: forcedCode } : {}) };
    this.event("tool.open", callbackBody, turnId);
    this.event("tool.invoke", callbackBody, turnId);
    try {
      const outcome = await resolution;
      this.event("tool.close", { call_id: callId, name, phase, ok: outcome.ok }, turnId);
      return outcome;
    } finally {
      this.pendingTools.delete(callId);
      this.settledToolCallIds.delete(callId);
    }
  }

  /** Require at least one SDK account credential source and accept OAuth subscription identity only. */
  protected assertAccount(accountValue: unknown): void {
    const account = objectValue(accountValue, "account");
    const sources = [account.apiKeySource, account.tokenSource].filter((value) => value !== undefined && value !== null);
    if (sources.length === 0) throw new ProtocolFailure("DENIED_AUTH_UNAVAILABLE", "auth_source");
    for (const source of sources) this.assertOAuthSource(source, "auth_source");
  }

  /** Require an exact case-insensitive OAuth source, distinguishing unavailable from wrong-mode auth. */
  protected assertOAuthSource(value: unknown, field: string): void {
    if (value === undefined || value === null || value === "") {
      throw new ProtocolFailure("DENIED_AUTH_UNAVAILABLE", field);
    }
    if (typeof value !== "string" || value.trim().toLowerCase() !== "oauth") {
      throw new ProtocolFailure("DENIED_AUTH_MODE_MISMATCH", field);
    }
  }

  /** Validate the configured model and effort against the normalized catalog and return its effort set. */
  protected assertProfile(models: ModelEntry[]): Effort[] | undefined {
    if (!this.selectedModel) {
      if (this.selectedEffort) throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "profile");
      return undefined;
    }
    const selected = models.find((model) => model.id === this.selectedModel);
    if (!selected) throw new ProtocolFailure("DENIED_MODEL_UNAVAILABLE", "model");
    if (this.selectedEffort && !selected.reasoning_efforts.includes(this.selectedEffort)) {
      throw new ProtocolFailure("DENIED_EFFORT_UNSUPPORTED", "reasoning_effort");
    }
    return [...selected.reasoning_efforts];
  }

  /** Revalidate the selected model/effort state immediately before admitting a turn. */
  protected assertTurnProfile(): void {
    if (!this.selectedModel || this.selectedModelEfforts === undefined) {
      throw new ProtocolFailure("DENIED_MODEL_UNAVAILABLE", "profile");
    }
    if (this.selectedEffort && !this.selectedModelEfforts.includes(this.selectedEffort)) {
      throw new ProtocolFailure("DENIED_EFFORT_UNSUPPORTED", "reasoning_effort");
    }
  }

  /** Verify the SDK init/auth/tool surface and journal the connected MCP status before readiness. */
  protected async assertInitSurface(init: JsonObject, mcpStatusJournalId: unknown): Promise<string> {
    this.assertOAuthSource(init.apiKeySource, "auth_source");
    if (init.tokenSource !== undefined) this.assertOAuthSource(init.tokenSource, "auth_source");
    if (init.permissionMode !== "dontAsk") throw new ProtocolFailure("DENIED_TOOL_UNSUPPORTED", "permission_mode");
    if (this.selectedModel && init.model !== this.selectedModel) {
      throw new ProtocolFailure("DENIED_MODEL_UNAVAILABLE", "effective_profile");
    }
    const tools = Array.isArray(init.tools) ? init.tools : [];
    const toolSet = new Set(tools);
    if (toolSet.size !== tools.length || [...MCP_TOOL_NAMES].some((name) => !toolSet.has(name))
      || tools.some((name) => typeof name !== "string" || !SDK_TOOL_NAMES.has(name))) {
      throw new ProtocolFailure("DENIED_TOOL_UNSUPPORTED", "reported_tools");
    }
    this.workflowReported = toolSet.has(WORKFLOW_TOOL_NAME);
    for (const field of ["agents", "skills", "plugins"] as const) {
      assertDisabledSurface(init[field], `reported_${field}`);
    }
    const servers = Array.isArray(init.mcp_servers) ? init.mcp_servers : [];
    if (servers.length !== 1 || objectValue(servers[0], "mcp_server").name !== "kaizen") {
      throw new ProtocolFailure("DENIED_TOOL_UNSUPPORTED", "reported_mcp_servers");
    }
    if (this.selectedModel && (typeof init.model !== "string" || init.model !== this.selectedModel)) {
      throw new ProtocolFailure("DENIED_MODEL_UNAVAILABLE", "effective_profile");
    }
    this.consumeControlRequest(mcpStatusJournalId, "mcpServerStatus");
    const statuses = await this.queryHandle!.mcpServerStatus();
    const controlJournalId = await this.commitInbound(
      { operation: "mcpServerStatus", result: statuses },
      "control_result",
      undefined,
      `ctl-${randomUUID()}`,
    );
    if (statuses.length !== 1 || statuses[0]?.name !== "kaizen" || statuses[0]?.status !== "connected") {
      throw new ProtocolFailure("DENIED_TOOL_UNSUPPORTED", "mcp_server_status");
    }
    return controlJournalId;
  }

  protected abstract buildMessage(body: JsonObject): Promise<SDKUserMessage>;
  protected abstract consumeMessages(): Promise<void>;
  protected abstract fail(error: unknown, force?: boolean): void;
  protected abstract noteWorkflowLaunch(
    toolName: string,
    toolUseId: string,
    input: JsonObject,
    phase: string,
  ): void;
  protected abstract noteNestedWorkflowMediation(
    agentId: unknown,
    toolName: string,
    input: JsonObject,
    allowed: boolean,
  ): void;
}
