/** Conversation, history, context, and snapshot projections. */

import type { ComposerControlChartView, EngineCapabilityView, ProfileSelection, ProviderTargetView, ThreadRating } from "./webview-protocol-profile";
import type { AuditOutputSnapshot, WorkflowSnapshot } from "./webview-protocol-workflow";
export interface TranscriptMessageView {
  role: "user" | "assistant" | "system";
  text: string;
  source: "driven" | "observed";
  turnId?: string;
  /** Durable run provenance for model replies; absent when either value cannot be proven. */
  provider?: string;
  model?: string;
}

export interface ToolCardView {
  timelineKey: string;
  agentRunId: string;
  sequenceNo: number;
  correlationId: string;
  tool: string;
  status: "running" | "ok" | "error" | "blocked";
  summary: string;
  code?: string;
  process?: {
    executable: string;
    argv: string[];
    cwd: string;
    timeoutMs: number;
    decision: string;
    exitCode?: number;
    timedOut?: boolean;
    truncated?: boolean;
    stdoutSha256?: string;
    stdoutBytes?: number;
    /** Always true because process side effects are never introspected by the UI. */
    effectsUnknown: true;
  };
}

export interface ApprovalQuestionView {
  id: string;
  question: string;
  header?: string;
  options: Array<{ label: string; description?: string }>;
}

export interface ApprovalView {
  timelineKey: string;
  agentRunId: string;
  sequenceNo: number;
  correlationId: string;
  summary: string;
  /** Overall approval lifecycle. */
  status: "pending" | "approved" | "denied" | "timed_out";
  code?: string;
  displayOnly: boolean;
  pending: boolean;
  /** Sanitized requestUserInput questions; questions without options require explicit answers. */
  questions?: ApprovalQuestionView[];
  audit?: { enabled: true; tool: string; callId: string; originalModelIoId: string };
  diff?: {
    /** Snapshot-preview validity while the overall approval is still pending. */
    status: "pending" | "corrupt";
    revision: number;
    snapshotSetSha256: string;
    metadataConfirmationRequired: boolean;
    files: Array<{
      changeId: string;
      path: string;
      oldPath: string | null;
      kind: "create" | "modify" | "delete" | "rename";
      previewMode: "text" | "metadata";
      previewReason: "binary" | "unsupported_encoding" | "oversize" | null;
      beforeSha256: string | null;
      proposedSha256: string | null;
    }>;
  };
  diffError?: { code: string; message: string };
}

export interface TimelineMessageView {
  kind: "message";
  key: string;
  agentRunId: string;
  sequenceNo: number;
  message: TranscriptMessageView;
}

export interface TimelineToolView {
  kind: "tool";
  key: string;
  agentRunId: string;
  sequenceNo: number;
  card: ToolCardView;
}

export interface TimelineApprovalView {
  kind: "approval";
  key: string;
  agentRunId: string;
  sequenceNo: number;
  approval: ApprovalView;
}

export type ProviderActivityKind =
  | "user_prompt"
  | "assistant_delta"
  | "assistant_message"
  | "assistant_final"
  | "visible_reasoning_summary"
  | "action_start"
  | "action_progress"
  | "action_result"
  | "approval_request"
  | "approval_result"
  | "error"
  | "status"
  | "session_start"
  | "session_end"
  | "gap";

export interface ProviderActivityRevisionView {
  key: string;
  sequenceNo: number;
  providerIoId: string;
  captureKind: ProviderActivityKind;
  visibility: "displayed_to_user" | "capture_gap";
  providerId: string;
  transportId: string;
  text?: string;
  sourceTimestamp?: string;
  partial: boolean;
}

export interface ProviderActivityCardView {
  timelineKey: string;
  agentRunId: string;
  sequenceNo: number;
  groupId: string;
  providerId: string;
  transportId: string;
  partial: boolean;
  revisions: ProviderActivityRevisionView[];
}

export interface TimelineProviderActivityView {
  kind: "providerActivity";
  key: string;
  agentRunId: string;
  sequenceNo: number;
  activity: ProviderActivityCardView;
}

