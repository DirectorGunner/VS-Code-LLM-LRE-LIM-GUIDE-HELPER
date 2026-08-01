/** Conversation controller Events responsibilities. */

import {
  emptyState,
  reduceEvents,
  scopedCorrelation,
} from "./eventReducer";
import {
  DiffModelError,
  parseNegotiatedDiff,
} from "./diffModel";
import {
  cleanOptional,
  conversationProfile,
  errorBanner,
  errorText,
  metadataArtifacts,
  nonNegativeInteger,
  preferredTerminalState,
  reducedFidelityNotice,
  responseBanner,
  terminalFailureBanner,
  uniqueArtifactMetadata,
} from "./conversationControllerSupport";
import {
  SessionDelta,
  SessionResponseError,
} from "./sessionClient";
import type {
  WireEvent,
} from "./webviewProtocol";
import {
  RUN_CURSORS_KEY,
  activeReplyAttribution,
} from "./conversation-contracts";

import { ConversationControllerSubmission } from "./conversation-submission";

export abstract class ConversationControllerEvents extends ConversationControllerSubmission {

  /** Fold durable events, then apply side effects and broadcast in a fixed order. */
  protected onEvents(events: WireEvent[]): void {
    this.stream.reconcileDurable(events);
    this.captureOmittedMessages(events, this.active?.agentRunId ?? "legacy");
    this.captureDiffApprovals(events, this.active?.agentRunId ?? "legacy");
    for (const event of events) {
      if (event.event_kind !== "profile" || event.marker !== "point" || typeof event.body !== "string") continue;
      try {
        const body = JSON.parse(event.body) as Record<string, unknown>;
        const effective = conversationProfile(body.effective);
        const providerTargetId = cleanOptional(body.provider_target_id);
        if (effective) {
          this.activeProfile = { ...effective };
          if (!this.profileStaged) this.profiles.applyDriven(undefined, effective, providerTargetId ?? this.active?.providerTargetId);
          this.profiles.attest();
          if (this.active) this.active.profileLegacy = false;
        }
        if (this.active) this.modelIo.setRunAttribution(this.active.agentRunId, activeReplyAttribution(this.active.engine, this.activeProfile));
        if (this.active && providerTargetId) this.active.providerTargetId = providerTargetId;
        if (this.active && typeof body.profile_hash === "string") this.active.profileHash = body.profile_hash;
        if (body.resume_fidelity === "transcript_seeded" || body.resume_fidelity === "reduced") {
          this.mergeContinuationNotice(
            { omittedMessages: nonNegativeInteger(body.omitted_message_count) },
            reducedFidelityNotice().message,
          );
        }
        const expiredArtifacts = metadataArtifacts(body.expired_artifacts);
        if (expiredArtifacts.length) this.mergeContinuationNotice({ expiredArtifacts });
      } catch {
        // A malformed profile event does not break transcript replay; the server remains authoritative.
      }
    }
    const defaultRunId = this.active?.agentRunId ?? "legacy";
    const ops = reduceEvents(this.reducer, events, defaultRunId);
    this.workflow.ingest(events, this.active?.sessionId, this.active?.agentRunId);
    if (this.active && ops.some((operation) => operation.kind === "approvalRequest" && operation.approval.audit?.enabled)) {
      this.auditOutput.setEnabled(this.active.sessionId, true);
    }
    if (this.auditOutput.isEnabled(this.active?.sessionId) && ops.some((operation) => operation.kind === "approvalRequest")) this.viewState.navigate("audit");
    const acceptedUser = ops.some(
      (op) => op.kind === "chatMessage" && op.message.role === "user",
    );
    const assistantReply = ops.some(
      (op) => op.kind === "chatMessage" && op.message.role === "assistant",
    );
    if (events.some((event) => event.event_kind === "finalization" && event.code === "ORPHAN_SWEEP_FINALIZED")) {
      // Continuation (owner decision 2026-07-10): a restart-orphaned DRIVEN conversation is a durable
      // asset -- the daemon rehydrates it as a new linked leg on the next turn, so the composer stays
      // usable instead of locking read-only. The daemon's session/list `resumable` verdict is
      // AUTHORITATIVE: when it said false (e.g. a legacy pre-continuation row without a stored
      // snapshot), the event heuristic must not override it.
      if (this.active?.controller === "driven" && this.active.resumable !== false) {
        this.active.resumable = true;
        this.banner = { message: "Daemon restarted — send a message to continue this conversation", code: "DAEMON_RESTART" };
      } else {
        this.banner = { message: "Conversation ended by daemon restart", code: "DAEMON_RESTART" };
      }
    }
    for (const event of events) {
      if (event.event_kind === "approval" && event.marker !== "open" && event.correlation_id) {
        const runId = typeof event.agent_run_id === "string" && event.agent_run_id ? event.agent_run_id : defaultRunId;
        const key = scopedCorrelation(runId, event.correlation_id);
        this.pendingApprovals.delete(key);
        this.diffApprovals.delete(key);
        this.invalidDiffApprovals.delete(key);
      }
    }
    if (acceptedUser && (this.queuedDispatchId !== undefined || this.pendingPrompt)) {
      if (this.queuedDispatchId) {
        this.followUps.acknowledgeDurable(this.queuedDispatchId);
        this.queuedContexts.delete(this.queuedDispatchId);
        this.queuedImages.delete(this.queuedDispatchId);
        this.queuedDispatchId = undefined;
      } else if (this.pendingPrompt) {
        this.contextItems = [];
        this.imageItems = [];
      }
      this.acceptedPromptToken = this.pendingPromptToken;
      this.settledPromptToken = this.pendingPromptToken;
      this.pendingPromptToken = undefined;
      this.pendingPrompt = false;
      this.pendingClientRequestId = undefined;
    }
    if (acceptedUser) {
      this.updateSubmission("running", "Message durably recorded; waiting for model output.", "TURN_RUNNING", {
        sessionId: this.active?.sessionId,
        agentRunId: this.active?.agentRunId,
      });
    }
    if (this.banner?.code === "DAEMON_UNREACHABLE") this.banner = undefined;
    if (this.active && !this.active.readOnly && this.reducer.turnState === "idle" && !this.reducer.terminal) this.active.state = "idle";
    if (this.active && !this.active.readOnly && this.reducer.turnState === "running") this.active.state = "running";
    if (this.active && this.reducer.terminal) {
      this.active.state = "terminal";
      this.active.terminalState = this.reducer.terminalState;
      this.active.readOnly = !this.active.resumable;
      if (!this.banner && this.reducer.terminalState && this.reducer.terminalState !== "success") this.banner = terminalFailureBanner(this.active.engine, this.reducer.terminalState);
      const successful = this.reducer.terminalState === "success";
      this.updateSubmission(
        successful ? "completed" : "failed",
        successful ? "Model reply received and the turn completed." : `Model turn failed: ${this.reducer.terminalState ?? "unknown failure"}.`,
        successful ? "TURN_COMPLETED" : this.reducer.terminalState ?? "TURN_FAILED",
        { sessionId: this.active.sessionId, agentRunId: this.active.agentRunId },
      );
    } else if (assistantReply) {
      this.updateSubmission("running", "Model reply durably recorded; finalizing the turn.", "MODEL_REPLY_RECORDED", {
        sessionId: this.active?.sessionId,
        agentRunId: this.active?.agentRunId,
      });
    }
    if (this.reducer.turnState === "idle" || this.reducer.terminal) this.turnStop.settle();
    const approvalTimedOut = events.some(
      (event) => event.event_kind === "approval" && event.marker === "timed_out",
    );
    const writerConflict = events.some((event) => event.code === "DENIED_WORKSPACE_WRITER_BUSY");
    const abnormalTurn = ops.some(
      (op) => op.kind === "turnDone" && op.terminalState !== "completed",
    );
    const normalTurn = ops.some(
      (op) => op.kind === "turnDone" && op.terminalState === "completed",
    );
    if (approvalTimedOut) this.pauseFollowUps("approval_timeout");
    else if (writerConflict) this.pauseFollowUps("lease_conflict");
    else if (abnormalTurn) this.pauseFollowUps("failure");
    else if (normalTurn && this.active?.state === "terminal") this.pauseFollowUps("failure");
    this.broadcast();
    void this.modelIo.refresh();
    if (normalTurn && this.active?.state !== "terminal" && !approvalTimedOut && !writerConflict && !abnormalTurn) {
      this.drainFollowUpAfterNormalCompletion();
    }
  }

