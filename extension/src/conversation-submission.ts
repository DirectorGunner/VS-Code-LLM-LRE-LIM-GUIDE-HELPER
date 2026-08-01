/** Conversation controller Submission responsibilities. */

/** ARC-068 refusals that carry the durable identifiers of an effect this request already produced. */
export const RECEIPT_CONFLICT_CODES = ["DENIED_CLIENT_REQUEST_IN_PROGRESS", "DENIED_CLIENT_REQUEST_REPLAYED"];

import {
  randomUUID,
} from "node:crypto";
import {
  reduceEvents,
} from "./eventReducer";
import {
  QueuePauseReason,
  QueuedFollowUp,
} from "./followUpQueue";
import {
  StagedContext,
  validateContextEnvelope,
} from "./contextStager";
import {
  StagedImage,
  validateImageEnvelope,
} from "./imageStager";
import {
  claudeProfileDenial,
  requiredModelDenial,
} from "./capabilityCatalog";
import {
  DaemonUnreachable,
} from "./protocol";
import {
  assertOk,
  cleanOptional,
  cloneContext,
  cloneImage,
  composerEnvelope,
  conversationProfile,
  errorText,
  reducedFidelityNotice,
  responseBanner,
  sanitizedClaudeStartBanner,
  verifyReplayPage,
} from "./conversationControllerSupport";
import {
  ConversationProfile,
  sameWorkspaceRoot,
} from "./sessionClient";
import {
  CAPABILITY_DISCOVERY_PENDING,
  sameProfile,
  activeReplyAttribution,
} from "./conversation-contracts";

import { ConversationControllerCapabilities } from "./conversation-capabilities";

export abstract class ConversationControllerSubmission extends ConversationControllerCapabilities {

