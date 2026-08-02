/** Pure registry/lifecycle manager; VS Code panel construction is injected by chatPanel.ts. */

import type { StatusFeedStep } from "./webviewProtocol";
import type { ControllerEnvironment } from "./conversationController";
import { healthInputFingerprint } from "./healthProjection";
import { historyFromSessionList } from "./historyModel";
import type { SessionIndexUpdate } from "./sessionIndex";
import { normalizeSerializedPanelState } from "./conversationViewState";
import { ChatPanelManagerBase } from "./chat-panel-manager-base";
import { errorMessage, fileLabel } from "./chat-panel-manager-support";
import type {
  DisposablePort,
  EditorPanelPort,
  ManagedController,
  PanelEntry,
} from "./chat-panel-manager-types";

export type {
  AcceptedSessionBinding,
  DisposablePort,
  EditorPanelPort,
  ManagedController,
  ManagedRenderer,
  PanelManagerDependencies,
  RendererActions,
} from "./chat-panel-manager-types";

/** Injected conversationId-to-panel registry owning focus, lifecycle, history, and diff routing. */
export class ChatPanelManagerCore extends ChatPanelManagerBase implements DisposablePort {
  /** Coalesce initialization callers; clear a rejected attempt so a later call can retry. */
  initialize(): Promise<void> {
    if (this.initializePromise) return this.initializePromise;
    this.initializePromise = this.initializeNow().catch((error: unknown) => {
      this.initializePromise = undefined;
      throw error;
    });
    return this.initializePromise;
  }

  /** Focus the active tab, newest open tab, or persisted tab in order; create only as a last resort. */
  async openOrFocus(): Promise<string> {
    await this.initialize();
    const current = this.activeId ? this.entries.get(this.activeId) : undefined;
    if (current) {
      current.panel.reveal();
      current.renderer.focusInput();
      return current.conversationId;
    }
    let existing: PanelEntry | undefined;
    for (const entry of this.entries.values()) {
      const order = this.state.get(entry.conversationId)?.order ?? 0;
      const newest = existing ? this.state.get(existing.conversationId)?.order ?? 0 : -1;
      if (!existing || order > newest) existing = entry;
    }
    if (existing) {
      this.activate(existing);
      existing.panel.reveal();
      existing.renderer.focusInput();
      return existing.conversationId;
    }
    const persisted = this.state.openRecords()[0];
    if (persisted) return this.openRecord(persisted, undefined, true);
    return this.newConversation();
  }

  async newConversation(): Promise<string> {
    await this.initialize();
    const record = this.state.create();
    return this.openRecord(record, undefined, true);
  }

  async showHistory(conversationId?: string): Promise<string> {
    await this.initialize();
    // Explicit user action: one bounded CLI-capable read is allowed while automatic polls stay loopback-only.
    await this.sessionIndex.refreshHistory();
    const id = conversationId ?? await this.openOrFocus();
    const entry = this.entries.get(id);
    if (entry) {
      this.activate(entry);
      entry.panel.reveal();
      entry.controller.restoreViewState({ screen: "history" });
    }
    return id;
  }

  async openHistory(sessionId: string, agentRunId: string): Promise<string | undefined> {
    await this.initialize();
    const history = historyFromSessionList(this.sessionIndex.current());
    const selected = history.entries.find((entry) => entry.sessionId === sessionId && entry.agentRunId === agentRunId);
    if (!selected) return undefined;
    const active = this.activeId ? this.entries.get(this.activeId) : undefined;
    const reusable = active && !active.hasDraft && active.controller.isGenuinelyEmpty() ? active : undefined;
    const target = reusable
      ? reusable
      : this.entries.get(await this.newConversation());
    if (!target) return undefined;
    try {
      await target.controller.openHistoryConversation(selected.sessionId, selected.agentRunId, selected.controller);
    } catch (error) {
      this.dependencies.contextError?.(error);
      if (!reusable) target.panel.dispose();
      return undefined;
    }
    this.activate(target);
    target.panel.reveal();
    void target.renderer.postMessage({ type: "showChat" });
    return target.conversationId;
  }

  async addFile(): Promise<boolean> {
    const id = await this.openOrFocus();
    return this.addPickedContext(id, this.dependencies.pickFile);
  }

  async addSelection(): Promise<boolean> {
    const id = await this.openOrFocus();
    return this.addPickedContext(id, this.dependencies.pickSelection);
  }

  async addImages(): Promise<boolean> {
    const id = await this.openOrFocus();
    return this.addPickedImages(id);
  }

  /** Read a surfaced workspace file and deliver its raw bytes, or fail the viewer closed with a visible message. */
  protected async openFile(conversationId: string, sourcePath: string): Promise<void> {
    const entry = this.entries.get(conversationId);
    if (!entry || !this.dependencies.readFile) return;
    try {
      const { label, content } = await this.dependencies.readFile(sourcePath);
      const preview = await this.previewLocation(sourcePath);
      if (!this.entries.has(conversationId)) return;
      void entry.renderer.postMessage({ type: "fileContent", sourcePath, label, content, ...preview });
    } catch (error) {
      void entry.renderer.postMessage({ type: "fileError", sourcePath, message: errorMessage(error) });
    }
  }