  protected onDeltas(deltas: SessionDelta[], cursor: number, dropped: boolean): void {
    const capability = this.profiles.capability(this.active?.engine);
    if (!this.active || this.active.controller !== "driven" || capability?.features.streaming !== true) return;
    this.stream.apply(deltas, cursor, dropped);
    if (deltas.length > 0) {
      this.updateSubmission("running", "Model response is streaming.", "MODEL_STREAMING", {
        sessionId: this.active.sessionId,
        agentRunId: this.active.agentRunId,
      });
    }
    this.broadcast();
  }

  protected captureDiffApprovals(events: readonly WireEvent[], fallbackRunId: string): void {
    const capability = this.profiles.capability(this.active?.engine ?? this.profiles.selectedEngine());
    if (capability?.features.diff_snapshots !== true) return;
    for (const event of events) {
      if (event.event_kind !== "approval" || event.marker !== "open" || !event.correlation_id) continue;
      const agentRunId = cleanOptional(event.agent_run_id) ?? fallbackRunId;
      const key = scopedCorrelation(agentRunId, event.correlation_id);
      try {
        const diff = parseNegotiatedDiff(event.body);
        if (!diff) continue;
        this.diffApprovals.set(key, {
          agentRunId,
          correlationId: event.correlation_id,
          sequenceNo: event.sequence_no,
          diff,
          corrupt: false,
        });
        this.invalidDiffApprovals.delete(key);
      } catch (error) {
        if (error instanceof DiffModelError) {
          this.diffApprovals.delete(key);
          this.invalidDiffApprovals.set(key, { code: error.code, message: error.message });
          this.banner = { message: error.message, code: error.code };
        }
      }
    }
  }