  /** Submit a direct or queued prompt; durable user-event folding settles accepted state. */
  protected async submitPrompt(prompt: string, requestToken?: string, queuedItem?: QueuedFollowUp): Promise<void> {
    const text = prompt.trim();
    const token = cleanOptional(requestToken);
    if (!queuedItem && text === "/workflows") {
      this.settledPromptToken = token;
      this.viewState.navigate("workflows");
      this.broadcast();
      await this.commands.refreshWorkflows();
      return;
    }
    const submissionToken = token ?? `host-${++this.promptSequence}`;
    this.setSubmission(submissionToken, "preparing", "Preparing the message for durable submission.", "SUBMISSION_PREPARING");
    this.broadcast();
    const submittedContext = queuedItem
      ? (this.queuedContexts.get(queuedItem.id) ?? []).map(cloneContext)
      : this.contextItems.map(cloneContext);
    const submittedImages = queuedItem
      ? (this.queuedImages.get(queuedItem.id) ?? []).map(cloneImage)
      : this.imageItems.map(cloneImage);
    if (!text) return this.settleRejectedPrompt(submissionToken, "Message not submitted: the prompt is empty.", "DENIED_PROMPT_INVALID");
    if (!queuedItem && (this.pendingPrompt || this.active?.state === "running")) {
      this.enqueueFollowUp(text, submissionToken);
      this.setSubmission(submissionToken, "queued", "Message queued behind the active turn.", "FOLLOW_UP_QUEUED", {
        sessionId: this.active?.sessionId,
        agentRunId: this.active?.agentRunId,
      });
      this.broadcast();
      return;
    }
    if (this.pendingPrompt) {
      if (queuedItem) this.rejectQueuedDispatch(queuedItem.id, "uncertain_transport");
      return this.settleRejectedPrompt(submissionToken, "Message not submitted: another submission is pending.", "DENIED_TURN_IN_PROGRESS");
    }
    if (this.lifecyclePending) {
      if (queuedItem) this.rejectQueuedDispatch(queuedItem.id, "failure");
      this.settleRejectedPrompt(submissionToken, "Message not submitted: a conversation action is in progress.", "DENIED_SESSION_NOT_IDLE");
      return this.denyLocal("A conversation lifecycle action is in progress", "DENIED_SESSION_NOT_IDLE");
    }
    const selectedTarget = this.profiles.selectedProviderTarget();
    if (selectedTarget && !(selectedTarget.drivable && selectedTarget.availability.state === "available") &&
        (selectedTarget.observation.state === "available" || selectedTarget.observation.state === "partial")) {
      if (queuedItem) this.rejectQueuedDispatch(queuedItem.id, "failure");
      this.settleRejectedPrompt(submissionToken, "Message not submitted: the selected Service is observe-only.", "DENIED_PROVIDER_OBSERVE_ONLY");
      return this.denyLocal(
        `Observe mode is armed for ${selectedTarget.label}; prompt in that provider surface`,
        "DENIED_PROVIDER_OBSERVE_ONLY",
      );
    }
    const successorRequired = this.successorRequired();
    if (this.active?.controller === "driven" && this.active.state === "terminal" && !this.active.resumable && !successorRequired) {
      if (queuedItem) this.rejectQueuedDispatch(queuedItem.id, "failure");
      this.settleRejectedPrompt(submissionToken, "Message not submitted: start a new conversation first.", "DENIED_SESSION_TERMINAL");
      return this.denyLocal("Start a new conversation before sending", "DENIED_SESSION_TERMINAL");
    }
    if (this.active?.readOnly && !successorRequired) {
      if (queuedItem) this.rejectQueuedDispatch(queuedItem.id, "failure");
      this.settleRejectedPrompt(submissionToken, "Message not submitted: observed conversations are read-only.", "DENIED_SESSION_READ_ONLY");
      return this.denyLocal("Observed conversations are read-only", "DENIED_SESSION_READ_ONLY");
    }
    if (this.active?.state === "running") {
      if (queuedItem) this.rejectQueuedDispatch(queuedItem.id, "failure");
      this.settleRejectedPrompt(submissionToken, "Message not submitted: a model turn is already running.", "DENIED_TURN_IN_PROGRESS");
      return this.denyLocal("A turn is already running", "DENIED_TURN_IN_PROGRESS");
    }
    try {
      validateContextEnvelope(submittedContext);
      validateImageEnvelope(submittedImages);
      // Send-time fail-closed (UIX-020): dispatch requires the selected capability to EXPLICITLY
      // advertise governed context, even though staging before selection was permissive.
      if (submittedContext.length > 0 && this.profiles.capability()?.features.governed_context !== true) {
        throw Object.assign(new Error("Governed context is unavailable for the selected engine"), {
          code: "DENIED_CONTEXT_UNSUPPORTED",
        });
      }
      if (submittedImages.length > 0 && !this.supportsImages()) {
        throw Object.assign(new Error("Image attachments are unavailable for the selected engine"), {
          code: "DENIED_ATTACHMENT_UNSUPPORTED",
        });
      }
    } catch (error) {
      if (queuedItem) this.rejectQueuedDispatch(queuedItem.id, "failure");
      const code = error && typeof error === "object" && "code" in error && typeof error.code === "string"
        ? error.code
        : "DENIED_CONTEXT_INVALID";
      this.settleRejectedPrompt(submissionToken, `Message not submitted: ${errorText(error)}`, code);
      return this.denyLocal(errorText(error), code);
    }

    // D21: a send/steer/successor is a turn-starting action — ensure (adopt or spawn) the engine first.
    if (!(await this.guardEngine())) {
      if (queuedItem) this.rejectQueuedDispatch(queuedItem.id, "uncertain_transport");
      return this.settleRejectedPrompt(
        submissionToken,
        `Message not submitted: ${this.banner?.message ?? "the Kaizen engine is unavailable."}`,
        this.banner?.code ?? "DAEMON_UNREACHABLE",
      );
    }

    this.pendingPrompt = true;
    this.identityAckPending = true;
    this.pendingPromptToken = submissionToken;
    const clientRequestId = `chat:${randomUUID()}`;
    this.pendingClientRequestId = clientRequestId;
    this.setSubmission(submissionToken, "preparing", "Engine ready; submitting the message for durable recording.", "SUBMISSION_DISPATCHING");
    this.banner = undefined;
    this.broadcast();
    try {
      if (this.active && successorRequired) {
        await this.startConversation(text, submittedContext, submittedImages, {
          sessionId: this.active.sessionId,
          agentRunId: this.active.agentRunId,
        }, clientRequestId);
      } else if (this.active) {
        const response = await this.client.turn(text, {
          ...composerEnvelope(submittedContext, submittedImages),
          client_request_id: clientRequestId,
        });
        if (response.status !== "OK" && RECEIPT_CONFLICT_CODES.includes(cleanOptional(response.code) ?? "")) {
          // ARC-068: this exact request already owns a durable effect. The daemon returned its
          // identifiers precisely so we adopt them instead of resubmitting and producing a second one.
          const recoveredRunId = cleanOptional(response.agent_run_id);
          const recoveredSessionId = cleanOptional(response.session_id);
          if (recoveredRunId && recoveredSessionId) {
            this.identityAckPending = false;
            if (recoveredRunId !== this.active.agentRunId) this.rebindResumedLeg(recoveredRunId);
            this.acknowledgeDurablePrompt(clientRequestId, { ...response, client_request_id: clientRequestId });
            this.updateSubmission("observing", "This message was already recorded; following its durable run.", cleanOptional(response.code) ?? "DURABLE_RECEIPT_ADOPTED", {
              sessionId: recoveredSessionId,
              agentRunId: recoveredRunId,
            });
          } else {
            this.banner = responseBanner(response, "Turn denied");
          }
        } else if (response.status !== "OK") {
          this.banner = responseBanner(response, "Turn denied");
          if (cleanOptional(response.client_request_id) === clientRequestId) {
            this.acknowledgeDurablePrompt(clientRequestId, response);
            const code = cleanOptional(response.code) ?? "TURN_FAILED";
            this.updateSubmission("failed", `The durably accepted model turn failed: ${this.banner.message}`, code, {
              sessionId: this.active.sessionId,
              agentRunId: cleanOptional(response.agent_run_id) ?? this.active.agentRunId,
            });
          }
        } else {
          const acknowledgedRunId = cleanOptional(response.agent_run_id);
          const previousRunId = this.active.agentRunId;
          const acknowledgedSessionId = cleanOptional(response.session_id);
          const sessionMatches = acknowledgedSessionId === this.active.sessionId || (response.session_id === undefined && acknowledgedRunId === previousRunId);
          if (!acknowledgedRunId || !sessionMatches) {
            this.banner = { message: "Turn acknowledgement did not prove the active session/run identity", code: "DENIED_SESSION_IDENTITY_MISMATCH" };
          } else {
            this.identityAckPending = false;
            if (acknowledgedRunId !== previousRunId) {
              // The daemon rehydrated the conversation as a new linked leg; rebind before claiming a deferred Stop.
              this.rebindResumedLeg(acknowledgedRunId);
              if (response.transcript_seeded === true && this.active) this.active.continuationNotice = reducedFidelityNotice();
            }
            const effective = conversationProfile(response.profile);
            if (effective) {
              this.activeProfile = { ...effective };
              if (!this.profileStaged) this.profiles.applyDriven(cleanOptional(response.engine), effective, this.active.providerTargetId);
            }
            if (this.active && this.turnStop.identityAvailable()) await this.issueTurnInterrupt();
            this.acknowledgeDurablePrompt(clientRequestId, response);
          }
        }
      } else {
        await this.startConversation(text, submittedContext, submittedImages, undefined, clientRequestId);
      }
    } catch (error) {
      if (error instanceof DaemonUnreachable && error.requestMayHaveCrossed) {
        const recovered = await this.recoverDurableSubmission(clientRequestId);
        if (!recovered) {
          this.banner = { message: "Durable message acceptance was not observed; the message remains in the composer.", code: "DURABLE_RECEIPT_NOT_OBSERVED" };
        }
      } else if (error instanceof DaemonUnreachable) {
        this.banner = { message: `Message not submitted: ${errorText(error)}`, code: "DAEMON_UNREACHABLE" };
        this.updateSubmission("not-submitted", `Message not submitted: ${errorText(error)}`, "DAEMON_UNREACHABLE");
      } else {
        this.banner = { message: `Submission status unavailable: ${errorText(error)}`, code: "SUBMISSION_STATUS_UNAVAILABLE" };
        this.updateSubmission("unavailable", `Submission status unavailable: ${errorText(error)}. Your message remains in the composer.`, "SUBMISSION_STATUS_UNAVAILABLE");
      }
    } finally {
      this.identityAckPending = false;
      if (!this.active || this.banner) {
        if (this.submission?.state === "preparing") {
          this.updateSubmission(
            "not-submitted",
            `Message not submitted: ${this.banner?.message ?? "the request was refused before durable acceptance."}`,
            this.banner?.code ?? "SUBMISSION_NOT_ACCEPTED",
          );
        }
        this.settledPromptToken = this.pendingPromptToken;
        this.pendingPrompt = false;
        this.pendingPromptToken = undefined;
        this.pendingClientRequestId = undefined;
        if (!this.turnIsRunning()) this.turnStop.settle();
        if (queuedItem) {
          const reason = this.banner?.code === "DENIED_WORKSPACE_WRITER_BUSY" ? "lease_conflict" :
            this.banner?.code === "DAEMON_UNREACHABLE" ? "uncertain_transport" : "failure";
          this.rejectQueuedDispatch(queuedItem.id, reason);
        }
      }
      this.broadcast();
    }
  }

