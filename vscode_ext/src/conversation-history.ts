/** Conversation controller History responsibilities. */

import {
  emptyState,
  reduceEvents,
} from "./eventReducer";
import {
  UI_TEXT,
} from "./uiText";
import {
  assertOk,
  cleanOptional,
  conversationEntry,
  errorBanner,
  errorText,
  CatchUpRecord,
  catchUpConversation,
  catchUpRecords,
  ReplayStatus,
  responseBanner,
  verifyReplayPage,
} from "./conversationControllerSupport";
import {
  SessionResponseError,
} from "./sessionClient";
import type {
  ThreadRating,
} from "./webviewProtocol";
import {
  RUN_CURSORS_KEY,
  CAPABILITY_DISCOVERY_PENDING,
  CapabilityLoadState,
  activeReplyAttribution,
  durableRequestReceipt,
  threadRatingMetadata,
} from "./conversation-contracts";

import { ConversationControllerEvents } from "./conversation-events";

export abstract class ConversationControllerHistory extends ConversationControllerEvents {

  async openHistoryConversation(
    sessionId: string,
    agentRunId: string,
    controller: "kaizen_controlled" | "externally_controlled",
  ): Promise<void> {
    if (controller === "externally_controlled") await this.openCatchUp(sessionId, false);
    else await this.selectConversation(sessionId, agentRunId, false);
    this.viewState.navigate("chat");
    this.broadcast();
  }

  protected async refreshCatchUpNow(): Promise<void> {
    let capabilityState: CapabilityLoadState = "complete";
    try {
      const response = this.sessionIndex?.current() ?? await this.client.list({ controller: "externally_controlled", limit: 100 });
      assertOk(response, "Observed session refresh failed");
      this.historyStore.updateLegacy(response);
      if (this.active) {
        const rating = threadRatingMetadata(response, this.active.sessionId);
        if (rating !== null && rating !== undefined) this.applyThreadRatingMetadata(rating);
      }
      // Auto-recover: the daemon just answered, so if capability discovery
      // previously failed (empty selectors / DAEMON_UNREACHABLE banner), reload it now, so the chat
      // heals itself on the poll after the daemon starts, no manual Refresh needed.
      // Stuck-discovery self-heal: also reload while the catalog is still discovering
      // (CAPABILITY_DISCOVERY_PENDING banner or any descriptor availability.state === "discovering"), so
      // a placeholder that never resolved keeps re-polling until the selected engine's models land.
      // refresh:false self-heals the local_llm lane synchronously daemon-side.
      const stillDiscovering = this.banner?.code === CAPABILITY_DISCOVERY_PENDING || this.profiles.discovering();
      if (this.profiles.capabilities().length === 0 || this.banner?.code === "DAEMON_UNREACHABLE" || stillDiscovering) {
        if (!stillDiscovering) this.banner = undefined;
        capabilityState = await this.loadCapabilities(false);
      }
      // Restoration healing: a reattach that raced the daemon boot rendered default/wrong
      // labels and guessed resumability, so re-load the authoritative metadata now that the daemon answers.
      if (this.restorationDegraded && this.active?.controller === "kaizen_controlled") {
        const healed = await this.loadDrivenMetadata(this.active.sessionId, this.active.agentRunId);
        if (healed !== null && healed !== undefined) {
          this.restorationDegraded = false;
          this.applyDrivenMetadata(healed);
        }
      }
      this.catchUp = catchUpRecords(response);
      // Continue-previous dropdown: every driven conversation is offered for
      // continuation, newest first; the daemon's turn path decides fidelity (full vendor resume or
      // transcript-seeded).
      try {
        const drivenList = this.sessionIndex?.current() ?? await this.client.list({ controller: "kaizen_controlled", limit: 20 });
        if (drivenList.status === "OK" && Array.isArray(drivenList.sessions)) {
          this.drivenConversations = (drivenList.sessions as Array<Record<string, unknown>>)
            .map(conversationEntry)
            .filter((entry): entry is { sessionId: string; agentRunId: string; label: string } => entry !== null);
        }
      } catch {
        // The dropdown is a convenience surface; a failed refresh keeps the last known list.
      }
      if (this.active?.controller === "externally_controlled") {
        const record = this.catchUp.get(this.active.sessionId);
        if (!record) {
          this.active.state = "terminal";
          this.active.readOnly = true;
          this.active.terminalState = "unavailable";
          this.banner = { message: "Observed conversation is no longer available", code: "OBSERVED_SESSION_UNAVAILABLE" };
        } else {
          await this.syncCatchUpRecord(record);
        }
      }
    } catch (error) {
      this.banner = errorBanner(error, "Observed session refresh failed");
    }
    this.broadcast();
    if (capabilityState === "pending") void this.startProgressiveCapabilityRefresh();
  }