  /** Persist the raw viewer buffer, or fail the viewer closed with a visible message. */
  protected async saveFile(conversationId: string, sourcePath: string, content: string): Promise<void> {
    const entry = this.entries.get(conversationId);
    if (!entry || !this.dependencies.writeFile) return;
    try {
      await this.dependencies.writeFile(sourcePath, content);
      const preview = await this.previewLocation(sourcePath);
      if (!this.entries.has(conversationId)) return;
      void entry.renderer.postMessage({ type: "fileContent", sourcePath, label: fileLabel(sourcePath), content, ...preview });
    } catch (error) {
      void entry.renderer.postMessage({ type: "fileError", sourcePath, message: errorMessage(error) });
    }
  }

  /**
   * UIX-077 (amended): resolve the token-guarded loopback URL for the faithful HTML frame and its base
   * for relative Markdown images. A preview failure is not fatal — the viewer shows an inert notice, so a
   * broken server never blanks the panel; content and Markdown source stay usable.
   */
  private async previewLocation(sourcePath: string): Promise<{ previewUri?: string; previewBaseUri?: string }> {
    if (!this.dependencies.previewUrls) return {};
    try {
      return await this.dependencies.previewUrls(sourcePath);
    } catch {
      return {};
    }
  }

  /** Open a surfaced workspace file in the host editor (UIX-075). */
  protected async openInEditor(sourcePath: string): Promise<void> {
    if (!this.dependencies.openInEditor) return;
    try {
      await this.dependencies.openInEditor(sourcePath);
    } catch (error) {
      this.dependencies.contextError?.(error);
    }
  }

  /** Drive the native file dialog and present the chosen workspace file in the viewer; a cancelled dialog is a silent no-op (UIX-076). */
  protected async openFilePicker(conversationId: string): Promise<void> {
    if (!this.dependencies.pickFileForViewer) return;
    let picked: { sourcePath: string; label: string } | undefined;
    try {
      picked = await this.dependencies.pickFileForViewer();
    } catch (error) {
      this.dependencies.contextError?.(error);
      return;
    }
    if (!picked) return;
    const entry = this.entries.get(conversationId);
    if (!entry) return;
    void entry.renderer.postMessage({ type: "openFileInViewer", sourcePath: picked.sourcePath, label: picked.label });
  }

  previewDiff(conversationId?: string, agentRunId?: string, correlationId?: string): Promise<boolean> {
    return this.withDiff(conversationId, agentRunId, correlationId, async (entry, approval) => {
      if (approval.corrupt || !this.dependencies.previewDiff) return false;
      try {
        return await this.dependencies.previewDiff(approval, () => {
          const current = entry.controller.pendingDiff(approval.agentRunId, approval.correlationId);
          return current?.diff.revision === approval.diff.revision &&
            current.diff.snapshotSetSha256 === approval.diff.snapshotSetSha256 && !current.corrupt;
        });
      } catch (error) {
        entry.controller.markDiffCorrupt(approval.agentRunId, approval.correlationId, approval.diff.revision);
        this.dependencies.diffError?.(error);
        return false;
      }
    });
  }

  acceptDiff(conversationId?: string, agentRunId?: string, correlationId?: string): Promise<boolean> {
    return this.withDiff(conversationId, agentRunId, correlationId, async (entry, approval) => {
      if (approval.corrupt) return false;
      const confirmed = approval.diff.metadataConfirmationRequired
        ? await this.dependencies.confirmMetadataDiff?.(approval) === true
        : false;
      if (approval.diff.metadataConfirmationRequired && !confirmed) return false;
      const current = entry.controller.pendingDiff(approval.agentRunId, approval.correlationId);
      if (!current || current.corrupt || current.diff.revision !== approval.diff.revision ||
          current.diff.snapshotSetSha256 !== approval.diff.snapshotSetSha256) return false;
      return entry.controller.resolveDiff(approval.agentRunId, approval.correlationId, "approve", confirmed);
    });
  }

  rejectDiff(conversationId?: string, agentRunId?: string, correlationId?: string): Promise<boolean> {
    return this.withDiff(conversationId, agentRunId, correlationId, (entry, approval) =>
      entry.controller.resolveDiff(approval.agentRunId, approval.correlationId, "deny"));
  }