  protected captureOmittedMessages(events: readonly WireEvent[], fallbackRunId: string): void {
    for (const event of events) {
      if (event.event_kind !== "chat_message" || event.body_omitted !== true) continue;
      const runId = cleanOptional(event.agent_run_id) ?? fallbackRunId;
      const key = `${runId}:${event.sequence_no}`;
      if (this.omittedEventKeys.has(key)) continue;
      this.omittedEventKeys.add(key);
      this.mergeContinuationNotice({ omittedMessages: (this.active?.continuationNotice?.omittedMessages ?? 0) + 1 });
    }
  }

  protected mergeContinuationNotice(
    metadata: {
      omittedMessages?: number;
      runsOmitted?: number;
      expiredArtifacts?: Array<{ kind: string; name?: string; sha256?: string; bytes?: number }>;
    },
    message?: string,
  ): void {
    if (!this.active) return;
    const previous = this.active.continuationNotice;
    const omittedMessages = Math.max(previous?.omittedMessages ?? 0, metadata.omittedMessages ?? 0);
    const runsOmitted = Math.max(previous?.runsOmitted ?? 0, metadata.runsOmitted ?? 0);
    const expiredArtifacts = uniqueArtifactMetadata([
      ...(previous?.expiredArtifacts ?? []),
      ...(metadata.expiredArtifacts ?? []),
    ]);
    this.active.continuationNotice = {
      mode: "reduced",
      message: message ?? previous?.message ?? "Some durable conversation metadata is unavailable; old bytes were not replayed.",
      ...(omittedMessages ? { omittedMessages } : {}),
      ...(runsOmitted ? { runsOmitted } : {}),
      ...(expiredArtifacts.length ? { expiredArtifacts } : {}),
    };
  }

