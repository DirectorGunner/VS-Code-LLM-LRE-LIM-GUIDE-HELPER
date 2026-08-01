/** Messages sent from the webview to the extension host. */

import type { ComposerControlActionView, ComposerSelectControlId, CorrelationId, LocalPlatformId, ProfileSelection, ThreadRating } from "./webview-protocol-profile";
import type { WvAuditDecision, WvAuditRevise, WvAuditSelect, WvAuditToggle, WvWorkflowControl, WvWorkflowDiscover, WvWorkflowEdit, WvWorkflowRefresh, WvWorkflowSave, WvWorkflowSelect } from "./webview-protocol-workflow";
export interface WvReady {
  type: "ready";
}

export interface WvEphemeralState {
  type: "ephemeralState";
  hasDraft: boolean;
}

export interface WvProfileChange {
  type: "profileChange";
  engine: string;
  /** Stable direct-surface identity echoed by the host before the selection becomes active. */
  targetId?: string;
  profile: ProfileSelection;
}

/** Select one chart-advertised composer value; the extension host resolves the complete profile mutation. */
export interface WvComposerSelect {
  type: "composerSelect";
  control: ComposerSelectControlId;
  value: string;
}

/** Open the host-native searchable full catalog after the bounded seven-entry drop-up. */
export interface WvComposerMore {
  type: "composerMore";
  control: "profile" | "service" | "model";
}

/** Invoke one host-advertised composer action without fabricating a selector value. */
export interface WvComposerAction {
  type: "composerAction";
  action: ComposerControlActionView["id"];
}

export interface WvUserPrompt {
  type: "userPrompt";
  prompt: string;
  requestToken?: string;
}

export interface WvSteer {
  type: "steer";
  instruction: string;
}

export interface WvInterrupt {
  type: "interrupt";
}

export interface WvStopDaemon {
  type: "stopDaemon";
}

export interface WvKill {
  type: "kill";
}

export interface WvClose {
  type: "close";
  hasDraft?: boolean;
}

export interface WvNewConversation {
  type: "newConversation";
  hasDraft?: boolean;
}

export interface WvApprove {
  type: "approve";
  correlationId: CorrelationId;
  /** Optional for legacy rows; the host falls back to the active or legacy run identity. */
  agentRunId?: string;
  /** Exact explicit answers for every displayed free-text question. */
  answers?: Record<string, string>;
}

export interface WvDeny {
  type: "deny";
  correlationId: CorrelationId;
  /** Optional for legacy rows; the host falls back to the active or legacy run identity. */
  agentRunId?: string;
}

export interface WvPreviewDiff {
  type: "previewDiff";
  correlationId: CorrelationId;
  agentRunId: string;
}

export interface WvAcceptDiff {
  type: "acceptDiff";
  correlationId: CorrelationId;
  agentRunId: string;
}

export interface WvRejectDiff {
  type: "rejectDiff";
  correlationId: CorrelationId;
  agentRunId: string;
}

export interface WvObservedSelect {
  type: "observedSelect";
  sessionId: string;
  hasDraft?: boolean;
}

export interface WvConversationSelect {
  type: "conversationSelect";
  sessionId: string;
  agentRunId: string;
  hasDraft?: boolean;
}

export interface WvRefreshCapabilities {
  type: "refreshCapabilities";
}

/** D21 discovery affordance: ensure (adopt or spawn) the on-demand engine, then reload capabilities. */
export interface WvDiscoverEngine {
  type: "discoverEngine";
}

/** Invoke the exact host-authorized action advertised for the selected Service runtime. */
export interface WvLocalRuntimeAction {
  type: "localRuntimeAction";
  action: "start" | "stop";
  platform: ComposerRuntimePlatform;
}

/** Governed recovery for one unavailable model already present in the persisted catalog. */
export interface WvModelRecovery {
  type: "modelRecovery";
  action: "relink" | "redownload" | "delete";
  targetId: string;
  modelId: string;
}

export interface WvShowHistory {
  type: "showHistory";
}