  /** Revive a validated free id, reopen closed metadata, or allocate a fresh unique record. */
  async revive(panel: EditorPanelPort, serializedState: unknown): Promise<string> {
    await this.initialize();
    const serialized = normalizeSerializedPanelState(serializedState);
    const requestedId = serialized?.conversationId;
    let record = requestedId ? this.state.get(requestedId) : undefined;
    if (!record || this.entries.has(record.conversationId)) {
      record = this.state.create(requestedId);
    } else if (record.closedAt !== undefined) {
      record = this.state.reopen(record.conversationId) ?? record;
    }
    return this.openRecord(record, panel, false, serialized);
  }

  async reopenClosed(): Promise<string | undefined> {
    await this.initialize();
    const record = this.state.recentlyClosed()[0];
    if (!record) return undefined;
    const reopened = this.state.reopen(record.conversationId);
    return reopened ? this.openRecord(reopened, undefined, true) : undefined;
  }

  async focusInput(): Promise<string> {
    const conversationId = await this.openOrFocus();
    this.entries.get(conversationId)?.renderer.focusInput();
    return conversationId;
  }

  async closePanel(conversationId: string): Promise<boolean> {
    const entry = this.entries.get(conversationId);
    if (!entry) return false;
    const queuedCount = entry.controller.snapshot().followUpQueue.items.length;
    const contextCount = entry.controller.contextCount();
    const imageCount = entry.controller.imageCount();
    if ((entry.hasDraft || queuedCount > 0 || contextCount > 0 || imageCount > 0) &&
        !(await this.dependencies.confirmLoss({ hasDraft: entry.hasDraft, queuedCount, contextCount, imageCount }))) {
      return false;
    }
    entry.panel.dispose();
    return true;
  }

  refreshSessions(): Promise<SessionIndexUpdate> {
    return this.sessionIndex.refresh();
  }

  /** Force one active probe, then hydrate every inactive Chat from the resulting shared daemon snapshot. */
  async refreshActiveCapabilities(): Promise<void> {
    const activeId = this.activeId;
    const active = activeId ? this.entries.get(activeId) : undefined;
    if (active) await active.controller.handle({ type: "refreshCapabilities" });
    for (const [conversationId, entry] of this.entries) {
      if (conversationId !== activeId) await entry.controller.reloadCapabilitiesFromSharedRuntime();
    }
  }

  /** Rehydrate every open Chat from the persisted C9 snapshot without starting a provider probe. */
  async reloadCapabilitySnapshots(): Promise<void> {
    for (const entry of this.entries.values()) {
      await entry.controller.reloadCapabilitiesFromSharedRuntime();
    }
  }

  /**
   * UIX-021/UIX-004: after a local runtime proves ready, discover (ensure the on-demand engine, then load
   * the freshly probed catalog) on the active chat so its composer populates with no manual Discover. This
   * routes the engine-ensuring discovery path (not the bare refresh) so a stopped daemon is started to
   * probe and persist the runtime's catalog. Returns true when an active chat took the discovery.
   */
  async discoverActiveCapabilities(): Promise<boolean> {
    const activeId = this.activeId;
    const active = activeId ? this.entries.get(activeId) : undefined;
    if (!active) return false;
    await active.controller.handle({ type: "discoverEngine" });
    for (const [conversationId, entry] of this.entries) {
      if (conversationId !== activeId) await entry.controller.reloadCapabilitiesFromSharedRuntime();
    }
    return true;
  }

  /**
   * UIX-035: forward the daemon's new status steps to the active conversation only. Shared runtime steps
   * (daemon-start / capability-refresh) and this run's turn:<id> steps are the active controller's to fold;
   * inactive tabs do not accrue another conversation's backend trail. reset replays the strip after a seq
   * rewind (daemon restart).
   */
  ingestStatusFeed(steps: readonly StatusFeedStep[], reset = false): void {
    const entry = this.activeId ? this.entries.get(this.activeId) : undefined;
    if (entry) entry.controller.ingestStatusFeed(steps, reset);
  }

  openConversationIds(): string[] {
    return [...this.entries.keys()];
  }

  activeConversationId(): string | undefined {
    return this.activeId;
  }

  controllerFor(conversationId: string): ManagedController | undefined {
    return this.entries.get(conversationId)?.controller;
  }

  /** Broadcast root/transport changes to every open tab without conflating provider readiness. */
  setEnvironment(environment: ControllerEnvironment): void {
    for (const entry of this.entries.values()) entry.controller.setEnvironment(environment);
    // CODEX E-02: setEnvironment no longer starts Q11/Q12 reads. It records the health-relevant part of the
    // new environment, and the shared projection reads only when that part actually moved.
    this.dependencies.health?.observe(healthInputFingerprint(environment));
  }

  /** Wait for metadata-only panel state writes before extension deactivation completes. */
  flush(): Promise<void> { return this.state.flush(); }

  dispose(): void {
    this.shuttingDown = true;
    while (this.subscriptions.length) this.subscriptions.pop()?.dispose();
    for (const entry of this.entries.values()) {
      this.disposeEntry(entry, false);
      entry.panel.dispose();
    }
    this.entries.clear();
    this.activeId = undefined;
  }
}
