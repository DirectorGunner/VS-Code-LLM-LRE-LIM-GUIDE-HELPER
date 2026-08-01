/** Host result settlement, SDK stream projection, and fail-closed teardown. */
import {
  MAX_DELTA_BYTES,
  ProtocolFailure,
  extractTextDelta,
  idValue,
  integerValue,
  normalizeSdkMessage,
  normalizeTaskEvent,
  objectValue,
  protocolFailure,
  splitUtf8,
  workflowOutputs,
  type JsonObject,
  type RequestFrame,
} from "./worker-support.js";

import { WorkerTurn } from "./worker-turn.js";

export class WorkerResults extends WorkerTurn {
  protected async toolResult(request: RequestFrame): Promise<void> {
    this.requireSession(request);
    if (!this.activeTurnId || request.turn_id !== this.activeTurnId) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "turn_id");
    }
    if (Object.keys(request.body).length !== 1) throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "tool.result");
    const callback = this.consumeJournalObject(request.body.journal_id);
    const callId = idValue(callback.call_id, "call_id");
    const pending = this.pendingTools.get(callId);
    if (!pending || this.settledToolCallIds.has(callId) || typeof callback.ok !== "boolean") {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "call_id");
    }
    this.settledToolCallIds.add(callId);
    try {
      const rawResult = callback.ok
        ? objectValue(callback.result ?? {}, "result")
        : objectValue(callback.error ?? { code: "DENIED_TOOL_UNSUPPORTED" }, "error");
      pending.resolve({ ok: callback.ok, body: rawResult });
      this.respond(request, true, { accepted: true });
    } catch (error) {
      const failure = protocolFailure(error, "DENIED_WORKER_PROTOCOL", "tool.result");
      pending.reject(failure);
      throw failure;
    }
  }

  /** Resolve one pending compaction callback from an empty success or stable denial object. */
  protected compactionResult(request: RequestFrame): void {
    this.requireSession(request);
    if (!this.activeTurnId || request.turn_id !== this.activeTurnId || Object.keys(request.body).length !== 2) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "compaction.result");
    }
    const callId = idValue(request.body.call_id, "call_id");
    const pending = this.pendingCompactions.get(callId);
    if (!pending) throw new ProtocolFailure("DENIED_MODEL_IO_REPLAY_MISMATCH", "call_id");
    const callbackOutput = this.consumeJournalObject(request.body.journal_id);
    const keys = Object.keys(callbackOutput);
    const denial = keys.length === 2 && keys.includes("continue") && keys.includes("stopReason")
      && callbackOutput.continue === false && typeof callbackOutput.stopReason === "string"
      && callbackOutput.stopReason.startsWith("DENIED_");
    if (keys.length !== 0 && !denial) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "compaction.callback_output");
    }
    pending.resolve(callbackOutput);
    this.pendingCompactions.delete(callId);
    this.respond(request, true, { accepted: true });
  }

  /** Close the validated session, reject pending work, journal closure, and acknowledge the host. */
  protected async close(request: RequestFrame): Promise<void> {
    this.requireSession(request);
    if (Object.keys(request.body).length !== 1) throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "session.close");
    const control = this.consumeJournalObject(request.body.journal_id);
    if (control.op !== "session.close") throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "control_request");
    this.closing = true;
    this.workflowRelaunch.clear();
    this.pendingRelaunchTurn = undefined;
    this.input.close();
    for (const pending of this.pendingTools.values()) pending.reject(new ProtocolFailure("WORKER_DIED", "session_close"));
    this.pendingTools.clear();
    for (const pending of this.pendingCompactions.values()) pending.reject(new ProtocolFailure("WORKER_DIED", "session_close"));
    this.pendingCompactions.clear();
    for (const pending of this.pendingJournalAcks.values()) {
      clearTimeout(pending.timeout);
      pending.reject(new ProtocolFailure("WORKER_DIED", "session_close"));
    }
    this.pendingJournalAcks.clear();
    this.queryHandle?.close();
    const journalId = await this.commitInbound(
      { op: "session.close", closed: true },
      "control_result",
      undefined,
      `ctl-${request.id}`,
    );
    this.respond(request, true, { closed: true, journal_id: journalId });
  }

  /** Dispatch one validated request to its closed operation set and normalize all failures into responses. */
  async handle(request: RequestFrame): Promise<void> {
    try {
      if (request.op === "initialize") await this.initialize(request);
      else if (request.op === "capability.probe") await this.probeCapability(request);
      else if (request.op === "turn.start") await this.startTurn(request);
      else if (request.op === "turn.release") this.releaseTurn(request);
      else if (request.op === "turn.steer") await this.steer(request);
      else if (request.op === "turn.interrupt") await this.interrupt(request);
      else if (request.op === "tool.result") await this.toolResult(request);
      else if (request.op === "compaction.result") this.compactionResult(request);
      else if (request.op === "journal.put") this.putJournal(request);
      else if (request.op === "journal.ack") this.acceptJournalAck(request);
      else if (request.op === "workflow.stop") await this.stopWorkflow(request);
      else if (request.op === "workflow.capabilities") await this.workflowCapabilities(request);
      else if (request.op === "session.close") await this.close(request);
      else throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "op");
    } catch (error) {
      const failure = protocolFailure(error, "DENIED_SDK_UNAVAILABLE", "operation");
      this.respond(request, false, { code: failure.code, field: failure.field });
      if (request.op === "initialize") this.fail(failure);
    }
  }

  /** Project one already-committed terminal SDK result without creating a textual result reference file. */
  protected async emitResult(message: JsonObject, journalId: string): Promise<void> {
    const turnId = this.activeTurnId;
    if (!turnId) throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "unexpected_result");
    if (message.modelUsage !== undefined) this.attestModelUsage(message.modelUsage, "modelUsage");
    if (message.model_usage !== undefined) this.attestModelUsage(message.model_usage, "model_usage");
    if (this.turnModelEvidence < 1) throw new ProtocolFailure("DENIED_MODEL_UNAVAILABLE", "effective_model");
    const subtype = typeof message.subtype === "string" ? message.subtype : "error_during_execution";
    const numTurns = integerValue(
      message.num_turns ?? 0,
      "num_turns",
      0,
      this.maxTurns!,
      "MODEL_CALL_BUDGET_EXHAUSTED",
    );
    const budgetExhausted = subtype === "error_max_turns";
    const relaunchCode = this.workflowRelaunch.finish(turnId);
    const terminalCode = budgetExhausted ? "MODEL_CALL_BUDGET_EXHAUSTED" : relaunchCode;
    const body: JsonObject = {
      ok: subtype === "success" && message.is_error !== true && terminalCode === undefined,
      subtype,
      num_turns: numTurns,
      stop_reason: typeof message.stop_reason === "string" ? message.stop_reason : null,
      terminal_reason: typeof message.terminal_reason === "string" ? message.terminal_reason : null,
      model: this.selectedModel!,
      journal_id: journalId,
      ...(terminalCode ? { code: terminalCode, fatal: budgetExhausted } : {}),
    };
    for (const pending of this.pendingTools.values()) {
      pending.reject(new ProtocolFailure("DENIED_WORKER_PROTOCOL", "terminal_result_with_pending_tool"));
    }
    this.pendingTools.clear();
    this.event("turn.result", body, turnId);
    this.sequences.delete(turnId);
    this.usedToolCallIds.clear();
    this.settledToolCallIds.clear();
    this.pendingRelaunchTurn = undefined;
    this.activeTurnId = undefined;
  }

  /** Require provider-reported model identity to equal the selected model and count evidence. */
  protected attestModel(value: unknown, field: string): void {
    if (typeof value !== "string" || value !== this.selectedModel) {
      throw new ProtocolFailure("DENIED_MODEL_UNAVAILABLE", field);
    }
    this.turnModelEvidence += 1;
  }

  /** Validate each usage record's model identity and count turn-level model evidence. */
  protected attestModelUsage(value: unknown, field: string): void {
    const usage = objectValue(value, field);
    const models = Object.keys(usage);
    if (models.length < 1) throw new ProtocolFailure("DENIED_MODEL_UNAVAILABLE", field);
    for (const model of models) this.attestModel(model, field);
  }

  /** Commit every SDK message before projecting bounded protocol events and fail closed when the stream ends unexpectedly. */
  protected async consumeMessages(): Promise<void> {
    for await (const sdkMessage of this.queryHandle!) {
      const normalized = normalizeSdkMessage(sdkMessage);
      const message = normalized.message;
      const turnId = this.activeTurnId;
      const journalId = await this.commitInbound(message, "sdk_message", turnId, normalized.sourceId);
      this.event("sdk.message", {
        journal_id: journalId,
        sdk_type: normalized.sdkType,
        ...(normalized.sdkSubtype ? { sdk_subtype: normalized.sdkSubtype } : {}),
        retain: message.type === "result",
      }, turnId);
      if (message.type === "system" && message.subtype === "init") {
        const init = message as unknown as JsonObject;
        this.initMessageResolve?.(init);
        this.initMessageResolve = undefined;
        this.initMessageReject = undefined;
        continue;
      }
      if (message.type === "assistant") {
        if (!this.activeTurnId) throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "unexpected_assistant");
        const assistant = objectValue(message.message, "assistant.message");
        this.attestModel(assistant.model, "assistant.model");
        if (message.error && this.activeTurnId) this.event("status", { status: String(message.error) }, this.activeTurnId);
        continue;
      }
      const outputs = workflowOutputs(message, this.workflowToolUseIds);
      if (outputs.length > 0) {
        for (const output of outputs) {
          if (typeof output.task_id === "string" && typeof output.tool_use_id === "string") {
            try {
              this.workflowProbe.bind(output.tool_use_id, output.task_id);
            } catch (error) {
              throw protocolFailure(error, "DENIED_WORKER_PROTOCOL", "workflow.task_id");
            }
          }
          this.event("workflow.event", { ...output, source_journal_id: journalId } as JsonObject, turnId);
        }
        continue;
      }
      const taskEvent = normalizeTaskEvent(message);
      if (taskEvent) {
        const taskId = typeof taskEvent.task_id === "string" ? taskEvent.task_id : undefined;
        if (taskId && taskEvent.kind === "task_started") this.workflowProbe.start(taskId, taskEvent.tool_use_id, taskEvent.task_type);
        if (taskId && taskEvent.kind === "task_notification") this.workflowProbe.terminal(taskId);
        if (taskId && taskEvent.kind === "task_updated") {
          const patch = objectValue(taskEvent.patch, "task_updated.patch");
          if (new Set(["completed", "failed", "killed", "stopped"]).has(String(patch.status))) {
            this.workflowProbe.terminal(taskId);
          }
        }
        this.event("workflow.event", { ...taskEvent, source_journal_id: journalId } as JsonObject);
        continue;
      }
      const delta = extractTextDelta(message);
      if (delta && this.activeTurnId) {
        for (const text of splitUtf8(delta, MAX_DELTA_BYTES)) this.event("delta", { text }, this.activeTurnId);
        continue;
      }
      if (message.type === "rate_limit_event" && this.activeTurnId) {
        this.event("rate_limit", { status: "rate_limited" }, this.activeTurnId);
        continue;
      }
      if (message.type === "system" && message.subtype === "informational" && this.activeTurnId) {
        this.event("status", { status: "provider_notice", level: message.level ?? "info" }, this.activeTurnId);
        continue;
      }
      if (message.type === "result") await this.emitResult(message as unknown as JsonObject, journalId);
    }
    if (!this.closing) throw new ProtocolFailure("WORKER_DIED", "provider_stream");
  }

  /** Transition once to fatal closure, reject pending state, stop I/O, and preserve a nonzero process exit. */
  fail(error: unknown, force = false): void {
    if (this.closing && !force) return;
    this.closing = true;
    this.workflowRelaunch.clear();
    this.pendingRelaunchTurn = undefined;
    const failure = protocolFailure(error, "WORKER_DIED", "worker");
    this.initMessageReject?.(failure);
    try {
      this.event("fatal", { code: failure.code, field: failure.field }, this.activeTurnId);
    } catch {
      // The host will independently classify a corrupt or closed stdout channel as fatal.
    }
    this.input.close();
    for (const pending of this.pendingTools.values()) pending.reject(failure);
    this.pendingTools.clear();
    for (const pending of this.pendingCompactions.values()) pending.reject(failure);
    this.pendingCompactions.clear();
    for (const pending of this.pendingJournalAcks.values()) {
      clearTimeout(pending.timeout);
      pending.reject(failure);
    }
    this.pendingJournalAcks.clear();
    this.queryHandle?.close();
    process.exitCode = 1;
    try {
      this.terminateRequests();
    } catch {
      // The nonzero exit code and closed provider/input state remain authoritative.
    }
  }
}
