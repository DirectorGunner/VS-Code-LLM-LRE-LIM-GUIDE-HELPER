/** Prompt assembly, turn lifecycle, and workflow control. */
import {
  MAX_CONTEXT_BYTES,
  MAX_CONTEXT_TOTAL_BYTES,
  MAX_IMAGE_BYTES,
  ProtocolFailure,
  SDK_VERSION,
  WORKFLOW_TOOL_NAME,
  idValue,
  readReference,
  stringValue,
  workflowLaunching,
  type JsonObject,
  type Query,
  type RequestFrame,
  type SDKUserMessage,
  type UserMessageContent,
} from "./worker-support.js";

import { WorkerInitialization } from "./worker-initialization.js";

export abstract class WorkerTurn extends WorkerInitialization {
  protected async buildMessage(body: JsonObject): Promise<SDKUserMessage> {
    const roots = this.roots!;
    let prompt: string;
    if (typeof body.prompt === "string") {
      if (Buffer.byteLength(body.prompt, "utf8") > 16 * 1024 * 1024) {
        throw new ProtocolFailure("DENIED_WORKER_OVERSIZE", "prompt");
      }
      prompt = body.prompt;
    } else {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "prompt");
    }
    const contextValues = body.contexts ?? [];
    if (!Array.isArray(contextValues) || contextValues.length > 8) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "contexts");
    }
    let contextTotal = 0;
    for (let index = 0; index < contextValues.length; index += 1) {
      const context = stringValue(contextValues[index], `contexts[${index}]`, MAX_CONTEXT_BYTES);
      contextTotal += Buffer.byteLength(context, "utf8");
      if (contextTotal > MAX_CONTEXT_TOTAL_BYTES) throw new ProtocolFailure("DENIED_WORKER_OVERSIZE", "contexts");
      prompt += `\n\n<kaizen_context index="${index + 1}">\n${context}\n</kaizen_context>`;
    }
    const imageValues = body.images ?? body.attachments ?? [];
    if (!Array.isArray(imageValues) || imageValues.length > 4) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "images");
    }
    if (imageValues.length === 0) {
      return { type: "user", message: { role: "user", content: prompt }, parent_tool_use_id: null,
        origin: { kind: "human" } };
    }
    const content: UserMessageContent = [{ type: "text", text: prompt }];
    for (const imageValue of imageValues) {
      const image = await readReference(imageValue, roots, MAX_IMAGE_BYTES, undefined, true);
      content.push({
        type: "image",
        source: { type: "base64", media_type: image.ref.media_type!, data: image.content.toString("base64") },
      });
    }
    return { type: "user", message: { role: "user", content }, parent_tool_use_id: null,
      origin: { kind: "human" } };
  }

  /** Admit one journaled user turn, reset model evidence, emit open state, and enqueue its SDK message. */
  protected async startTurn(request: RequestFrame): Promise<void> {
    this.requireSession(request);
    const turnId = idValue(request.turn_id, "turn_id");
    if (this.activeTurnId) throw new ProtocolFailure("DENIED_PROVIDER_CAPACITY", "turn_id");
    this.assertTurnProfile();
    const bodyKeys = Object.keys(request.body);
    if ((bodyKeys.length !== 1 && bodyKeys.length !== 2)
        || bodyKeys.some((key) => key !== "journal_id" && key !== "relaunch_journal_id")) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "turn.body");
    }
    const message = await this.buildMessage(this.consumeJournalObject(request.body.journal_id));
    let relaunchStaged = false;
    try {
      if (request.body.relaunch_journal_id !== undefined) {
        const relaunchJournalId = idValue(request.body.relaunch_journal_id, "relaunch_journal_id");
        this.workflowRelaunch.stage(
          turnId,
          this.consumeJournalObject(relaunchJournalId),
        );
        this.pendingRelaunchTurn = { turnId, relaunchJournalId, message, released: false };
        relaunchStaged = true;
      }
      this.activeTurnId = turnId;
      this.turnModelEvidence = 0;
      if (relaunchStaged) {
        this.respond(request, true, {
          accepted: true,
          relaunch_ready: true,
          release_required: true,
          relaunch_journal_id: this.pendingRelaunchTurn!.relaunchJournalId,
        });
        return;
      }
      this.event("turn.open", {
        model: this.selectedModel!,
        ...(this.selectedEffort ? { reasoning_effort: this.selectedEffort } : {}),
        max_turns: this.maxTurns!,
      }, turnId);
      this.input.push(message);
      this.respond(request, true, { accepted: true });
    } catch (error) {
      if (relaunchStaged) this.workflowRelaunch.clear();
      if (this.pendingRelaunchTurn?.turnId === turnId) this.pendingRelaunchTurn = undefined;
      if (this.activeTurnId === turnId) this.activeTurnId = undefined;
      throw error;
    }
  }

  /** Release one ready relaunch message exactly once after the host durably accepts its intent. */
  protected releaseTurn(request: RequestFrame): void {
    this.requireSession(request);
    const turnId = idValue(request.turn_id, "turn_id");
    if (!this.activeTurnId || turnId !== this.activeTurnId) {
      throw new ProtocolFailure("DENIED_MODEL_IO_REPLAY_MISMATCH", "turn_id");
    }
    if (Object.keys(request.body).length !== 1) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "turn.release");
    }
    const relaunchJournalId = idValue(request.body.relaunch_journal_id, "relaunch_journal_id");
    const pending = this.pendingRelaunchTurn;
    if (!pending || pending.turnId !== turnId || pending.relaunchJournalId !== relaunchJournalId) {
      throw new ProtocolFailure("DENIED_MODEL_IO_REPLAY_MISMATCH", "relaunch_journal_id");
    }
    if (pending.released) {
      this.respond(request, true, { released: true, idempotent: true, relaunch_journal_id: relaunchJournalId });
      return;
    }
    if (!pending.message) throw new ProtocolFailure("DENIED_MODEL_IO_REPLAY_MISMATCH", "relaunch_message");
    this.event("turn.open", {
      model: this.selectedModel!,
      ...(this.selectedEffort ? { reasoning_effort: this.selectedEffort } : {}),
      max_turns: this.maxTurns!,
    }, turnId);
    this.input.push(pending.message);
    pending.message = undefined;
    pending.released = true;
    this.respond(request, true, { released: true, idempotent: false, relaunch_journal_id: relaunchJournalId });
  }

  /** Add one journaled user message to the active correlated turn only. */
  protected async steer(request: RequestFrame): Promise<void> {
    this.requireSession(request);
    if (!this.activeTurnId || request.turn_id !== this.activeTurnId) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "turn_id");
    }
    if (Object.keys(request.body).length !== 1) throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "turn.body");
    this.input.push(await this.buildMessage(this.consumeJournalObject(request.body.journal_id)));
    this.respond(request, true, { accepted: true });
  }

  /** Interrupt the active correlated SDK turn, then journal and return the control result. */
  protected async interrupt(request: RequestFrame): Promise<void> {
    this.requireSession(request);
    if (!this.queryHandle || !this.activeTurnId || request.turn_id !== this.activeTurnId) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "turn_id");
    }
    const control = this.consumeJournalObject(request.body.journal_id);
    if (control.op !== "turn.interrupt" || control.turn_id !== this.activeTurnId) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "control_request");
    }
    this.workflowRelaunch.interrupt(this.activeTurnId);
    this.pendingRelaunchTurn = undefined;
    await this.queryHandle.interrupt();
    const journalId = await this.commitInbound(
      { op: "turn.interrupt", turn_id: this.activeTurnId, interrupted: true },
      "control_result",
      this.activeTurnId,
      `ctl-${request.id}`,
    );
    this.respond(request, true, { interrupted: true, journal_id: journalId });
  }

  /** Route exact private probe Stop through its single-flight proof path while retaining the post-proof public Stop contract. */
  protected async stopWorkflow(request: RequestFrame): Promise<void> {
    this.requireSession(request);
    if (!this.queryHandle) throw new ProtocolFailure("DENIED_WORKFLOW_CONTROL_LOST", "query");
    const control = this.consumeJournalObject(request.body.journal_id);
    if (control.op === "workflow.probe_stop") {
      await this.stopProbeWorkflow(request, control);
      return;
    }
    if (control.op !== "workflow.stop") throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "control_request");
    const taskId = idValue(control.task_id, "task_id");
    await this.queryHandle.stopTask(taskId);
    const journalId = await this.commitInbound(
      { op: "workflow.stop", task_id: taskId, accepted: true },
      "control_result",
      undefined,
      `ctl-${request.id}`,
    );
    this.respond(request, true, { accepted: true, task_id: taskId, journal_id: journalId });
  }

  /** Call Query.stopTask once for one exact safe probe trace, then mark Stop only after its result journal ACK. */
  protected async stopProbeWorkflow(request: RequestFrame, control: JsonObject): Promise<void> {
    const correlation = this.workflowProbe.validateStop(control);
    let receipt = this.workflowStopReceipt;
    if (!receipt) {
      if (!this.workflowStopInFlight) {
        this.workflowStopInFlight = (async () => {
          try {
            await this.queryHandle!.stopTask(correlation.task_id);
          } catch {
            throw new ProtocolFailure("DENIED_WORKFLOW_CONTROL_LOST", "query.stopTask");
          }
          const journalId = await this.commitInbound(
            { operation: "workflow.probe_stop", ...correlation, accepted: true },
            "control_result",
            undefined,
            `ctl-${request.id}`,
          );
          this.workflowProbe.stop(correlation);
          return { correlation, journalId };
        })();
      }
      const pending = this.workflowStopInFlight;
      try {
        receipt = await pending;
        this.workflowStopReceipt = receipt;
      } finally {
        if (this.workflowStopInFlight === pending) this.workflowStopInFlight = undefined;
      }
    }
    this.respond(request, true, { accepted: true, ...receipt.correlation, journal_id: receipt.journalId });
  }

  /** Commit a live Workflow proof only after real model-mediated launch/task/Stop/terminal/nested evidence. */
  protected async workflowCapabilities(request: RequestFrame): Promise<void> {
    this.requireSession(request);
    if (!this.queryHandle || Object.keys(request.body).length !== 1) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "workflow.capabilities");
    }
    const control = this.consumeJournalObject(request.body.journal_id);
    if (Object.keys(control).length !== 2 || !Object.hasOwn(control, "op")
        || !Object.hasOwn(control, "probe_id") || control.op !== "workflow.probe") {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "control_request");
    }
    const probeId = idValue(control.probe_id, "workflow.probe_id");
    if (!this.workflowReported) {
      throw new ProtocolFailure("DENIED_WORKFLOW_LIVE_PROBE_REQUIRED", "workflow.probe");
    }
    const correlation = this.workflowProbe.proof(probeId);
    const proof = {
      status: "proven",
      sdk_version: SDK_VERSION,
      ...correlation,
      enable_workflows: true,
      workflow_tool_reported: true,
      task_id_mapped: true,
      stop_task_mapped: true,
      terminal_event_seen: true,
      nested_gateway_mediated: true,
      bounded_read_only: true,
      no_unauthorized_effects: true,
    };
    const controlJournalId = await this.commitInbound(
      { operation: "workflow.probe", result: proof },
      "control_result",
      undefined,
      `ctl-${request.id}`,
    );
    this.respond(request, true, { workflow_probe: proof, control_journal_id: controlJournalId });
  }

  /** Emit one launch projection and register an exact private probe candidate at most once per Workflow tool use. */
  protected noteWorkflowLaunch(toolName: string, toolUseId: string, input: JsonObject, phase: string): void {
    if (toolName !== WORKFLOW_TOOL_NAME) return;
    const seen = this.workflowToolUseIds.has(toolUseId);
    this.workflowProbe.launch(toolUseId, input);
    if (this.activeTurnId) this.workflowRelaunch.launched(this.activeTurnId, toolUseId, phase);
    if (seen) return;
    this.workflowToolUseIds.add(toolUseId);
    this.event("workflow.event", workflowLaunching(toolUseId, input), this.activeTurnId);
  }

  /** Attribute one nested permission result to the exact active probe trace; unsafe shapes permanently poison that proof. */
  protected noteNestedWorkflowMediation(agentId: unknown, toolName: string, input: JsonObject, allowed: boolean): void {
    this.workflowProbe.nested(agentId, toolName, input, allowed);
  }
}
