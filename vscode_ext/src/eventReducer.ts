/** Stable public facade for durable event reduction. */

export { LEGACY_RUN_ID, emptyState } from "./event-reducer-types";
export type {
  ApprovalCard,
  ApprovalCardStatus,
  ApprovalRequestOp,
  ApprovalUpdateOp,
  AssistantTextOp,
  BlockedToolOp,
  ChatMessageOp,
  ProcessCard,
  ProviderActivityCard,
  ProviderActivityKind,
  ProviderActivityOp,
  ProviderActivityRevision,
  ReducerOp,
  ReducerState,
  RunDoneOp,
  TimelineApproval,
  TimelineItem,
  TimelineMessage,
  TimelineProviderActivity,
  TimelineTool,
  ToolCard,
  ToolCardOp,
  ToolCardStatus,
  TranscriptMessage,
  TurnDoneOp,
} from "./event-reducer-types";
export {
  scopedCorrelation,
  symbolicTerminalCode,
  timelineIdentity,
} from "./event-reducer-support";
export { reduceEvents } from "./event-reducer-core";