  protected onTurnState(state: string, terminal: boolean): void {
    if (!this.active) return;
    if (this.active.readOnly && this.active.state === "terminal" && !terminal) return;
    if (this.banner?.code === "DAEMON_UNREACHABLE") this.banner = undefined;
    if (terminal) {
      this.stream.clearFailure();
      this.active.state = "terminal";
      this.active.readOnly = !this.active.resumable;
      this.pauseFollowUps("failure");
      this.turnStop.settle();
    } else if (state === "idle") {
      this.active.state = "idle";
      this.turnStop.settle();
      this.updateSubmission("completed", "Model reply received and the turn completed.", "TURN_COMPLETED", {
        sessionId: this.active.sessionId,
        agentRunId: this.active.agentRunId,
      });
    } else if (state === "running") {
      this.active.state = "running";
      this.updateSubmission("running", "Durable model run is active.", "TURN_RUNNING", {
        sessionId: this.active.sessionId,
        agentRunId: this.active.agentRunId,
      });
    }
    this.broadcast();
  }

  protected onTerminal(state: string | undefined): void {
    if (!this.active) return;
    this.active.state = "terminal";
    this.stream.clearFailure();
    this.active.terminalState = preferredTerminalState(this.active.terminalState, state);
    this.active.readOnly = !this.active.resumable;
    this.pendingPrompt = false;
    this.settledPromptToken = this.pendingPromptToken;
    this.pendingPromptToken = undefined;
    this.turnStop.settle();
    const successful = this.active.terminalState === "success";
    this.updateSubmission(
      successful ? "completed" : "failed",
      successful ? "Model reply received and the run completed." : `Model run ended: ${this.active.terminalState ?? "unknown failure"}.`,
      successful ? "RUN_COMPLETED" : this.active.terminalState ?? "RUN_FAILED",
      { sessionId: this.active.sessionId, agentRunId: this.active.agentRunId },
    );
    if (this.followUps.size > 0) this.pauseFollowUps("failure");
    if (this.active.terminalState === "orphaned" && this.banner?.code !== "DAEMON_RESTART") {
      this.banner = { message: "Conversation ended by daemon restart", code: "DAEMON_RESTART" };
    } else if (this.active.terminalState !== "success" && this.banner?.code !== "DAEMON_RESTART" && this.banner?.code !== this.active.terminalState) {
      this.banner = terminalFailureBanner(this.active.engine, this.active.terminalState);
    }
    this.persistActive();
    this.broadcast();
  }

  protected onClientError(error: Error): void {
    this.stream.clearFailure();
    this.workflow.controlLost(this.active?.agentRunId);
    if (!(error instanceof SessionResponseError)) {
      this.pauseFollowUps("uncertain_transport");
      if (this.active) void this.observeActiveRunDirect();
      else {
        this.updateSubmission("unavailable", `Run status unavailable: ${error.message}`, "DIRECT_RUN_READ_UNAVAILABLE");
        this.broadcast();
      }
      return;
    }

    this.pendingPrompt = false;
    this.settledPromptToken = this.pendingPromptToken;
    this.pendingPromptToken = undefined;
    this.pendingApprovals.clear();
    this.diffApprovals.clear();
    this.invalidDiffApprovals.clear();
    this.turnStop.settle();
    this.pauseFollowUps(error.code === "DENIED_WORKSPACE_WRITER_BUSY" ? "lease_conflict" : "failure");
    if (error.code === "DENIED_AGENT_RUN_NOT_DRIVEN" || error.code === "DENIED_AGENT_RUN_REQUIRED") {
      this.replaceClient();
      this.reducer = emptyState();
      this.omittedEventKeys.clear();
      this.stream.reset();
      this.modelIo.reset();
      this.active = null;
      this.activeProfile = null;
      this.applyThreadRatingMetadata({});
      this.profileStaged = false;
      this.resetObservedReplay();
      void this.workspaceState.update(RUN_CURSORS_KEY, undefined);
      this.resetProfileForEngine(this.profiles.selectedEngine());
      this.banner = {
        message: "Saved conversation is no longer available; start a new conversation",
        code: error.code ?? "STALE_PERSISTED_RUN",
      };
    } else {
      if (this.active) {
        this.active.state = "terminal";
        this.active.terminalState = error.code ?? "event-stream-error";
        this.active.readOnly = true;
      }
      this.banner = errorBanner(error, "Conversation event stream stopped");
      this.updateSubmission("failed", `Model run failed: ${error.message}`, error.code ?? "EVENT_STREAM_FAILED", {
        sessionId: this.active?.sessionId,
        agentRunId: this.active?.agentRunId,
      });
    }
    this.broadcast();
  }