export interface WvNavigate {
  type: "navigate";
  screen: "chat" | "history" | "workflows" | "workflow-detail" | "audit" | "back";
  workflowId?: string;
}

export interface WvHistorySelect {
  type: "historySelect";
  sessionId: string;
  agentRunId: string;
}

export interface WvThreadRating {
  type: "threadRating";
  rating: ThreadRating | null;
}

export interface WvPruneConversation {
  type: "pruneConversation";
  sessionId: string;
}

export interface WvMentionQuery {
  type: "mentionQuery";
  query: string;
}

export interface WvMentionSelect {
  type: "mentionSelect";
  path: string;
}

export interface WvAddFile {
  type: "addFile";
}

export interface WvAddSelection {
  type: "addSelection";
}

export interface WvContextRemove {
  type: "contextRemove";
  id: string;
}

export interface WvAddImage {
  type: "addImage";
}

export interface WvImageRemove {
  type: "imageRemove";
  id: string;
}

export interface WvImagePasteStart {
  type: "imagePasteStart";
  uploadId: string;
  name: string;
  mediaType: ImageChipView["mediaType"];
  bytes: number;
}

export interface WvImagePasteChunk {
  type: "imagePasteChunk";
  uploadId: string;
  index: number;
  data: string;
}

export interface WvImagePasteEnd {
  type: "imagePasteEnd";
  uploadId: string;
}

export interface WvImagePasteCancel {
  type: "imagePasteCancel";
  uploadId: string;
}

export interface WvSelectMasterProject { type: "selectMasterProject"; }

/** Request the raw bytes of a surfaced workspace file for the in-panel viewer. */
export interface WvOpenFile {
  type: "openFile";
  sourcePath: string;
}

/** Persist the raw viewer buffer back to the surfaced workspace file. */
export interface WvSaveFile {
  type: "saveFile";
  sourcePath: string;
  content: string;
}

/** Open a surfaced workspace file in the host editor (UIX-075). */
export interface WvOpenInEditor {
  type: "openInEditor";
  sourcePath: string;
}

/** Open the native VS Code file dialog and present the chosen workspace file in the viewer (UIX-076). */
export interface WvOpenFilePicker {
  type: "openFilePicker";
}

/** Reveal the singleton Code Audit editor filtered to one Bell check type. */
export interface WvOpenCodeAudit {
  type: "openCodeAudit";
  findingType?: import("./webview-conversation").CodeAuditFindingType;
}

export type WebviewToHost =
  | WvReady
  | WvEphemeralState
  | WvProfileChange
  | WvComposerSelect
  | WvComposerMore
  | WvComposerAction
  | WvUserPrompt
  | WvSteer
  | WvInterrupt
  | WvStopDaemon
  | WvKill
  | WvClose
  | WvNewConversation
  | WvApprove
  | WvDeny
  | WvPreviewDiff
  | WvAcceptDiff
  | WvRejectDiff
  | WvObservedSelect
  | WvConversationSelect
  | WvRefreshCapabilities
  | WvDiscoverEngine
  | WvLocalRuntimeAction
  | WvModelRecovery
  | WvShowHistory
  | WvNavigate
  | WvHistorySelect
  | WvThreadRating
  | WvPruneConversation
  | WvMentionQuery
  | WvMentionSelect
  | WvAddFile
  | WvAddSelection
  | WvContextRemove
  | WvAddImage
  | WvImageRemove
  | WvImagePasteStart
  | WvImagePasteChunk
  | WvImagePasteEnd
  | WvImagePasteCancel
  | WvSelectMasterProject
  | WvOpenFile
  | WvSaveFile
  | WvOpenInEditor
  | WvOpenFilePicker
  | WvOpenCodeAudit
  | WvWorkflowRefresh
  | WvWorkflowSelect
  | WvWorkflowControl
  | WvWorkflowSave
  | WvWorkflowEdit
  | WvWorkflowDiscover
  | WvAuditToggle
  | WvAuditSelect
  | WvAuditRevise
  | WvAuditDecision;
