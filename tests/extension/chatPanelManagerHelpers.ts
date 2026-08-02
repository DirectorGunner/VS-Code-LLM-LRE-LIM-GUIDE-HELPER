/** Shared fakes and harness for the ChatPanelManagerCore test family (chatPanelManager.test.ts). */

import assert from "node:assert/strict";

import {
  ChatPanelManagerCore,
  EditorPanelPort,
  ManagedController,
  ManagedRenderer,
  PanelManagerDependencies,
  RendererActions,
} from "../../extension/src/chatPanelManager";
import type { WorkspaceHealthView } from "../../extension/src/healthProjection";
import { PanelMemento, PanelStateStore, WorkspaceMemento } from "../../extension/src/panelState";
import { SessionIndex, SessionListClient } from "../../extension/src/sessionIndex";
import type { ConversationSnapshot, HostToWebview } from "../../extension/src/webviewProtocol";
import type { StagedContext } from "../../extension/src/contextStager";
import type { StagedImage } from "../../extension/src/imageStager";

export class MemoryWorkspace implements WorkspaceMemento {
  readonly values = new Map<string, unknown>();
  get<T>(key: string, defaultValue?: T): T | undefined {
    const value = this.values.has(key) ? this.values.get(key) : defaultValue;
    return value === undefined ? undefined : structuredClone(value) as T;
  }
  update(key: string, value: unknown): PromiseLike<void> {
    if (value === undefined) this.values.delete(key);
    else this.values.set(key, structuredClone(value));
    return Promise.resolve();
  }
}

export class ListClient implements SessionListClient {
  calls = 0;
  pollCalls = 0;
  historyCalls = 0;
  response: Record<string, unknown> | Error = { status: "OK", sessions: [] };
  readonly responses: Array<Record<string, unknown> | Error> = [];
  pollList(): Promise<Record<string, unknown>> {
    this.pollCalls += 1;
    return this.read();
  }
  list(): Promise<Record<string, unknown>> {
    this.historyCalls += 1;
    return this.read();
  }
  private async read(): Promise<Record<string, unknown>> {
    this.calls += 1;
    const response = this.responses.shift() ?? this.response;
    if (response instanceof Error) throw response;
    return response;
  }
}

export class FakePanel implements EditorPanelPort {
  title = "";
  reveals = 0;
  disposed = false;
  private readonly disposeListeners = new Set<() => void>();
  private readonly activeListeners = new Set<() => void>();

  reveal(): void { this.reveals += 1; }
  dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    for (const listener of this.disposeListeners) listener();
  }
  setTitle(title: string): void { this.title = title; }
  onDidDispose(listener: () => void) {
    this.disposeListeners.add(listener);
    return { dispose: () => this.disposeListeners.delete(listener) };
  }
  onDidActivate(listener: () => void) {
    this.activeListeners.add(listener);
    return { dispose: () => this.activeListeners.delete(listener) };
  }
  activate(): void { for (const listener of this.activeListeners) listener(); }
}

export class FakeController implements ManagedController {
  initialized = 0;
  refreshed = 0;
  sharedCapabilityReloads = 0;
  failures: string[] = [];
  disposed = false;
  queued: string[] = [];
  banner: { message: string; code?: string } | undefined;
  refreshBanner: { message: string; code?: string } | undefined;
  composerEnvelope: string | undefined;
  contexts: StagedContext[] = [];
  images: StagedImage[] = [];
  activeSession = false;
  historyOpens: Array<[string, string, "driven" | "observed"]> = [];
  handled: import("../../extension/src/webviewProtocol").WebviewToHost[] = [];
  envelopeOrder: string[] = [];
  selectedEngine = "local_llm";

  constructor(
    readonly conversationId: string,
    readonly memento: PanelMemento,
    private readonly claudeOnlyAttachments = false,
  ) {}