  protected async resolveApproval(
    correlationId: string,
    decision: "approve" | "deny",
    agentRunId?: string,
    confirmation?: { expected_revision: number; snapshot_set_sha256: string; metadata_confirmed: boolean },
    answers?: Record<string, string>,
    sourceRevisionId?: string,
  ): Promise<void> {
    if (!this.active || this.active.readOnly || this.active.state === "terminal" || this.lifecyclePending) return;
    const runId = agentRunId || this.active.agentRunId;
    if (runId !== this.active.agentRunId) return;
    const correlationKey = scopedCorrelation(runId, correlationId);
    if (this.pendingApprovals.has(correlationKey)) return;
    if (!(await this.guardEngine())) return; // D21: approval resolution is a mutation — ensure the engine.
    this.pendingApprovals.add(correlationKey);
    this.broadcast();
    try {
      const response = await this.client.approve(correlationId, decision, this.active.sessionId, confirmation, answers, sourceRevisionId);
      if (response.status === "OK") return;
      this.pendingApprovals.delete(correlationKey);
      this.banner = responseBanner(response, "Approval decision failed");
      if (response.code === "DENIED_APPROVAL_TIMEOUT") this.pauseFollowUps("approval_timeout");
      this.broadcast();
    } catch (error) {
      this.pendingApprovals.delete(correlationKey);
      this.banner = errorBanner(error, "Approval decision failed");
      this.pauseFollowUps("uncertain_transport");
      this.broadcast();
    }
  }

  protected async killConversation(): Promise<void> {
    if (!this.active || this.active.readOnly || this.active.state === "terminal" || this.lifecyclePending) return;
    this.pauseFollowUps("kill");
    this.lifecyclePending = true;
    try {
      const response = await this.client.kill();
      if (response.status !== "OK") {
        this.banner = responseBanner(response, "Kill denied");
      } else {
        this.stream.clearFailure();
        this.active.state = "terminal";
        this.active.terminalState = "canceled";
        this.active.readOnly = true;
        this.pendingPrompt = false;
        this.settledPromptToken = this.pendingPromptToken;
        this.pendingPromptToken = undefined;
        this.turnStop.settle();
        this.persistActive();
      }
    } catch (error) {
      this.banner = { message: `Kill failed: ${errorText(error)}`, code: "DAEMON_UNREACHABLE" };
    } finally {
      this.lifecyclePending = false;
    }
    this.broadcast();
  }