  protected enqueueFollowUp(prompt: string, requestToken?: string): void {
    const result = this.followUps.enqueue(prompt, requestToken);
    if (!result.accepted) {
      this.settledPromptToken = requestToken;
      this.banner = {
        message: result.reason === "full" ? "Follow-up queue is full (10 prompts)" : "Prompt is empty",
        code: result.reason === "full" ? "DENIED_FOLLOW_UP_QUEUE_FULL" : "DENIED_PROMPT_EMPTY",
      };
      this.broadcast();
      return;
    }
    this.queuedPromptToken = requestToken;
    this.settledPromptToken = requestToken;
    this.queuedContexts.set(result.item.id, this.contextItems.map(cloneContext));
    this.queuedImages.set(result.item.id, this.imageItems.map(cloneImage));
    this.contextItems = [];
    this.imageItems = [];
    if (this.banner?.code === "DENIED_FOLLOW_UP_QUEUE_FULL") this.banner = undefined;
    this.broadcast();
  }

  protected drainFollowUpAfterNormalCompletion(): void {
    if (this.pendingPrompt || !this.active || this.active.readOnly || this.active.state !== "idle") return;
    const item = this.followUps.beginDispatchAfterNormalCompletion();
    if (!item) return;
    this.queuedDispatchId = item.id;
    void this.submitPrompt(item.prompt, item.requestToken, item);
  }

