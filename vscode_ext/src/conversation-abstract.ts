/** Cross-layer method contract for the workspace conversation controller. */

import {
  QueuePauseReason,
  QueuedFollowUp,
} from "./followUpQueue";
import {
  StagedContext,
} from "./contextStager";
import {
  StagedImage,
} from "./imageStager";
import {
  ModelIoReplyAttribution,
} from "./conversationHistory";
import {
  type ComposerChartInput,
} from "./composerControlChart";
import {
  ActiveConversation,
  CatchUpRecord,
  ReplayStatus,
} from "./conversationControllerSupport";
import type {
  ConversationProfile,
  EngineCapability,
  ProviderTargetCapability,
  SessionDelta,
} from "./sessionTypes";
import type {
  ComposerRuntimePlatform,
  ConversationSnapshot,
  ProfileSelection,
  StatusFeedStep,
  ThreadRating,
  WebviewToHost,
  WireEvent,
} from "./webviewProtocol";
import {
  CapabilityLoadState,
  CapabilityHydration,
  ModelRecoveryRequest,
} from "./conversation-contracts";

export abstract class ConversationControllerAbstract {
  protected abstract initialize(): Promise<void>;
  protected abstract attachConversation(sessionId: string, agentRunId: string, profileHash?: string): Promise<void>;
  protected abstract selectConversation(sessionId: string, agentRunId: string, hasDraft?: boolean): Promise<void>;
  protected abstract refreshCatchUp(): Promise<void>;
  protected abstract sessionIndexFailed(error: Error): void;
  protected abstract openHistoryConversation(sessionId: string, agentRunId: string, controller: "kaizen_controlled" | "externally_controlled"): Promise<void>;
  protected abstract setHealth(view: import("./healthProjection").WorkspaceHealthView): void;
  protected abstract reloadCapabilitiesFromSharedRuntime(): Promise<void>;
  protected abstract recoverUnavailableModel(action: ModelRecoveryRequest["action"], targetId: string, modelId: string): Promise<void>;
  protected abstract handle(message: WebviewToHost, rendererId?: string): Promise<void>;
  protected abstract snapshot(): ConversationSnapshot;
  protected abstract runLocalRuntimeAction(action: "start" | "stop", platform: ComposerRuntimePlatform): Promise<void>;
  protected abstract loadCapabilities(refresh: boolean, progressive?: boolean, force?: boolean): Promise<CapabilityLoadState>;
  protected abstract hydrateCapabilityFallback(forceModelCatalogCheck?: boolean): Promise<CapabilityHydration>;
  protected abstract hydrateFromSnapshot(forceModelCatalogCheck?: boolean): Promise<CapabilityHydration>;
  protected abstract persistCapabilityCache(engines: EngineCapability[] | undefined, providerTargets?: ProviderTargetCapability[] | undefined): void;
  protected abstract hasCapabilityCache(): boolean;
  protected abstract hydrateCapabilityCache(): boolean;
  protected abstract startProgressiveCapabilityRefresh(): Promise<void>;
  protected abstract ingestStatusFeed(steps: readonly StatusFeedStep[], reset?: boolean): void;
  protected abstract refreshCatchUpNow(): Promise<void>;
  protected abstract loadDrivenMetadata(sessionId: string, agentRunId: string): Promise<{
    engine?: string;
    providerTargetId?: string;
    profile?: ConversationProfile;
    runAttributions?: Map<string, ModelIoReplyAttribution>;
    legacy?: boolean;
    terminal?: boolean;
    terminalState?: string;
    turnState?: string;
    linkedRunIds?: string[];
    resumable?: boolean;
    continuationNotice?: ActiveConversation["continuationNotice"];
    threadRating?: ThreadRating;
    ratingUpdatedAt?: string;
  } | null | undefined>;
  protected abstract applyDrivenMetadata(metadata: NonNullable<Awaited<ReturnType<ConversationControllerAbstract["loadDrivenMetadata"]>>>): void;
  protected abstract changeProfile(engine: string, profile: ProfileSelection, targetId?: string, composerSelection?: { serviceValue: string; modelValue?: string; namedProfileId?: string }): void;
  protected abstract selectComposerControl(control: import("./webviewProtocol").ComposerSelectControlId, value: string): void;
  protected abstract openComposerMore(control: "profile" | "service" | "model"): Promise<void>;
  protected abstract runComposerAction(action: import("./webviewProtocol").ComposerControlActionView["id"]): Promise<void>;
  protected abstract composerChartInput(): ComposerChartInput;
  protected abstract persistComposerState(): void;
  protected abstract successorRequired(): boolean;
  protected abstract resetProfileForEngine(engine: string): void;
  protected abstract syncStreamingCapability(): void;
  protected abstract submitPrompt(prompt: string, requestToken?: string, queuedItem?: QueuedFollowUp): Promise<void>;
  protected abstract enqueueFollowUp(prompt: string, requestToken?: string): void;
  protected abstract drainFollowUpAfterNormalCompletion(): void;
  protected abstract rejectQueuedDispatch(itemId: string, reason: QueuePauseReason): void;
  protected abstract pauseFollowUps(reason: QueuePauseReason): void;
  protected abstract turnIsRunning(): boolean;
  protected abstract requestTurnStop(): Promise<void>;
  protected abstract issueTurnInterrupt(): Promise<void>;
  protected abstract rebindResumedLeg(newRunId: string): void;
  protected abstract startConversation(prompt: string, context: readonly StagedContext[], images: readonly StagedImage[], continuation?: { sessionId: string; agentRunId: string }, clientRequestId?: string): Promise<void>;
  protected abstract startWorkspaceBinding(): { workspaceRoot: string; legacy: boolean } | undefined;
  protected abstract replayDrivenLeg(runId: string): Promise<void>;
  protected abstract onEvents(events: WireEvent[]): void;
  protected abstract onDeltas(deltas: SessionDelta[], cursor: number, dropped: boolean): void;
  protected abstract captureDiffApprovals(events: readonly WireEvent[], fallbackRunId: string): void;
  protected abstract captureOmittedMessages(events: readonly WireEvent[], fallbackRunId: string): void;
  protected abstract mergeContinuationNotice(metadata: {
      omittedMessages?: number;
      runsOmitted?: number;
      expiredArtifacts?: Array<{ kind: string; name?: string; sha256?: string; bytes?: number }>;
    }, message?: string): void;
  protected abstract onTurnState(state: string, terminal: boolean): void;
  protected abstract onTerminal(state: string | undefined): void;
  protected abstract onClientError(error: Error): void;
  protected abstract resolveApproval(correlationId: string, decision: "approve" | "deny", agentRunId?: string, confirmation?: { expected_revision: number; snapshot_set_sha256: string; metadata_confirmed: boolean }, answers?: Record<string, string>, sourceRevisionId?: string): Promise<void>;
  protected abstract killConversation(): Promise<void>;
  protected abstract closeConversation(lockHeld?: boolean, hasDraft?: boolean): Promise<boolean>;
  protected abstract newConversation(hasDraft?: boolean): Promise<void>;
  protected abstract openCatchUp(sessionId: string, hasDraft?: boolean): Promise<void>;
  protected abstract syncCatchUpRecord(record: CatchUpRecord): Promise<void>;
  protected abstract replayCatchUpRun(runId: string): Promise<ReplayStatus>;
  protected abstract updateThreadRating(rating: ThreadRating | null): Promise<void>;
  protected abstract pruneConversation(rawSessionId: string): Promise<void>;
  protected abstract clearPrunedActiveConversation(): Promise<void>;
  protected abstract recoverDurableSubmission(clientRequestId: string): Promise<boolean>;
  protected abstract catchUpActiveRunDirect(): Promise<void>;
}