  async initialize(): Promise<void> { this.initialized += 1; }
  async refreshObserved(): Promise<void> { this.refreshed += 1; }
  sessionIndexFailed(error: Error): void { this.failures.push(error.message); }
  dispose(): void { this.disposed = true; }
  supportsGovernedContext(): boolean { return !this.claudeOnlyAttachments || this.selectedEngine === "claude"; }
  addContext(item: StagedContext): boolean {
    this.envelopeOrder.push("context");
    if (!this.supportsGovernedContext()) return false;
    this.contexts.push(item);
    return true;
  }
  removeContext(id: string): void { this.contexts = this.contexts.filter((item) => item.ref.id !== id); }
  contextCount(): number { return this.contexts.length; }
  supportsImages(): boolean { return !this.claudeOnlyAttachments || this.selectedEngine === "claude"; }
  addImage(item: StagedImage): boolean {
    this.envelopeOrder.push("image");
    if (!this.supportsImages()) return false;
    this.images.push(item);
    return true;
  }
  removeImage(id: string): void { this.images = this.images.filter((item) => item.ref.id !== id); }
  imageCount(): number { return this.images.length; }
  pendingDiff(): undefined { return undefined; }
  markDiffCorrupt(): void {}
  async resolveDiff(): Promise<boolean> { return false; }
  isGenuinelyEmpty(): boolean { return !this.activeSession && this.contexts.length === 0 && this.images.length === 0 && this.queued.length === 0; }
  async openHistoryConversation(sessionId: string, agentRunId: string, controller: "driven" | "observed"): Promise<void> {
    this.activeSession = true;
    this.historyOpens.push([sessionId, agentRunId, controller]);
  }
  async handle(message: import("../../extension/src/webviewProtocol").WebviewToHost): Promise<void> {
    this.handled.push(message);
    if (message.type === "refreshCapabilities") this.banner = this.refreshBanner;
    if (message.type === "profileChange") {
      this.envelopeOrder.push("profileChange");
      this.selectedEngine = message.engine;
    }
  }
  restoreViewState(): void {}
  setEnvironment(): void {}
  /** Every shared health projection this controller was handed; a per-panel read would show up as extra reads. */
  readonly healthViews: WorkspaceHealthView[] = [];
  setHealth(view: WorkspaceHealthView): void { this.healthViews.push(view); }
  async reloadCapabilitiesFromSharedRuntime(): Promise<void> { this.sharedCapabilityReloads += 1; }
  statusFeeds: Array<{ steps: readonly import("../../extension/src/webviewProtocol").StatusFeedStep[]; reset: boolean }> = [];
  ingestStatusFeed(steps: readonly import("../../extension/src/webviewProtocol").StatusFeedStep[], reset = false): void {
    this.statusFeeds.push({ steps, reset });
  }
  writerConflict(envelope: string): void {
    this.composerEnvelope = envelope;
    this.banner = { message: "Workspace writer is busy", code: "DENIED_WORKSPACE_WRITER_BUSY" };
  }
  snapshot(): ConversationSnapshot {
    return {
      root: { available: true, source: "seeded" },
      connection: { state: "connected", changedAt: 0 },
      view: { screen: "chat" },
      capabilities: [],
      selectedEngine: "local_llm",
      selectedProfile: { permission_mode: "plan", auth_mode: "none" },
      selectorsLocked: false,
      conversation: null,
      conversations: [],
      transcript: [],
      timeline: [],
      cards: [],
      approvals: [],
      followUpQueue: {
        items: this.queued.map((preview, index) => ({ id: String(index), preview, dispatching: false })),
        paused: false,
      },
      observedSessions: [],
      history: { entries: [], truncated: false },
      workflows: { available: false, refreshing: false, routes: {}, items: [] },
      auditOutput: { available: false, enabled: false, items: [], revisionItems: [], pendingGates: [] },
      contextChips: this.contexts.map((item) => ({
        id: item.ref.id, kind: item.ref.kind, label: item.label, sourcePath: item.ref.source_path, bytes: item.bytes,
      })),
      imageChips: this.images.map((item) => ({
        id: item.ref.id, label: item.label, bytes: item.ref.bytes, mediaType: item.ref.media_type, sha256: item.ref.sha256,
      })),
      turnStop: { state: "idle", enabled: false },
      pendingPrompt: false,
      ...(this.banner ? { banner: this.banner } : {}),
    };
  }
}

export class FakeRenderer implements ManagedRenderer {
  disposed = false;
  focusCount = 0;
  readonly messages: HostToWebview[] = [];

  constructor(
    readonly id: string,
    readonly conversationId: string,
    readonly controller: FakeController,
    readonly actions: RendererActions,
  ) {}