  protected async newConversation(hasDraft = false): Promise<void> {
    if (this.lifecyclePending) return;
    if (this.pendingPrompt) {
      this.denyLocal("New Conversation is disabled while a prompt is pending", "DENIED_TURN_IN_PROGRESS");
      return;
    }
    if (this.active?.state === "running" && !this.active.readOnly) {
      this.denyLocal("New Conversation is disabled while a turn is running", "DENIED_TURN_IN_PROGRESS");
      return;
    }
    if (!(await this.confirmEphemeralLoss(hasDraft))) return;
    this.lifecyclePending = true;
    try {
      if (this.active && this.active.state !== "terminal" && !this.active.readOnly) {
        if (!(await this.prompts.confirmNewConversation())) return;
        if (!(await this.closeConversation(true))) return;
      }
      this.replaceClient();
      this.reducer = emptyState();
      this.omittedEventKeys.clear();
      this.stream.reset();
      this.modelIo.reset();
      this.pendingApprovals.clear();
      this.diffApprovals.clear();
      this.invalidDiffApprovals.clear();
      this.active = null;
      this.activeProfile = null;
      this.applyThreadRatingMetadata({});
      this.profileStaged = false;
      this.pendingPrompt = false;
      this.pendingPromptToken = undefined;
      this.turnStop.settle();
      this.acceptedPromptToken = undefined;
      this.queuedPromptToken = undefined;
      this.settledPromptToken = undefined;
      this.followUps.clear();
      this.queuedContexts.clear();
      this.queuedImages.clear();
      this.contextItems = [];
      this.imageItems = [];
      this.queuedDispatchId = undefined;
      this.banner = undefined;
      this.resetCatchUpReplay();
      void this.workspaceState.update(RUN_CURSORS_KEY, undefined);
    } finally {
      this.lifecyclePending = false;
    }
    this.resetProfileForEngine(this.profiles.selectedEngine());
    this.broadcast();
  }

  protected async openCatchUp(sessionId: string, hasDraft = false): Promise<void> {
    if (this.lifecyclePending) return;
    if (this.pendingPrompt) {
      this.denyLocal("Wait for the pending prompt before opening an observed conversation", "DENIED_TURN_IN_PROGRESS");
      return;
    }
    await this.refreshCatchUp();
    const record = this.catchUp.get(sessionId);
    if (!record) return;
    if (this.active?.state === "running" && !this.active.readOnly) {
      this.denyLocal("Interrupt or kill the active turn before opening an observed conversation", "DENIED_TURN_IN_PROGRESS");
      return;
    }
    if (!(await this.confirmEphemeralLoss(hasDraft))) return;
    this.lifecyclePending = true;
    try {
      if (this.active && this.active.controller === "kaizen_controlled" && this.active.state !== "terminal") {
        if (!(await this.prompts.confirmNewConversation())) return;
        if (!(await this.closeConversation(true))) return;
      }
      this.replaceClient();
      this.reducer = emptyState();
      this.omittedEventKeys.clear();
      this.stream.reset();
      this.modelIo.reset();
      this.pendingApprovals.clear();
      this.diffApprovals.clear();
      this.invalidDiffApprovals.clear();
      this.pendingPrompt = false;
      this.pendingPromptToken = undefined;
      this.turnStop.settle();
      this.acceptedPromptToken = undefined;
      this.queuedPromptToken = undefined;
      this.settledPromptToken = undefined;
      this.followUps.clear();
      this.queuedContexts.clear();
      this.queuedImages.clear();
      this.contextItems = [];
      this.imageItems = [];
      this.queuedDispatchId = undefined;
      this.resetCatchUpReplay();
      this.active = catchUpConversation(record);
      this.activeProfile = null;
      this.applyThreadRatingMetadata({});
      this.profileStaged = false;
      void this.workspaceState.update(RUN_CURSORS_KEY, undefined);
    } finally {
      this.lifecyclePending = false;
    }
    await this.refreshCatchUp();
    this.broadcast();
  }