  protected rejectQueuedDispatch(itemId: string, reason: QueuePauseReason): void {
    this.followUps.rejectDispatch(itemId);
    this.queuedDispatchId = undefined;
    this.pauseFollowUps(reason);
  }

  protected pauseFollowUps(reason: QueuePauseReason): void {
    this.followUps.pause(reason);
  }

  /** Read current run state outside control-flow narrowing performed around asynchronous calls. */
  protected turnIsRunning(): boolean { return this.active?.state === "running"; }

  protected async startConversation(
    prompt: string,
    context: readonly StagedContext[],
    images: readonly StagedImage[],
    continuation?: { sessionId: string; agentRunId: string },
    clientRequestId?: string,
  ): Promise<void> {
    this.profiles.beginStart();
    const selectedEngine = this.profiles.selectedEngine();
    const selectedProviderTargetId = this.profiles.selectedProviderTargetId();
    const selectedProviderTarget = this.profiles.selectedProviderTarget();
    const selectedProfile = this.profiles.selectedProfile();
    const capability = this.profiles.capability(selectedEngine);
    if (selectedProviderTarget && (!selectedProviderTarget.drivable || selectedProviderTarget.availability.state !== "available")) {
      const observeArmed = selectedProviderTarget.observation.state === "available" || selectedProviderTarget.observation.state === "partial";
      // UIX-035/ARC-012: a cold-hydrated (C9) or discovery-pending target is not a terminal refusal —
      // Send itself revalidates live: the engine is already ensured upstream, so hold the forced
      // capability refresh open and dispatch only when the live catalog proves the target drivable.
      const pendingRevalidation = !observeArmed &&
        (selectedProviderTarget.availability.code === "PROVIDER_RUNTIME_SELECTED" ||
          selectedProviderTarget.availability.code === "CAPABILITY_DISCOVERY_PENDING");
      const revalidated = pendingRevalidation
        ? await this.startProgressiveCapabilityRefresh().then(() => this.profiles.selectedProviderTarget())
        : selectedProviderTarget;
      if (!revalidated || !revalidated.drivable || revalidated.availability.state !== "available") {
        const target = revalidated ?? selectedProviderTarget;
        this.banner = target.observation.state === "available" || target.observation.state === "partial"
          ? { message: `Observe mode is armed for ${target.label}; prompt in that provider surface`, code: "DENIED_PROVIDER_OBSERVE_ONLY" }
          : { message: target.availability.message ?? `${target.label} is unavailable`, code: target.availability.code ?? "DENIED_PROVIDER_TARGET_UNAVAILABLE" };
        return;
      }
    }
    if (!capability || (!selectedProviderTarget && !capability.drivable)) {
      this.banner = {
        message: capability?.id === "claude"
          ? capability.availability.state === "auth_required"
            ? "Claude subscription authentication is required outside Kaizen"
            : "Claude subscription runtime is unavailable"
          : capability?.availability.message || "Selected engine is not drivable",
        code: capability?.availability.code || "DENIED_ENGINE_UNAVAILABLE",
      };
      return;
    }
    const modelDenial = selectedProviderTarget?.provider_default_preflight === true && !selectedProfile.model
      ? undefined
      : requiredModelDenial(capability, selectedProfile, selectedProviderTarget);
    if (modelDenial) {
      this.banner = modelDenial;
      return;
    }
    const claudeDenial = claudeProfileDenial(capability, selectedProfile, selectedProviderTarget);
    if (claudeDenial) {
      this.banner = claudeDenial;
      return;
    }
    let fullOptIn = false;
    if (selectedProfile.permission_mode === "full") {
      fullOptIn = await this.prompts.confirmFull();
      if (!fullOptIn) {
        this.banner = { message: "Full mode requires a fresh confirmation", code: "DENIED_FULL_CONFIRMATION_REQUIRED" };
        return;
      }
    }
    const workspaceBinding = this.startWorkspaceBinding();
    if (!workspaceBinding) return;
    const { max_turns: selectedMaxTurns, ...wireProfile } = selectedProfile;
    const response = await this.client.start({
      engine: selectedEngine,
      ...(clientRequestId ? { client_request_id: clientRequestId } : {}),
      ...(selectedProviderTargetId ? { provider_target_id: selectedProviderTargetId } : {}),
      prompt,
      workspace_root: workspaceBinding.workspaceRoot,
      profile: wireProfile,
      ...(selectedEngine === "claude" && selectedMaxTurns !== undefined
        ? { max_turns: selectedMaxTurns }
        : {}),
      ...(fullOptIn ? { full_opt_in: true } : {}),
      ...(continuation ? { continuation: { session_id: continuation.sessionId, agent_run_id: continuation.agentRunId } } : {}),
      ...composerEnvelope(context, images),
      ...(capability.features.diff_snapshots ? { client_features: { diff_snapshots: true } } : {}),
    }, { allowMissingWorkspaceEcho: workspaceBinding.legacy });
    if (response.status !== "OK" || !response.session_id || !response.agent_run_id) {
      const failedSuccessorRunId = cleanOptional(response.agent_run_id);
      const failedSuccessorSessionId = cleanOptional(response.session_id);
      const failedSuccessorProven = continuation !== undefined
        && failedSuccessorSessionId === continuation.sessionId
        && cleanOptional(response.resumed_from) === continuation.agentRunId
        && failedSuccessorRunId !== undefined
        && failedSuccessorRunId !== continuation.agentRunId;
      if (failedSuccessorProven && continuation && failedSuccessorRunId && failedSuccessorSessionId) {
        const selectionChangedDuringStart = this.profiles.selectedEngine() !== selectedEngine
          || this.profiles.selectedProviderTargetId() !== selectedProviderTargetId
          || !sameProfile(selectedProfile, this.profiles.selectedProfile());
        this.identityAckPending = false;
        this.active = {
          sessionId: failedSuccessorSessionId,
          agentRunId: failedSuccessorRunId,
          engine: cleanOptional(response.engine) ?? selectedEngine,
          ...(cleanOptional(response.provider_target_id) ? { providerTargetId: cleanOptional(response.provider_target_id) } : {}),
          profileHash: cleanOptional(response.profile_hash),
          controller: "driven",
          state: "terminal",
          terminalState: cleanOptional(response.code) ?? "ERROR_SESSION_START",
          readOnly: true,
          resumable: false,
        };
        this.activeProfile = { ...selectedProfile };
        this.profileStaged = selectionChangedDuringStart;
        this.modelIo.appendRun(failedSuccessorRunId, activeReplyAttribution(this.active.engine, this.activeProfile));
        this.reducer.terminal = true;
        this.reducer.terminalState = this.active.terminalState;
        this.reducer.turnState = "idle";
        this.replaceClient();
        this.persistActive();
        this.client.resume(failedSuccessorRunId, failedSuccessorSessionId);
      }
      this.banner = selectedEngine === "claude"
        ? sanitizedClaudeStartBanner(response)
        : responseBanner(response, "Session start denied");
      return;
    }
    if (clientRequestId && response.client_request_id !== undefined && response.client_request_id !== clientRequestId) {
      this.replaceClient();
      if (continuation) this.client.resume(continuation.agentRunId, continuation.sessionId);
      this.banner = { message: "Session start acknowledgement did not match this message receipt", code: "DENIED_CLIENT_REQUEST_ID_MISMATCH" };
      return;
    }
    if (continuation && (response.session_id !== continuation.sessionId || cleanOptional(response.resumed_from) !== continuation.agentRunId)) {
      this.replaceClient();
      this.client.resume(continuation.agentRunId, continuation.sessionId);
      this.banner = { message: "Continuation acknowledgement did not prove the predecessor session/run identity", code: "DENIED_SESSION_IDENTITY_MISMATCH" };
      return;
    }
    if (selectedProviderTargetId && cleanOptional(response.provider_target_id) !== selectedProviderTargetId) {
      this.replaceClient();
      if (continuation) this.client.resume(continuation.agentRunId, continuation.sessionId);
      this.banner = { message: "Session start acknowledgement did not prove the selected provider surface", code: "DENIED_PROVIDER_TARGET_MISMATCH" };
      return;
    }
    const echoedWorkspaceRoot = cleanOptional(response.workspace_root);
    if ((echoedWorkspaceRoot && !sameWorkspaceRoot(echoedWorkspaceRoot, workspaceBinding.workspaceRoot)) || (!echoedWorkspaceRoot && !workspaceBinding.legacy)) {
      this.replaceClient();
      this.banner = echoedWorkspaceRoot
        ? { message: "The connected daemon is bound to a different workspace. Stop it and restart the visible daemon from this workspace.", code: "DENIED_WORKSPACE_BINDING_MISMATCH" }
        : { message: "The connected daemon did not prove workspace targeting. Stop it and restart the visible daemon from this workspace.", code: "DENIED_WORKSPACE_TARGETING_UNSUPPORTED" };
      return;
    }
    const selectionChangedDuringStart = this.profiles.selectedEngine() !== selectedEngine ||
      this.profiles.selectedProviderTargetId() !== selectedProviderTargetId ||
      !sameProfile(selectedProfile, this.profiles.selectedProfile());
    const effectiveProfile: ConversationProfile = response.profile ? {
      ...response.profile,
      ...(selectedMaxTurns !== undefined && response.profile.max_turns === undefined
        ? { max_turns: selectedMaxTurns }
        : {}),
    } : { ...selectedProfile };
    this.identityAckPending = false;
    if (!continuation) this.applyThreadRatingMetadata({});
    this.active = {
      sessionId: response.session_id,
      agentRunId: response.agent_run_id,
      engine: response.engine ?? selectedEngine,
      ...(cleanOptional(response.provider_target_id) ? { providerTargetId: cleanOptional(response.provider_target_id) } : {}),
      profileHash: response.profile_hash,
      controller: "driven",
      state: "running",
      readOnly: false,
    };
    this.activeProfile = { ...effectiveProfile };
    if (continuation) {
      this.modelIo.appendRun(response.agent_run_id, activeReplyAttribution(this.active.engine, this.activeProfile));
      this.reducer.terminal = false;
      this.reducer.terminalState = undefined;
      this.reducer.turnState = "running";
      this.pendingApprovals.clear();
      this.diffApprovals.clear();
      this.invalidDiffApprovals.clear();
      this.stream.reset();
      if (response.transcript_seeded === true) this.active.continuationNotice = reducedFidelityNotice();
    } else {
      const attribution = activeReplyAttribution(this.active.engine, this.activeProfile);
      this.modelIo.setRunOrder([], response.agent_run_id, 0, attribution ? new Map([[response.agent_run_id, attribution]]) : undefined);
    }
    if (!selectionChangedDuringStart) {
      this.profiles.applyEffective(capability, effectiveProfile);
      this.activeProfile = this.profiles.selectedProfile();
    }
    this.profileStaged = selectionChangedDuringStart;
    this.persistActive();
    if (clientRequestId) this.acknowledgeDurablePrompt(clientRequestId, response);
    if (this.turnStop.identityAvailable()) await this.issueTurnInterrupt();
    void this.modelIo.refresh();
  }