  protected async closeConversation(lockHeld = false, hasDraft = false): Promise<boolean> {
    if (!this.active || this.active.readOnly || this.active.state === "terminal") return false;
    if (this.lifecyclePending && !lockHeld) return false;
    if (this.active.state !== "idle") {
      this.denyLocal("Interrupt or kill the active turn before closing", "DENIED_SESSION_NOT_IDLE");
      return false;
    }
    if (!lockHeld && !(await this.confirmEphemeralLoss(hasDraft))) return false;
    if (!lockHeld) this.lifecyclePending = true;
    try {
      const response = await this.client.close();
      if (response.status !== "OK") {
        this.banner = responseBanner(response, "Session close denied");
        this.broadcast();
        return false;
      }
      this.active.state = "terminal";
      this.stream.clearFailure();
      this.active.terminalState = typeof response.terminal_state === "string" ? response.terminal_state : "success";
      this.active.readOnly = true;
      this.pendingPrompt = false;
      this.settledPromptToken = this.pendingPromptToken;
      this.pendingPromptToken = undefined;
      this.turnStop.settle();
      this.followUps.clear();
      this.queuedContexts.clear();
      this.queuedImages.clear();
      this.contextItems = [];
      this.imageItems = [];
      this.queuedDispatchId = undefined;
      this.persistActive();
      this.broadcast();
      return true;
    } catch (error) {
      this.banner = errorBanner(error, "Session close failed");
      this.broadcast();
      return false;
    } finally {
      if (!lockHeld) this.lifecyclePending = false;
    }
  }

  /** Latch one visible Stop across pending start and active turn identity. */
  protected async requestTurnStop(): Promise<void> {
    const cancellable = this.pendingPrompt || (this.active?.state === "running" && !this.active.readOnly);
    if (!cancellable) return;
    this.pauseFollowUps("interrupt");
    this.stream.clearFailure();
    const identityAvailable = !this.identityAckPending && this.active !== null && !this.active.readOnly;
    const shouldInterrupt = this.turnStop.request(identityAvailable);
    this.broadcast();
    if (!shouldInterrupt) return;
    // D21: interrupt is a mutation; reconnect/respawn the engine if a mid-turn keepalive drop happened.
    if (await this.guardEngine()) {
      await this.issueTurnInterrupt();
      return;
    }
    // UIX-014/027: a failed engine ensure dispatched nothing — release the claimed stop (the ensure
    // banner explains why) so a retry can claim a fresh interrupt instead of wedging in "stopping".
    this.turnStop.settle();
    this.broadcast();
  }

  /** Send the sole claimed interrupt and retain stopping until durable idle or terminal proof. */
  protected async issueTurnInterrupt(): Promise<void> {
    try {
      const response = await this.client.interrupt();
      if (response.status !== "OK") {
        if (response.interrupted === true) {
          // UIX-027: the engine set the cancellation flag but could not prove teardown — the interrupt
          // IS delivered. Remain stopping and settle at the durable idle/terminal boundary; a denial
          // banner here would be untruthful.
        } else if (response.code === "DENIED_SESSION_NOT_IDLE" || response.code === "NO_ACTIVE_RUN") {
          // The stop raced turn completion (daemon proves no running turn) or no run is bound (client
          // synthetic): nothing is stopping — resolve the latch truthfully so Stop cannot wedge.
          this.banner = responseBanner(response, "Interrupt denied");
          this.turnStop.settle();
        } else {
          this.banner = responseBanner(response, "Interrupt denied");
        }
      }
    } catch (error) {
      this.turnStop.controlLost();
      this.banner = { message: `interrupt failed: ${errorText(error)}`, code: "DAEMON_UNREACHABLE" };
    }
    this.broadcast();
  }

  /** Rebind a resumed conversation to its daemon-minted leg and reset leg-local state. */
  protected rebindResumedLeg(newRunId: string): void {
    if (!this.active) return;
    this.modelIo.appendRun(newRunId, activeReplyAttribution(this.active.engine, this.activeProfile));
    this.active.agentRunId = newRunId;
    this.active.state = "running";
    this.active.resumable = false;
    this.active.readOnly = false;
    delete this.active.terminalState;
    // The old leg's finalization latched the reducer terminal; the conversation continues live.
    this.reducer.terminal = false;
    this.reducer.terminalState = undefined;
    this.reducer.turnState = "running";
    this.pendingApprovals.clear();
    this.diffApprovals.clear();
    this.invalidDiffApprovals.clear();
    this.stream.reset();
    if (this.banner?.code === "DAEMON_RESTART") this.banner = undefined;
    this.persistActive();
    this.replaceClient();
    this.client.resume(newRunId, this.active.sessionId);
    void this.modelIo.refresh();
  }
}