export type TimelineItemView = TimelineMessageView | TimelineToolView | TimelineApprovalView | TimelineProviderActivityView;

export interface FollowUpQueueSnapshot {
  items: Array<{ id: string; preview: string; dispatching: boolean }>;
  paused: boolean;
  pauseReason?: "failure" | "interrupt" | "kill" | "approval_timeout" | "lease_conflict" | "uncertain_transport";
}

export interface ConversationView {
  sessionId: string;
  agentRunId: string;
  engine: string;
  providerTargetId?: string;
  profileHash?: string;
  controller: "driven" | "observed";
  /** Live-leg state; terminal may remain resumable and therefore not read-only. */
  state: "running" | "idle" | "terminal";
  terminalState?: string;
  readOnly: boolean;
  profileLegacy?: boolean;
  /** Daemon-restart continuation: the leg is terminal but the conversation continues on send. */
  resumable?: boolean;
  continuationNotice?: ContinuationNoticeView;
  /** Canonical session-bound user rating; absent means unrated. */
  threadRating?: ThreadRating;
  ratingUpdatedAt?: string;
}

export interface ContinuationNoticeView {
  mode: "reduced";
  message: string;
  omittedMessages?: number;
  runsOmitted?: number;
  expiredArtifacts?: ArtifactMetadataView[];
}

export interface ArtifactMetadataView {
  kind: string;
  name?: string;
  sha256?: string;
  bytes?: number;
}

/** Immutable run provenance reported by the daemon for one history endpoint. */
export interface HistoryRunAttributionView {
  engine: string;
  provider: string;
  model: string;
}

export interface HistoryEntryView {
  sessionId: string;
  /** Exact durable C1 identity; separate so history never copies a presentation label. */
  threadId: string;
  agentRunId: string;
  controller: "driven" | "observed";
  title: string;
  snippet?: string;
  createdAt?: string;
  lastReplyAt?: string;
  engine?: string;
  startedBy?: HistoryRunAttributionView;
  current?: HistoryRunAttributionView;
  /** Reserved display projection; omitted until the daemon has canonical session-bound authority. */
  threadRating?: ThreadRating;
  ratingUpdatedAt?: string;
  hasErrors?: boolean;
  /** History presentation state; resumable/read-only duplicate booleans for direct consumers. */
  state: "running" | "idle" | "resumable" | "read-only";
  resumable: boolean;
  readOnly: boolean;
  terminalState?: string;
  fidelity?: { mode: "full" | "reduced"; message: string };
  omittedMessages?: number;
  runsOmitted?: number;
  expiredArtifacts?: ArtifactMetadataView[];
}

export interface HistorySnapshot {
  entries: HistoryEntryView[];
  sessionsOmitted?: number;
  truncated: boolean;
  stale?: boolean;
  staleReason?: string;
  modelIoAuthority?: "available" | "unavailable" | "stale";
  modelIoTruncated?: boolean;
  modelIoOmittedRows?: number;
  modelIoOmittedRuns?: number;
  modelIoRetainedRows?: number;
  modelIoRetainedBytes?: number;
}

export interface ContextChipView {
  id: string;
  kind: "file" | "selection";
  label: string;
  sourcePath: string;
  bytes?: number;
  /** UIX-016: chars/4 token estimate over the staged bytes, for the model-cap notice. */
  tokensEstimate?: number;
  /** UIX-016: absolute host path, surfaced only on hover (never leaves the host on the wire). */
  absolutePath?: string;
  /** UIX-012/016: explicitly selected external origin for an imported workspace copy; tooltip-only. */
  importedFrom?: string;
  /** UIX-016: file mtime in epoch ms for the hover tooltip; absent for dirty selections. */
  modifiedAt?: number;
}

export interface ImageChipView {
  id: string;
  label: string;
  bytes: number;
  mediaType: "image/png" | "image/jpeg" | "image/webp" | "image/gif";
  sha256: string;
  previewUri?: string;
}

/**
 * UIX-035: one deterministic daemon step for the composer status strip. code is a sanitized machine id
 * (ids + params only, never prose); the webview maps it to display text. scope is "daemon-start",
 * "capability-refresh", or "turn:<agentRunId>".
 */
