/** Protected lifecycle implementation shared by the public chat panel registry. */

import type { StagedContext } from "./contextStager";
import type { PasteStart } from "./imageStager";
import type { PendingDiffApproval } from "./conversationController";
import type { PanelMetadata, PanelStateStore } from "./panelState";
import type { SessionIndex, SessionIndexUpdate } from "./sessionIndex";
import {
  type AcceptedSessionBinding,
  type DisposablePort,
  type EditorPanelPort,
  type PanelEntry,
  type PanelManagerDependencies,
} from "./chat-panel-manager-types";
import { panelTitle, sessionIndexContains } from "./chat-panel-manager-support";

export abstract class ChatPanelManagerBase {
  private static readonly MAX_IMAGES = 4;
  protected readonly entries = new Map<string, PanelEntry>();
  protected readonly subscriptions: DisposablePort[] = [];
  protected initializePromise: Promise<void> | undefined;
  protected activeId: string | undefined;
  protected rendererSequence = 0;
  protected shuttingDown = false;
  protected readonly announcedBindings = new Set<string>();
  protected readonly pendingBindingRefresh = new Map<string, AcceptedSessionBinding>();
  protected bindingRefreshPromise: Promise<void> | undefined;

  constructor(
    protected readonly state: PanelStateStore,
    protected readonly sessionIndex: SessionIndex,
    protected readonly dependencies: PanelManagerDependencies,
  ) {}

  abstract newConversation(): Promise<string>;
  abstract showHistory(conversationId?: string): Promise<string>;
  abstract openHistory(sessionId: string, agentRunId: string): Promise<string | undefined>;
  abstract previewDiff(conversationId?: string, agentRunId?: string, correlationId?: string): Promise<boolean>;
  abstract acceptDiff(conversationId?: string, agentRunId?: string, correlationId?: string): Promise<boolean>;
  abstract rejectDiff(conversationId?: string, agentRunId?: string, correlationId?: string): Promise<boolean>;
  protected abstract openFile(conversationId: string, sourcePath: string): Promise<void>;
  protected abstract saveFile(conversationId: string, sourcePath: string, content: string): Promise<void>;
  protected abstract openInEditor(sourcePath: string): Promise<void>;
  protected abstract openFilePicker(conversationId: string): Promise<void>;

  protected async initializeNow(): Promise<void> {
    await this.state.initialize();
    this.subscriptions.push(
      this.state.subscribe((records) => this.syncPanelRecords(records)),
      this.sessionIndex.subscribe((update) => this.applySessionIndex(update)),
    );
    // Do not hold serializer revival behind a daemon timeout; the poll fans in when it resolves.
    void this.sessionIndex.refresh();
  }

