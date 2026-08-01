/** Messages sent from the extension host to the webview, plus daemon wire events. */

import type { ConversationSnapshot, MentionCandidateView, StatusFeedStep } from "./webview-conversation";
export interface HvSnapshot {
  type: "snapshot";
  snapshot: ConversationSnapshot;
}

export interface HvFocusInput {
  type: "focusInput";
}

export interface HvShowHistory {
  type: "showHistory";
}

export interface HvShowChat {
  type: "showChat";
}

export interface HvMentionResults {
  type: "mentionResults";
  query: string;
  items: MentionCandidateView[];
}

/** Deliver the host-read raw file bytes to the in-panel viewer for the requested workspace file. */
export interface HvFileContent {
  type: "fileContent";
  sourcePath: string;
  label: string;
  content: string;
  /**
   * The saved file's token-guarded loopback URL (UIX-077, amended): the HTML view frames this origin so
   * the document renders faithfully in its own origin with scripts, styles, images, and nested frames as
   * authored. Absent when no workspace resolves the path or the preview service is unavailable.
   */
  previewUri?: string;
  /** The file's directory as a loopback URL, so file-viewer Markdown images resolve relatively. */
  previewBaseUri?: string;
}

/** Fail the in-panel viewer closed with a visible host-owned message for the requested workspace file. */
export interface HvFileError {
  type: "fileError";
  sourcePath: string;
  message: string;
}

/** Present a picker-chosen workspace file in the in-panel viewer, which then reads it via openFile (UIX-076). */
export interface HvOpenFileInViewer {
  type: "openFileInViewer";
  sourcePath: string;
  label: string;
}

/**
 * UIX-035: incremental status-feed delivery. reset === true replaces the strip (daemon restart / seq
 * rewind); otherwise steps are appended in seq order. Steps carry only sanitized ids the webview maps.
 */
export interface HvStatusFeed {
  type: "statusFeed";
  reset?: boolean;
  steps: StatusFeedStep[];
}

export type HostToWebview = HvSnapshot | HvFocusInput | HvShowHistory | HvShowChat | HvMentionResults | HvFileContent | HvFileError | HvOpenFileInViewer | HvStatusFeed;

/** Additive daemon event shape; the open index preserves forward-compatible producer fields. */
export interface WireEvent {
  sequence_no: number;
  event_kind: string;
  marker: string;
  summary?: string;
  correlation_id?: string | null;
  code?: string | null;
  body?: string | null;
  agent_run_id?: string;
  turn_id?: string;
  turn_state?: string;
  /** Run-derived reply provenance, projected only for assistant chat_message events. */
  provider?: string;
  model?: string;
  [key: string]: unknown;
}