export interface StatusFeedStep {
  seq: number;
  scope: string;
  stage: string;
  state: "start" | "finish";
  code: string;
  elapsedMs?: number;
}

/** UIX-021: host-owned local-runtime lifecycle projected into every open Chat status strip. */
export interface LocalRuntimeActivity {
  platform: ComposerRuntimePlatform;
  state: "starting" | "owned" | "external" | "stopping" | "stopped" | "cancelled" | "failed";
  changedAt: number;
}

export interface MentionCandidateView {
  path: string;
  label: string;
}

export interface ObservedSessionView {
  sessionId: string;
  label: string;
}

/** Exact host observation of the current composer submission; never inferred from transport state. */
export interface SubmissionStatusView {
  requestToken: string;
  state: "preparing" | "queued" | "not-submitted" | "accepted" | "running" | "observing" | "completed" | "failed" | "unavailable";
  message: string;
  code?: string;
  sessionId?: string;
  agentRunId?: string;
  observedAt: number;
}

/**
 * One condition projected into the existing Bell notification center.
 *
 * Three authorities feed this one view (UIX-063): the Q12 status action owns the operational
 * `vector-*` codes, the K2 schema read owns the `schema-*` ones, and the partitioned integrity report
 * — reaching the extension on the daemon status payload — owns `vector-integrity-degraded`. The code
 * sets are disjoint on purpose, and each reader accepts only its own: a fact arriving on another
 * authority's channel is a fault, not a row.
 */
export interface VectorDataWarningView {
  code:
    | "vector-capacity-approval-required"
    | "vector-capacity-insufficient"
    | "vector-build-interrupted"
    | "vector-profile-failed"
    | "vector-coverage-incomplete"
    | "vector-cleanup-pending"
    | "vector-inventory-stale"
    | "vector-maintenance-pending"
    | "vector-funnel-unavailable"
    | "vector-status-stale"
    | "vector-status-unavailable"
    | "vector-integrity-degraded"
    | "schema-unexpected-table"
    | "schema-unexpected-column"
    | "schema-shape-divergent";
  state: "warning" | "blocked";
  scope: "repository" | "file" | "line";
  /**
   * The named thing a condition is about: a database object for a schema condition, e.g.
   * `agent_runs.host`, the failing invariant for a derived-vector one, e.g. `code_vector_native_shape`,
   * the two revisions a maintenance lag spans, e.g. `revision 7 applied 4`, or — for
   * `vector-status-stale` — either `never observed` or the codes the last observation counted.
   */
  subject?: string;
  profileId?: string;
  expectedVectorCount?: number;
  committedVectorCount?: number;
  requiredFreeBytes?: number;
  availableFreeBytes?: number;
  projectedRemainingBytes?: number;
  leaseExpiresAt?: string;
  checkedAt: string;
}

export type CodeAuditFindingType =
  | "code-line-count"
  | "comment-docstring-line-count"
  | "line-character-count"
  | "whole-file-token-count"
  | "file-name-length"
  | "directory-name-length"
  | "repository-path-length"
  | "repository-path-depth"
  | "positional-name"
  | "module-independence"
  | "filename-purpose"
  | "directory-purpose"
  | "reviewer-unconfigured"
  | "reviewer-unavailable";

export interface CodeAuditStatusView {
  available: boolean;
  rows: Array<{ findingType: CodeAuditFindingType; label: string; count: number }>;
  activeRun?: {
    runId: string;
    state: string;
    filesTotal: number;
    filesChecked: number;
    startedAt: string;
    heartbeatAt: string;
    stale: boolean;
  };
  lastComplete?: { runId: string; completedAt: string; findingCount?: number };
  checkedAt: string;
}

export interface CodeAuditFindingView {
  findingId: string;
  findingType: CodeAuditFindingType;
  label: string;
  arcId: string;
  severity: "MUST" | "SHOULD";
  path: string;
  line?: number;
  observed?: unknown;
  limit?: unknown;
  message: string;
  timestamp: string;
}