  protected async openRecord(
    record: PanelMetadata,
    suppliedPanel: EditorPanelPort | undefined,
    reveal: boolean,
    serializedView?: unknown,
  ): Promise<string> {
    const panel = suppliedPanel ?? this.dependencies.createPanel(panelTitle(record));
    const controller = this.dependencies.createController(record.conversationId, this.state.scopedMemento(record.conversationId));
    const rendererId = `renderer-${++this.rendererSequence}-${record.conversationId}`;
    const renderer = this.dependencies.createRenderer(
      rendererId,
      record.conversationId,
      panel,
      controller,
      {
        newConversation: () => { void this.newConversation(); },
        draftChanged: (hasDraft) => {
          const entry = this.entries.get(record.conversationId);
          if (entry) entry.hasDraft = hasDraft;
        },
        showHistory: () => { void this.showHistory(record.conversationId); },
        historySelect: (sessionId, agentRunId) => { void this.openHistory(sessionId, agentRunId); },
        mentionQuery: (query) => { void this.sendMentionResults(record.conversationId, query); },
        mentionSelect: (relativePath) => { void this.stageMention(record.conversationId, relativePath); },
        addFile: () => { void this.addPickedContext(record.conversationId, this.dependencies.pickFile); },
        addSelection: () => { void this.addPickedContext(record.conversationId, this.dependencies.pickSelection); },
        contextRemove: (id) => this.entries.get(record.conversationId)?.controller.removeContext(id),
        addImage: () => { void this.addPickedImages(record.conversationId); },
        imageRemove: (id) => this.entries.get(record.conversationId)?.controller.removeImage(id),
        imagePasteStart: (start) => this.startPaste(record.conversationId, start),
        imagePasteChunk: (uploadId, index, bytes) => this.runPaste(() => this.dependencies.pasteChunk?.(uploadId, index, bytes)),
        imagePasteEnd: (uploadId) => { void this.finishPaste(record.conversationId, uploadId); },
        imagePasteCancel: (uploadId) => this.dependencies.pasteCancel?.(uploadId),
        previewDiff: (agentRunId, correlationId) => { void this.previewDiff(record.conversationId, agentRunId, correlationId); },
        acceptDiff: (agentRunId, correlationId) => { void this.acceptDiff(record.conversationId, agentRunId, correlationId); },
        rejectDiff: (agentRunId, correlationId) => { void this.rejectDiff(record.conversationId, agentRunId, correlationId); },
        diffSnapshotChanged: () => this.dependencies.refreshDiffDocuments?.(),
        openFile: (sourcePath) => { void this.openFile(record.conversationId, sourcePath); },
        saveFile: (sourcePath, content) => { void this.saveFile(record.conversationId, sourcePath, content); },
        openInEditor: (sourcePath) => { void this.openInEditor(sourcePath); },
        openFilePicker: () => { void this.openFilePicker(record.conversationId); },
        openCodeAudit: (findingType) => this.dependencies.openCodeAudit?.(findingType),
      },
    );
    const entry: PanelEntry = {
      conversationId: record.conversationId,
      panel,
      controller,
      renderer,
      disposables: [],
      hasDraft: false,
    };
    entry.disposables.push(
      panel.onDidDispose(() => this.panelDisposed(record.conversationId)),
      panel.onDidActivate(() => this.activate(entry)),
    );
    // CLAUDE F-06: one consumer per open panel. The attach renders the shared projection immediately and
    // spawns nothing; the matching detach in disposeEntry is what cancels the shared timer at the last close.
    const health = this.dependencies.health?.attach((view) => controller.setHealth?.(view));
    if (health) entry.disposables.push(health);
    this.entries.set(record.conversationId, entry);
    this.activate(entry);
    panel.setTitle(panelTitle(record));
    if (reveal) panel.reveal();
    await controller.initialize();
    if (serializedView) controller.restoreViewState(serializedView);
    const index = this.sessionIndex.snapshot();
    if (index.error) controller.sessionIndexFailed(index.error);
    else if (index.response) await controller.refreshObserved();
    return record.conversationId;
  }

  protected activate(entry: PanelEntry): void {
    if (!this.entries.has(entry.conversationId)) return;
    this.activeId = entry.conversationId;
    this.state.touch(entry.conversationId);
  }

  private panelDisposed(conversationId: string): void {
    const entry = this.entries.get(conversationId);
    if (!entry) return;
    this.entries.delete(conversationId);
    if (this.activeId === conversationId) this.activeId = undefined;
    this.disposeEntry(entry, !this.shuttingDown);
  }

  protected disposeEntry(entry: PanelEntry, markClosed: boolean): void {
    while (entry.disposables.length) entry.disposables.pop()?.dispose();
    entry.renderer.dispose();
    entry.controller.dispose();
    if (markClosed) this.state.close(entry.conversationId);
  }

  private applySessionIndex(update: SessionIndexUpdate): void {
    if (update.error) {
      for (const entry of this.entries.values()) entry.controller.sessionIndexFailed(update.error);
    } else if (update.response) {
      this.state.reconcileSessionList(update.response);
      for (const entry of this.entries.values()) void entry.controller.refreshObserved();
    }
  }

  private syncTitles(records: readonly PanelMetadata[]): void {
    const byId = new Map(records.map((record) => [record.conversationId, record]));
    for (const entry of this.entries.values()) {
      const record = byId.get(entry.conversationId);
      if (record) entry.panel.setTitle(panelTitle(record));
    }
  }

  /** Publish a controller's persisted run identity immediately instead of waiting for the next index poll. */
  private syncPanelRecords(records: readonly PanelMetadata[]): void {
    this.syncTitles(records);
    for (const record of records) {
      if (record.closedAt !== undefined || !record.sessionId || !record.agentRunId) continue;
      const key = `${record.sessionId}\0${record.agentRunId}`;
      if (this.announcedBindings.has(key)) continue;
      this.announcedBindings.add(key);
      const binding = { conversationId: record.conversationId, sessionId: record.sessionId, agentRunId: record.agentRunId };
      this.pendingBindingRefresh.set(key, binding);
      try {
        this.dependencies.sessionBound?.(binding);
      } catch (error) {
        this.dependencies.contextError?.(error);
      }
    }
    if (this.pendingBindingRefresh.size > 0 && !this.bindingRefreshPromise) {
      const operation = this.refreshAcceptedBindings().finally(() => {
        if (this.bindingRefreshPromise === operation) this.bindingRefreshPromise = undefined;
        if (this.pendingBindingRefresh.size > 0) this.syncPanelRecords(this.state.records());
      });
      this.bindingRefreshPromise = operation;
    }
  }