  protected async syncCatchUpRecord(record: CatchUpRecord): Promise<void> {
    const runIds = record.runs.map((run) => run.id);
    const prefixStable = this.catchUpReplayRunIds.every((id, index) => runIds[index] === id);
    if (!prefixStable) {
      this.reducer = emptyState();
      this.diffApprovals.clear();
      this.invalidDiffApprovals.clear();
      this.resetCatchUpReplay();
    }
    let latestStatus: ReplayStatus | undefined;
    for (const run of record.runs) {
      const status = await this.replayCatchUpRun(run.id);
      if (run.id === runIds.at(-1)) latestStatus = status;
      if (!this.catchUpReplayRunIds.includes(run.id)) this.catchUpReplayRunIds.push(run.id);
    }
    if (!this.active || this.active.controller !== "externally_controlled" || this.active.sessionId !== record.sessionId) return;
    if (record.runsOmitted) this.mergeContinuationNotice({ runsOmitted: record.runsOmitted });
    const latest = record.runs.at(-1);
    const terminal = latestStatus?.terminal ?? latest?.terminal ?? true;
    this.active.agentRunId = latest?.id ?? "";
    this.active.engine = record.engine;
    this.active.state = terminal ? "terminal" : "running";
    this.active.terminalState = terminal ? latestStatus?.terminalState ?? latest?.terminalState : undefined;
    this.active.readOnly = true;
  }

  protected async replayCatchUpRun(runId: string): Promise<ReplayStatus> {
    let cursor = this.catchUpCursors.get(runId) ?? 0;
    let status: ReplayStatus = { cursor };
    for (let page = 0; page < 1_000; page += 1) {
      const response = await (this.historyReadClient ?? this.client).eventsOnce(runId, cursor, 1_000);
      assertOk(response, `Observed replay failed for ${runId}`);
      const { events, cursor: next } = verifyReplayPage(response, runId, cursor);
      reduceEvents(this.reducer, events, runId);
      status = {
        cursor: next,
        ...(typeof response.terminal === "boolean" ? { terminal: response.terminal } : {}),
        ...(typeof response.terminal_state === "string" ? { terminalState: response.terminal_state } : {}),
        ...(typeof response.turn_state === "string" ? { turnState: response.turn_state } : {}),
      };
      this.catchUpCursors.set(runId, next);
      if (events.length === 0 || next <= cursor) return status;
      cursor = next;
    }
    throw new SessionResponseError({
      status: "ERROR",
      code: "ERROR_REPLAY_PAGE_BOUND",
      message: `Observed replay exceeded the page bound for ${runId}`,
    });
  }

  /** Mutate one bound thread, then render only a fresh daemon list projection. */
  protected async updateThreadRating(rating: ThreadRating | null): Promise<void> {
    const sessionId = this.active?.sessionId;
    if (!sessionId) {
      this.denyLocal("Open a durable conversation before rating it", "DENIED_SESSION_REQUIRED");
      return;
    }
    if (!(await this.guardEngine())) return; // Rating is a loopback-only mutation, so ensure the engine.
    try {
      const response = await this.client.rating(sessionId, rating);
      if (response.status !== "OK") {
        this.banner = responseBanner(response, "Thread rating denied");
        this.broadcast();
        return;
      }
      const listed = await this.client.list({ limit: 1_000 });
      assertOk(listed, "Thread rating refresh failed");
      const metadata = threadRatingMetadata(listed, sessionId);
      if (metadata === null) {
        this.banner = { message: "Thread rating refresh did not return the bound session", code: "DENIED_SESSION_IDENTITY_MISMATCH" };
        this.broadcast();
        return;
      }
      if (metadata === undefined) {
        this.banner = { message: "Thread rating refresh returned malformed rating authority", code: "DENIED_SESSION_RATING_AUTHORITY_INVALID" };
        this.broadcast();
        return;
      }
      this.historyStore.updateLegacy(listed);
      if (this.active?.sessionId === sessionId) this.applyThreadRatingMetadata(metadata);
      this.banner = undefined;
    } catch (error) {
      this.banner = errorBanner(error, "Thread rating failed");
    }
    this.broadcast();
  }

