/** Stable state, operation, and timeline contracts for durable event reduction. */

import type { ApprovalQuestionView, CorrelationId } from "./webviewProtocol";

export const LEGACY_RUN_ID = "legacy";

export type ToolCardStatus = "running" | "ok" | "error" | "blocked";
export type ApprovalCardStatus = "pending" | "approved" | "denied" | "timed_out";

export interface ToolCard {
  timelineKey: string;
  agentRunId: string;
  sequenceNo: number;
  correlationId: CorrelationId;
  tool: string;
  status: ToolCardStatus;
  summary: string;
  code?: string;
  process?: ProcessCard;
}

export interface ProcessCard {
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
  effectsUnknown: true;
}

export interface ApprovalCard {
  timelineKey: string;
  agentRunId: string;
  sequenceNo: number;
  correlationId: CorrelationId;
  status: ApprovalCardStatus;
  summary: string;
  code?: string;
  questions?: ApprovalQuestionView[];
  audit?: { enabled: true; tool: string; callId: string; originalModelIoId: string };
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

export interface ProviderActivityRevision {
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

export interface ProviderActivityCard {
  timelineKey: string;
  agentRunId: string;
  sequenceNo: number;
  groupId: string;
  providerId: string;
  transportId: string;
  partial: boolean;
  revisions: ProviderActivityRevision[];
}

export interface TranscriptMessage {
  role: "user" | "assistant" | "system";
  text: string;
  source: "driven" | "observed";
  turnId?: string;
  provider?: string;
  model?: string;
}

interface TimelineBase {
  key: string;
  agentRunId: string;
  sequenceNo: number;
}

export interface TimelineMessage extends TimelineBase {
  kind: "message";
  message: TranscriptMessage;
}

export interface TimelineTool extends TimelineBase {
  kind: "tool";
  card: ToolCard;
}

export interface TimelineApproval extends TimelineBase {
  kind: "approval";
  approval: ApprovalCard;
}

export interface TimelineProviderActivity extends TimelineBase {
  kind: "providerActivity";
  activity: ProviderActivityCard;
}

export type TimelineItem = TimelineMessage | TimelineTool | TimelineApproval | TimelineProviderActivity;

export interface ReducerState {
  /** Maps are scoped by agent_run_id + correlation_id, never by a global correlation id. */
  cards: Map<string, ToolCard>;
  approvals: Map<string, ApprovalCard>;
  providerActivities: Map<string, ProviderActivityCard>;
  transcript: TranscriptMessage[];
  timeline: TimelineItem[];
  /** Constant-time lookup of an event's stable position in the timeline. */
  timelineIndex: Map<string, number>;
  seenEventKeys: Set<string>;
  turnState: "idle" | "running";
  terminal: boolean;
  terminalState?: string;
  sawChatMessages: boolean;
}

export function emptyState(): ReducerState {
  return {
    cards: new Map(),
    approvals: new Map(),
    providerActivities: new Map(),
    transcript: [],
    timeline: [],
    timelineIndex: new Map(),
    seenEventKeys: new Set(),
    turnState: "idle",
    terminal: false,
    sawChatMessages: false,
  };
}

export interface ToolCardOp {
  kind: "toolCard";
  card: ToolCard;
}

export interface ApprovalRequestOp {
  kind: "approvalRequest";
  approval: ApprovalCard;
}

export interface ApprovalUpdateOp {
  kind: "approvalUpdate";
  approval: ApprovalCard;
}

export interface BlockedToolOp {
  kind: "blockedTool";
  correlationId: CorrelationId;
  summary: string;
  code?: string;
}

export interface TurnDoneOp {
  kind: "turnDone";
  terminalState?: string;
}

export interface RunDoneOp {
  kind: "runDone";
  terminalState?: string;
}

export interface ChatMessageOp {
  kind: "chatMessage";
  message: TranscriptMessage;
}

export interface ProviderActivityOp {
  kind: "providerActivity";
  activity: ProviderActivityCard;
}

/** Legacy compatibility output for hosts that still consume finalization text directly. */
export interface AssistantTextOp {
  kind: "assistantText";
  text: string;
}

export type ReducerOp =
  | ToolCardOp
  | ApprovalRequestOp
  | ApprovalUpdateOp
  | BlockedToolOp
  | TurnDoneOp
  | RunDoneOp
  | ChatMessageOp
  | ProviderActivityOp
  | AssistantTextOp;

export const TOOL_ERROR = "TOOL_ERROR";
export const TURN_CLOSE_MARKERS = new Set(["close_ok", "close_fail", "close_canceled"]);
export const PROVIDER_ACTIVITY_KINDS = new Set<ProviderActivityKind>([
  "user_prompt",
  "assistant_delta",
  "assistant_message",
  "assistant_final",
  "visible_reasoning_summary",
  "action_start",
  "action_progress",
  "action_result",
  "approval_request",
  "approval_result",
  "error",
  "status",
  "session_start",
  "session_end",
  "gap",
]);