  /** A shared in-flight poll may predate acceptance; retry once only when it omitted the accepted identity. */
  private async refreshAcceptedBindings(): Promise<void> {
    const requested = [...this.pendingBindingRefresh.entries()];
    let update = await this.sessionIndex.refresh();
    if (requested.some(([, binding]) => !sessionIndexContains(update, binding))) update = await this.sessionIndex.refresh();
    for (const [key] of requested) this.pendingBindingRefresh.delete(key);
  }

  private async sendMentionResults(conversationId: string, query: string): Promise<void> {
    const entry = this.entries.get(conversationId);
    if (!entry || !entry.controller.supportsGovernedContext() || !this.dependencies.findMentions) return;
    try {
      const paths = await this.dependencies.findMentions(query);
      if (!this.entries.has(conversationId)) return;
      void entry.renderer.postMessage({
        type: "mentionResults",
        query,
        items: paths.slice(0, 50).map((path) => ({ path, label: path })),
      });
    } catch (error) {
      this.dependencies.contextError?.(error);
    }
  }

  private async stageMention(conversationId: string, relativePath: string): Promise<boolean> {
    if (!this.dependencies.stageMention) return false;
    try {
      return this.entries.get(conversationId)?.controller.addContext(await this.dependencies.stageMention(relativePath)) ?? false;
    } catch (error) {
      this.dependencies.contextError?.(error);
      return false;
    }
  }

  protected async addPickedContext(
    conversationId: string,
    picker: (() => Promise<StagedContext | undefined>) | undefined,
  ): Promise<boolean> {
    const entry = this.entries.get(conversationId);
    if (!entry || !picker) return false;
    // UIX-012/016/020 staging gate: the controller predicate is permissive before discovery/selection
    // and refuses only when the selected discovered capability explicitly advertises no governed context.
    if (!entry.controller.supportsGovernedContext()) {
      this.dependencies.contextError?.(Object.assign(
        new Error("Governed context is unavailable for the selected engine"),
        { code: "DENIED_CONTEXT_UNSUPPORTED" },
      ));
      return false;
    }
    try {
      const item = await picker();
      return item ? entry.controller.addContext(item) : false;
    } catch (error) {
      this.dependencies.contextError?.(error);
      return false;
    }
  }

  protected async addPickedImages(conversationId: string): Promise<boolean> {
    const entry = this.entries.get(conversationId);
    if (!entry || !this.dependencies.pickImages) return false;
    if (!entry.controller.supportsImages()) {
      this.dependencies.contextError?.(Object.assign(new Error("Image attachments are unavailable for the selected engine"), {
        code: "DENIED_ATTACHMENT_UNSUPPORTED",
      }));
      return false;
    }
    try {
      const images = await this.dependencies.pickImages(Math.max(0, ChatPanelManagerBase.MAX_IMAGES - entry.controller.imageCount()));
      return images.reduce((accepted, image) => entry.controller.addImage(image) || accepted, false);
    } catch (error) {
      this.dependencies.contextError?.(error);
      return false;
    }
  }

  private runPaste(action: () => void): void {
    try {
      action();
    } catch (error) {
      this.dependencies.contextError?.(error);
    }
  }

  private startPaste(conversationId: string, start: PasteStart): void {
    const controller = this.entries.get(conversationId)?.controller;
    if (!controller?.supportsImages() || controller.imageCount() >= ChatPanelManagerBase.MAX_IMAGES) {
      this.dependencies.pasteCancel?.(start.uploadId);
      return;
    }
    this.runPaste(() => this.dependencies.pasteStart?.(start));
  }

  private async finishPaste(conversationId: string, uploadId: string): Promise<void> {
    try {
      const image = await this.dependencies.pasteFinish?.(uploadId);
      const controller = this.entries.get(conversationId)?.controller;
      if (image && controller?.supportsImages() && controller.imageCount() < ChatPanelManagerBase.MAX_IMAGES) controller.addImage(image);
    } catch (error) {
      this.dependencies.contextError?.(error);
    }
  }

  /** Resolve a requested or active panel's pending diff before invoking a shared diff action. */
  protected async withDiff(
    conversationId: string | undefined,
    agentRunId: string | undefined,
    correlationId: string | undefined,
    action: (entry: PanelEntry, approval: PendingDiffApproval) => Promise<boolean>,
  ): Promise<boolean> {
    const id = conversationId ?? this.activeId;
    const entry = id ? this.entries.get(id) : undefined;
    const approval = entry?.controller.pendingDiff(agentRunId, correlationId);
    if (!entry || !approval) {
      this.dependencies.diffError?.(new Error("No active pending negotiated diff"));
      return false;
    }
    return action(entry, approval);
  }
}