  /** Permanently prune one daemon-authoritative target after host-native confirmation. */
  protected async pruneConversation(rawSessionId: string): Promise<void> {
    const sessionId = cleanOptional(rawSessionId);
    if (!sessionId || sessionId !== rawSessionId || sessionId.length > 256) {
      this.denyLocal(UI_TEXT.pruneConversation.errors.invalidIdentity, "DENIED_SESSION_ID_INVALID");
      return;
    }
    const historyEntry = this.historyStore.snapshot().entries.find((entry) => entry.sessionId === sessionId && entry.threadId === sessionId);
    const activeTarget = this.active?.sessionId === sessionId ? this.active : undefined;
    if (!activeTarget && !historyEntry) {
      this.denyLocal(UI_TEXT.pruneConversation.errors.refreshRequired, "DENIED_SESSION_IDENTITY_MISMATCH");
      return;
    }
    if (activeTarget ? activeTarget.state === "running" : historyEntry?.state === "running") {
      this.denyLocal(UI_TEXT.pruneConversation.errors.running, "DENIED_TURN_IN_PROGRESS");
      return;
    }
    if (this.lifecyclePending || this.pendingPrompt) {
      this.denyLocal(UI_TEXT.pruneConversation.errors.actionPending, "DENIED_SESSION_NOT_IDLE");
      return;
    }

    this.lifecyclePending = true;
    try {
      if (!(await this.prompts.confirmPrune({ sessionId, ...(historyEntry?.title ? { title: historyEntry.title } : {}), active: activeTarget !== undefined }))) return;
      // Prune (and its preceding session/close) are loopback-only mutations, so ensure the engine.
      if (!(await this.guardEngine())) return;
      if (this.active?.sessionId === sessionId && this.active.state === "running") {
        this.denyLocal(UI_TEXT.pruneConversation.errors.running, "DENIED_TURN_IN_PROGRESS");
        return;
      }
      if (this.active?.sessionId === sessionId && this.active.controller === "kaizen_controlled" && this.active.state === "idle" && !this.active.readOnly) {
        if (!(await this.closeConversation(true))) return;
      }
      const response = await this.client.prune(sessionId);
      if (response.status !== "OK" || response.session_id !== sessionId) {
        this.banner = response.status === "OK"
          ? { message: UI_TEXT.pruneConversation.errors.responseInvalid, code: "DENIED_SESSION_PRUNE_RESPONSE_INVALID" }
          : responseBanner(response, UI_TEXT.pruneConversation.errors.denied);
        return;
      }
      if (this.active?.sessionId === sessionId) await this.clearPrunedActiveConversation();
      const listed = await this.client.list({ limit: 1_000 });
      assertOk(listed, UI_TEXT.pruneConversation.errors.historyRefreshFailed);
      this.historyStore.updateLegacy(listed);
      if (Array.isArray(listed.sessions)) {
        this.drivenConversations = (listed.sessions as Array<Record<string, unknown>>)
          .map(conversationEntry)
          .filter((entry): entry is { sessionId: string; agentRunId: string; label: string } => entry !== null);
      }
      this.banner = undefined;
    } catch (error) {
      this.banner = errorBanner(error, UI_TEXT.pruneConversation.errors.failed);
    } finally {
      this.lifecyclePending = false;
      this.broadcast();
    }
  }

  /** Clear only state bound to a successfully pruned active conversation. */
  protected async clearPrunedActiveConversation(): Promise<void> {
    this.replaceClient();
    this.reducer = emptyState();
    this.omittedEventKeys.clear();
    this.stream.reset();
    this.modelIo.reset();
    this.pendingApprovals.clear();
    this.diffApprovals.clear();
    this.invalidDiffApprovals.clear();
    this.active = null;
    this.activeProfile = null;
    this.applyThreadRatingMetadata({});
    this.pendingPrompt = false;
    this.pendingPromptToken = undefined;
    this.acceptedPromptToken = undefined;
    this.queuedPromptToken = undefined;
    this.settledPromptToken = undefined;
    this.turnStop.settle();
    this.followUps.clear();
    this.queuedContexts.clear();
    this.queuedImages.clear();
    this.queuedDispatchId = undefined;
    this.resetCatchUpReplay();
    this.restorationDegraded = false;
    await this.workspaceState.update(RUN_CURSORS_KEY, undefined);
  }