  focusInput(): void { this.focusCount += 1; }
  postMessage(message: HostToWebview): void { this.messages.push(message); }
  dispose(): void { this.disposed = true; }
  newConversation(): void { this.actions.newConversation(); }
  draft(hasDraft: boolean): void { this.actions.draftChanged(hasDraft); }
  writerConflict(envelope: string): void { this.controller.writerConflict(envelope); }
  openFile(sourcePath: string): void { this.actions.openFile(sourcePath); }
  saveFile(sourcePath: string, content: string): void { this.actions.saveFile(sourcePath, content); }
  openInEditor(sourcePath: string): void { this.actions.openInEditor(sourcePath); }
  openFilePicker(): void { this.actions.openFilePicker(); }
}

export interface Harness {
  workspace: MemoryWorkspace;
  state: PanelStateStore;
  list: ListClient;
  index: SessionIndex;
  manager: ChatPanelManagerCore;
  panels: FakePanel[];
  controllers: FakeController[];
  renderers: FakeRenderer[];
  bindings: Array<{ conversationId: string; sessionId: string; agentRunId: string }>;
  setAllowLoss(value: boolean): void;
}

export function harness(options: {
  listResponse?: Record<string, unknown> | Error;
  claudeOnlyAttachments?: boolean;
  readFile?: PanelManagerDependencies["readFile"];
  writeFile?: PanelManagerDependencies["writeFile"];
  openInEditor?: PanelManagerDependencies["openInEditor"];
  pickFileForViewer?: PanelManagerDependencies["pickFileForViewer"];
  previewUrls?: PanelManagerDependencies["previewUrls"];
  pickFile?: PanelManagerDependencies["pickFile"];
  contextError?: PanelManagerDependencies["contextError"];
  health?: PanelManagerDependencies["health"];
} = {}): Harness {
  const workspace = new MemoryWorkspace();
  let id = 0;
  let clock = 1_000;
  const state = new PanelStateStore(workspace, () => `conversation-${++id}`, () => ++clock);
  const list = new ListClient();
  if (options.listResponse) list.response = options.listResponse;
  const index = new SessionIndex(list);
  const panels: FakePanel[] = [];
  const controllers: FakeController[] = [];
  const renderers: FakeRenderer[] = [];
  const bindings: Array<{ conversationId: string; sessionId: string; agentRunId: string }> = [];
  let allowLoss = true;
  const dependencies: PanelManagerDependencies = {
    createPanel: () => {
      const panel = new FakePanel();
      panels.push(panel);
      return panel;
    },
    createController: (conversationId, memento) => {
      const controller = new FakeController(conversationId, memento, options.claudeOnlyAttachments === true);
      controllers.push(controller);
      return controller;
    },
    createRenderer: (rendererId, conversationId, _panel, controller, actions) => {
      const renderer = new FakeRenderer(rendererId, conversationId, controller as FakeController, actions);
      renderers.push(renderer);
      return renderer;
    },
    confirmLoss: async () => allowLoss,
    sessionBound: (binding) => bindings.push(binding),
    ...(options.readFile ? { readFile: options.readFile } : {}),
    ...(options.writeFile ? { writeFile: options.writeFile } : {}),
    ...(options.openInEditor ? { openInEditor: options.openInEditor } : {}),
    ...(options.pickFileForViewer ? { pickFileForViewer: options.pickFileForViewer } : {}),
    ...(options.previewUrls ? { previewUrls: options.previewUrls } : {}),
    ...(options.pickFile ? { pickFile: options.pickFile } : {}),
    ...(options.contextError ? { contextError: options.contextError } : {}),
    ...(options.health ? { health: options.health } : {}),
  };
  return {
    workspace,
    state,
    list,
    index,
    manager: new ChatPanelManagerCore(state, index, dependencies),
    panels,
    controllers,
    renderers,
    bindings,
    setAllowLoss: (value) => { allowLoss = value; },
  };
}

/** Await a fire-and-forget manager effect by its observable postcondition. */
export async function settleUntil(predicate: () => boolean): Promise<void> {
  for (let index = 0; index < 100; index += 1) {
    if (predicate()) return;
    await Promise.resolve();
  }
  assert.fail("manager effect did not settle");
}

export function fileContextForManager(id: string): StagedContext {
  return { ref: { id, kind: "file", source_path: "README.md" }, label: "README.md", bytes: 10, tokensEstimate: 3, absolutePath: `/abs/${id}.md` };
}
