/** Host ports and registry records shared by the chat panel manager layers. */

import type { ConversationSnapshot, HostToWebview, StatusFeedStep, WebviewToHost } from "./webviewProtocol";
import type { StagedContext } from "./contextStager";
import type { PasteStart, StagedImage } from "./imageStager";
import type { ControllerEnvironment, PendingDiffApproval } from "./conversationController";
import type { WorkspaceHealthPort, WorkspaceHealthView } from "./healthProjection";
import type { PanelMemento } from "./panelState";
import type { SessionIndexUpdate } from "./sessionIndex";

export interface DisposablePort {
  dispose(): void;
}

export interface EditorPanelPort {
  reveal(): void;
  dispose(): void;
  setTitle(title: string): void;
  onDidDispose(listener: () => void): DisposablePort;
  onDidActivate(listener: () => void): DisposablePort;
}

export interface ManagedController {
  initialize(): Promise<void>;
  refreshObserved(): Promise<void>;
  sessionIndexFailed(error: Error): void;
  snapshot(): ConversationSnapshot;
  supportsGovernedContext(): boolean;
  addContext(item: StagedContext): boolean;
  removeContext(id: string): void;
  contextCount(): number;
  supportsImages(): boolean;
  addImage(item: StagedImage): boolean;
  removeImage(id: string): void;
  imageCount(): number;
  pendingDiff(agentRunId?: string, correlationId?: string): PendingDiffApproval | undefined;
  markDiffCorrupt(agentRunId: string, correlationId: string, revision: number): void;
  resolveDiff(agentRunId: string, correlationId: string, decision: "approve" | "deny", metadataConfirmed?: boolean): Promise<boolean>;
  isGenuinelyEmpty(): boolean;
  openHistoryConversation(sessionId: string, agentRunId: string, controller: "driven" | "observed"): Promise<void>;
  handle(message: WebviewToHost, rendererId?: string): Promise<void>;
  restoreViewState(value: unknown): void;
  setEnvironment(environment: ControllerEnvironment): void;
  reloadCapabilitiesFromSharedRuntime(): Promise<void>;
  /** Render the shared workspace health projection; a controller never reads Q11/Q12 itself (CODEX E-02). */
  setHealth?(view: WorkspaceHealthView): void;
  ingestStatusFeed(steps: readonly StatusFeedStep[], reset?: boolean): void;
  dispose(): void;
}

export interface ManagedRenderer extends DisposablePort {
  focusInput(): void;
  postMessage(message: HostToWebview): PromiseLike<boolean> | void;
}

export interface RendererActions {
  newConversation(): void;
  draftChanged(hasDraft: boolean): void;
  showHistory(): void;
  historySelect(sessionId: string, agentRunId: string): void;
  mentionQuery(query: string): void;
  mentionSelect(path: string): void;
  addFile(): void;
  addSelection(): void;
  contextRemove(id: string): void;
  addImage(): void;
  imageRemove(id: string): void;
  imagePasteStart(start: PasteStart): void;
  imagePasteChunk(uploadId: string, index: number, bytes: number[]): void;
  imagePasteEnd(uploadId: string): void;
  imagePasteCancel(uploadId: string): void;
  previewDiff(agentRunId: string, correlationId: string): void;
  acceptDiff(agentRunId: string, correlationId: string): void;
  rejectDiff(agentRunId: string, correlationId: string): void;
  diffSnapshotChanged(): void;
  openFile(sourcePath: string): void;
  saveFile(sourcePath: string, content: string): void;
  openInEditor(sourcePath: string): void;
  openFilePicker(): void;
  openCodeAudit(findingType?: import("./webviewProtocol").CodeAuditFindingType): void;
}

/** Host construction ports plus optional hooks whose presence enables context, image, and diff features. */
export interface PanelManagerDependencies {
  createPanel(title: string): EditorPanelPort;
  createController(conversationId: string, memento: PanelMemento): ManagedController;
  createRenderer(
    rendererId: string,
    conversationId: string,
    panel: EditorPanelPort,
    controller: ManagedController,
    actions: RendererActions,
  ): ManagedRenderer;
  confirmLoss(state: { hasDraft: boolean; queuedCount: number; contextCount: number; imageCount: number }): Promise<boolean>;
  findMentions?(query: string): Promise<string[]>;
  stageMention?(path: string): Promise<StagedContext>;
  pickFile?(): Promise<StagedContext | undefined>;
  pickSelection?(): Promise<StagedContext | undefined>;
  contextError?(error: unknown): void;
  pickImages?(remaining: number): Promise<StagedImage[]>;
  pasteStart?(start: PasteStart): void;
  pasteChunk?(uploadId: string, index: number, bytes: number[]): void;
  pasteFinish?(uploadId: string): Promise<StagedImage>;
  pasteCancel?(uploadId: string): void;
  previewDiff?(approval: PendingDiffApproval, isCurrent: () => boolean): Promise<boolean>;
  confirmMetadataDiff?(approval: PendingDiffApproval): Promise<boolean>;
  diffError?(error: unknown): void;
  refreshDiffDocuments?(): void;
  sessionBound?(binding: AcceptedSessionBinding): void;
  /** Read a surfaced workspace file's raw bytes plus its absolute path; rejects fail closed with a visible message. */
  readFile?(sourcePath: string): Promise<{ label: string; content: string; fsPath: string }>;
  /** Persist the raw viewer buffer to the surfaced workspace file and return its absolute path; rejects fail closed with a visible message. */
  writeFile?(sourcePath: string, content: string): Promise<{ fsPath: string }>;
  /**
   * Lazily start the loopback preview service (UIX-077, amended) and resolve the token-guarded loopback
   * URL for the workspace-relative file plus its directory base for relative Markdown images. Absent when
   * no workspace resolves; a rejection leaves the viewer's faithful frame unavailable, never blank.
   */
  previewUrls?(sourcePath: string): Promise<{ previewUri: string; previewBaseUri: string }>;
  /** Open a surfaced workspace file in the host editor (UIX-075). */
  openInEditor?(sourcePath: string): Promise<void>;
  /** Open the native VS Code file dialog scoped to the workspace and resolve the chosen file's viewer path; cancel resolves undefined (UIX-076, UIX-012). */
  pickFileForViewer?(): Promise<{ sourcePath: string; label: string } | undefined>;
  /** Open or reveal the singleton Code Audit editor with an optional finding-type filter. */
  openCodeAudit?(findingType?: import("./webviewProtocol").CodeAuditFindingType): void;
  /**
   * The one workspace health projection (CLAUDE F-06). Each open panel attaches a consumer and detaches on
   * close, so Q11/Q12 are read once for the window instead of once per panel, and the fallback timer exists
   * only while a panel is open. Absent when no Kaizen root resolves.
   */
  health?: WorkspaceHealthPort;
}

export interface AcceptedSessionBinding {
  conversationId: string;
  sessionId: string;
  agentRunId: string;
}

export interface PanelEntry {
  conversationId: string;
  panel: EditorPanelPort;
  controller: ManagedController;
  renderer: ManagedRenderer;
  disposables: DisposablePort[];
  hasDraft: boolean;
}