  /** Recover an uncertain start only from the exact user-event receipt in the durable session history. */
  protected async recoverDurableSubmission(clientRequestId: string): Promise<boolean> {
    this.updateSubmission("observing", "Checking the durable message receipt directly.", "DIRECT_RECEIPT_READ");
    this.broadcast();
    let lastError: unknown;
    for (const delayMs of [0, 150, 600]) {
      if (delayMs > 0) await new Promise<void>((resolve) => setTimeout(resolve, delayMs));
      try {
        const response = await (this.historyReadClient ?? this.client).list({ controller: "kaizen_controlled", limit: 1, clientRequestId });
        assertOk(response, "Durable message receipt read failed");
        const receipt = durableRequestReceipt(response, clientRequestId);
        if (!receipt) continue;
        if (receipt.state === "terminal") {
          // The request WAS durable, and it ended. Adopting it as `running` would show a
          // conversation waiting on a reply that will never arrive. Report the settled outcome and
          // leave the message in the composer so the owner decides whether to resend.
          this.updateSubmission(
            "failed",
            `The durably accepted message ended without a reply${receipt.code ? ` (${receipt.code})` : ""}. Your message remains in the composer.`,
            receipt.code ?? "DURABLE_RECEIPT_TERMINAL",
            { sessionId: receipt.sessionId },
          );
          this.broadcast();
          return false;
        }
        this.historyStore.updateLegacy(response);
        if (Array.isArray(response.sessions)) {
          this.drivenConversations = (response.sessions as Array<Record<string, unknown>>)
            .map(conversationEntry)
            .filter((entry): entry is { sessionId: string; agentRunId: string; label: string } => entry !== null);
        }
        const recovered = this.drivenConversations.find((entry) => entry.sessionId === receipt.sessionId);
        if (!recovered) continue;
        const runtimeRunId = recovered.agentRunId;
        const engine = this.profiles.selectedEngine();
        const providerTargetId = this.profiles.selectedProviderTargetId();
        const profile = this.profiles.selectedProfile();
        this.active = {
          sessionId: receipt.sessionId,
          agentRunId: runtimeRunId,
          engine,
          ...(providerTargetId ? { providerTargetId } : {}),
          controller: "kaizen_controlled",
          state: "running",
          readOnly: false,
        };
        this.activeProfile = { ...profile };
        this.identityAckPending = false;
        const attribution = activeReplyAttribution(engine, this.activeProfile);
        this.modelIo.setRunOrder([], runtimeRunId, 0, attribution ? new Map([[runtimeRunId, attribution]]) : undefined);
        this.persistActive();
        this.replaceClient();
        this.client.resume(runtimeRunId, receipt.sessionId);
        this.acknowledgeDurablePrompt(clientRequestId, {
          status: "OK",
          client_request_id: clientRequestId,
          session_id: receipt.sessionId,
          agent_run_id: runtimeRunId,
        });
        this.banner = undefined;
        await this.catchUpActiveRunDirect();
        return true;
      } catch (error) {
        lastError = error;
      }
    }
    this.updateSubmission(
      "unavailable",
      lastError
        ? `Message receipt unavailable: direct durable read failed (${errorText(lastError)}). Your message remains in the composer.`
        : "No durable acceptance receipt was observed. Your message remains in the composer.",
      lastError ? "DIRECT_RECEIPT_READ_FAILED" : "DURABLE_RECEIPT_NOT_OBSERVED",
    );
    return false;
  }

  /** Replay current run truth through the durable read port when the event transport drops. */
  protected catchUpActiveRunDirect(): Promise<void> {
    if (this.directObservationPromise) return this.directObservationPromise;
    const runId = this.active?.agentRunId;
    if (!runId) return Promise.resolve();
    this.updateSubmission("observing", "Event transport lost; reading the durable run directly.", "DIRECT_RUN_READ", {
      sessionId: this.active?.sessionId,
      agentRunId: runId,
    });
    this.broadcast();
    const operation = (async () => {
      try {
        const response = await (this.historyReadClient ?? this.client).eventsOnce(runId, 0, 1_000);
        assertOk(response, `Direct durable run read failed for ${runId}`);
        if (response.agent_run_id !== undefined && response.agent_run_id !== runId) {
          throw new Error("DENIED_SESSION_EVENT_RUN_MISMATCH");
        }
        const { events } = verifyReplayPage(response, runId, 0);
        if (events.length > 0) this.onEvents(events);
        if (response.terminal === true) {
          this.onTerminal(cleanOptional(response.terminal_state));
        } else {
          this.onTurnState(cleanOptional(response.turn_state) ?? "running", false);
          this.updateSubmission("running", "Durable run is active; waiting for model output.", "TURN_RUNNING", {
            sessionId: this.active?.sessionId,
            agentRunId: runId,
          });
          this.broadcast();
        }
      } catch (error) {
        this.updateSubmission(
          "unavailable",
          `Run status unavailable: direct durable read failed (${errorText(error)}).`,
          "DIRECT_RUN_READ_FAILED",
          { sessionId: this.active?.sessionId, agentRunId: runId },
        );
        this.broadcast();
      }
    })().finally(() => {
      if (this.directObservationPromise === operation) this.directObservationPromise = null;
    });
    this.directObservationPromise = operation;
    return operation;
  }
}