  /** Bind every new run to the immutable activation workspace and fail configured/stale daemons closed. */
  protected startWorkspaceBinding(): { workspaceRoot: string; legacy: boolean } | undefined {
    const workspaceRoot = cleanOptional(this.activationRoot.workspaceRoot);
    const kaizenRoot = cleanOptional(this.activationRoot.kaizenRoot);
    if (!this.activationRoot.available || !workspaceRoot) {
      this.banner = { message: "Open a workspace before starting a conversation.", code: "DENIED_WORKSPACE_UNAVAILABLE" };
      return undefined;
    }
    if (!this.workspaceTargeting) {
      if (this.activationRoot.source === "seeded" && kaizenRoot && sameWorkspaceRoot(kaizenRoot, workspaceRoot)) return { workspaceRoot, legacy: true };
      this.banner = { message: "The connected daemon cannot target this configured workspace. Stop it and restart the visible daemon from this workspace.", code: "DENIED_WORKSPACE_TARGETING_UNSUPPORTED" };
      return undefined;
    }
    if (!sameWorkspaceRoot(this.workspaceTargeting.workspace_root, workspaceRoot)) {
      this.banner = { message: "The connected daemon is bound to a different workspace. Stop it and restart the visible daemon from this workspace.", code: "DENIED_WORKSPACE_BINDING_MISMATCH" };
      return undefined;
    }
    return { workspaceRoot, legacy: false };
  }

  /** Backfill one prior leg by cursor, degrading fidelity instead of failing restoration. */
  protected async replayDrivenLeg(runId: string): Promise<void> {
    let cursor = 0;
    try {
      for (let page = 0; page < 1_000; page += 1) {
        const replay = await (this.historyReadClient ?? this.client).eventsOnce(runId, cursor, 500);
        assertOk(replay, `Driven replay failed for ${runId}`);
        const { events, cursor: next } = verifyReplayPage(replay, runId, cursor);
        this.captureOmittedMessages(events, runId);
        reduceEvents(this.reducer, events, runId);
        if (events.length === 0 || next <= cursor) return;
        cursor = next;
      }
      this.mergeContinuationNotice({ omittedMessages: 1 }, "Prior conversation replay exceeded its safety bound.");
    } catch {
      this.mergeContinuationNotice({ omittedMessages: 1 }, "Some prior durable messages could not be replayed.");
    }
  }
}