export interface CodeAuditFindingsPageView {
  findings: CodeAuditFindingView[];
  limit: number;
  offset: number;
  total: number;
  lastComplete?: { runId: string; completedAt: string; findingCount?: number };
}

/** A prior driven conversation offered for continuation (owner 2026-07-11: no dead-ends). */
export interface ConversationListEntry {
  sessionId: string;
  agentRunId: string;
  label: string;
  active: boolean;
}

export interface ConversationSnapshot {
  /** Serializer identity only. No draft, prompt, attachment, or queue bytes are persisted. */
  conversationId?: string;
  root: { available: boolean; source: "seeded" | "configured-master" | "unavailable"; kaizenRoot?: string; workspaceRoot?: string; configurationPath?: string; reason?: string };
  connection: { state: "stopped" | "starting" | "connected" | "unavailable"; detail?: string; changedAt: number };
  view: { screen: "chat" | "history" | "workflows" | "workflow-detail" | "audit"; previousScreen?: string; selectedWorkflowId?: string };
  capabilities: EngineCapabilityView[];
  /** Producer-ordered direct provider surfaces; never synthesized or grouped by the webview. */
  providerTargets?: ProviderTargetView[];
  /** D21: the composer is rendering a last-good cached catalog because no engine is reachable. */
  capabilitiesStale?: boolean;
  /** D21: no cached catalog exists; render a discovery affordance that ensures the engine, then reloads. */
  capabilitiesDiscoverable?: boolean;
  selectedEngine: string;
  selectedProviderTargetId?: string;
  selectedProfile: ProfileSelection;
  /** Owner-approved two-row composer state projected from one extension-host authority. */
  composerControls?: ComposerControlChartView;
  selectorsLocked: boolean;
  /** True when Send must create a same-lineage successor instead of mutating or resuming the selected leg. */
  successorRequired?: boolean;
  conversation: ConversationView | null;
  conversations: ConversationListEntry[];
  transcript: TranscriptMessageView[];
  transcriptAuthority?: "model-io" | "legacy-events";
  timeline: TimelineItemView[];
  cards: ToolCardView[];
  approvals: ApprovalView[];
  followUpQueue: FollowUpQueueSnapshot;
  observedSessions: ObservedSessionView[];
  history: HistorySnapshot;
  workflows: WorkflowSnapshot;
  auditOutput: AuditOutputSnapshot;
  contextChips: ContextChipView[];
  /** UIX-016/020: true when staged references have reached the effective file cap (user setting, clamped
   * by the governed context envelope), so the File Selection control shows the applied cap notice. */
  contextAtCap?: boolean;
  /** UIX-020: the effective governed-context upload limit actually applied to the active service/model/
   * profile, so the cap notice can state the enforced numbers and the resolving scope. */
  contextEffectiveLimit?: { maxFiles: number; maxTotalBytes: number; scope: string };
  /** UIX-019: the selected text-map language pack; the webview resolves its pack from this id (en default). */
  language?: string;
  imageChips: ImageChipView[];
  /** UIX-035: the deterministic status steps folded from the daemon's bounded progress ring. */
  statusFeed?: StatusFeedStep[];
  /** UIX-021: latest Fleet/Chat local-runtime transition, shared across every open Chat panel. */
  localRuntimeActivity?: LocalRuntimeActivity;
  /** Bell conditions from the three authorities (see VectorDataWarningView); host-capped and recomposed whenever any authority reports. */
  vectorDataWarnings?: VectorDataWarningView[];
  /** Q11 active progress plus grouped counts from the last-complete findings snapshot. */
  codeAuditStatus?: CodeAuditStatusView;
  streamingBubble?: { turnId: string; text: string; provider?: string; model?: string };
  turnStop: { state: "idle" | "requested" | "stopping"; enabled: boolean };
  pendingPrompt: boolean;
  pendingPromptToken?: string;
  acceptedPromptToken?: string;
  queuedPromptToken?: string;
  settledPromptToken?: string;
  submission?: SubmissionStatusView;
  banner?: { message: string; code?: string };
}
