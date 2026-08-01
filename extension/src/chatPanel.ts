/** VS Code adapter for the pure multi-panel registry. */

import * as vscode from "vscode";
import * as path from "node:path";
import { randomUUID } from "node:crypto";

import {
  ChatPanelManagerCore,
  DisposablePort,
  EditorPanelPort,
  PanelManagerDependencies,
} from "./chatPanelManager";
import { ChatRenderer } from "./chatRenderer";
import { artifactRoot } from "./artifactStore";
import { ControllerEnvironment, ControllerPrompts, ConversationController, ConversationSettingsPort, EnsureEngine, SnapshotCapabilityReader } from "./conversationController";
import { ContextLimitsConfig, ContextStageError, ContextStager, StagedContext } from "./contextStager";
import { ImageChunkAssembler, ImageStager } from "./imageStager";
import { KaizenDiffProvider } from "./diffProvider";
import { MentionIndex, normalizeRelativePath, runGitList } from "./mentionIndex";
import { PanelStateStore } from "./panelState";
import { RequestFn, SessionClient } from "./sessionClient";
import { SessionIndex } from "./sessionIndex";
import { SessionReadClient } from "./sessionReadClient";
import { DaemonUnreachable } from "./protocol";
import { PreviewServer } from "./previewServer";
import type { RootContext } from "./rootContext";
import type { StatusFeedStep } from "./webviewProtocol";
import { UI_TEXT } from "./uiText";
import { sanitizeComposerProfileName, type ComposerProfileAuthMode } from "./composerControlChart";
import { ComposerProfileStoreClient } from "./composerProfileStoreClient";
import { composerProfileTransferHandler } from "./composerProfileTransfer";
import type { ExecutableAuthority } from "./workspaceTrust";
import { createSchemaWarningReader } from "./schemaWarnings";
import { createVectorDataWarningReader } from "./vectorDataWarnings";
import { createCodeAuditStatusReader } from "./codeAuditStatus";
import { CodeAuditPanel } from "./codeAuditPanel";
import { WorkspaceHealthProjection } from "./healthProjection";

export class ChatPanelManager implements vscode.Disposable, vscode.WebviewPanelSerializer {
  static readonly viewType = "kaizenChat.popout";

  private readonly core: ChatPanelManagerCore;
  private lastTextEditor: vscode.TextEditor | undefined;
  /** D21 turn-starting engine guard, wired after construction; each controller reads it lazily. */
  private ensureEngine: EnsureEngine | undefined;
  /** UIX-077 (amended): the workspace-scoped loopback preview service, started lazily on the first HTML view. */
  private previewServer: PreviewServer | undefined;
  /** The window's one health projection, kept so the daemon poll can hand it the derived-vector plane. */
  private readonly health: WorkspaceHealthProjection | undefined;

  constructor(
    context: vscode.ExtensionContext,
    rootContext: RootContext,
    sessionIndex: SessionIndex,
    prompts: ControllerPrompts,
    environment: ControllerEnvironment,
    sessionRequest: RequestFn,
    /** UIX-092: the activation's one executable trust gate; every launcher below goes through it. */
    executableAuthority: ExecutableAuthority,
    sessionBound?: PanelManagerDependencies["sessionBound"],
    snapshotCapabilities?: SnapshotCapabilityReader,
    sessionReads?: SessionReadClient,
  ) {
    const workspaceRoot = rootContext.workspaceRoot;
    const kaizenRoot = rootContext.kaizenRoot;
    const state = new PanelStateStore(context.workspaceState);
    // UIX-019/020: read the two user settings live so a change lands on the next snapshot; the resolver
    // ignores malformed / below-floor limit values, so the raw configuration object is passed straight through.
    const settings: ConversationSettingsPort = {
      language: () => vscode.workspace.getConfiguration("kaizen").get<string>("language", "en"),
      contextLimits: () => vscode.workspace.getConfiguration("kaizen").get<ContextLimitsConfig>("contextLimits", {}),
    };
    // UIX-092: these four read paths used to resolve an interpreter each, from the workspace-merged
    // setting accessor. They now take it from the activation's single gate, so an untrusted workspace
    // gets no interpreter and a workspace-scoped `kaizen.pythonPath` cannot select one.
    const python = () => executableAuthority.interpreter("kaizen.py");
    const composerProfileStore = kaizenRoot && workspaceRoot
      ? new ComposerProfileStoreClient(kaizenRoot, workspaceRoot, python)
      : undefined;
    // CLAUDE F-06 / CODEX E-01: the two status readers are owned here once for the whole window. Panels
    // attach to the projection and render it; none of them holds a reader, so opening a second chat costs
    // no second Q11/Q12 subprocess.
    const health = kaizenRoot && workspaceRoot
      ? new WorkspaceHealthProjection({
        workspaceRoot,
        readVectorDataWarnings: createVectorDataWarningReader(kaizenRoot, python),
        // ARC-067 schema conditions travel their own reader over K2, so the Bell renders one list
        // while each condition still comes from the authority that owns the fact (UIX-063).
        readSchemaWarnings: createSchemaWarningReader(kaizenRoot, python),
        readCodeAuditStatus: createCodeAuditStatusReader(kaizenRoot, python),
      })
      : undefined;
    this.health = health;
    if (health) context.subscriptions.push({ dispose: () => health.dispose() });
    const codeAuditPanel = kaizenRoot && workspaceRoot
      ? new CodeAuditPanel(
        context.extensionUri,
        kaizenRoot,
        workspaceRoot,
        python,
        // The Code Audit tab must pair its own status with the findings page it reads (readConsistentSnapshot
        // compares last-complete run ids), so it keeps that read — but it hands the result to the shared
        // projection instead of making every open chat spawn another Q11 of its own.
        (status) => health?.ingestCodeAuditStatus(status),
      )
      : undefined;
    if (codeAuditPanel) context.subscriptions.push(codeAuditPanel);
    const manageComposerProfileTransfer = composerProfileStore && workspaceRoot
      ? composerProfileTransferHandler(composerProfileStore, workspaceRoot)
      : undefined;
    const pickComposerChoice: NonNullable<ControllerEnvironment["pickComposerChoice"]> = async (request) => {
      const selected = await vscode.window.showQuickPick(
        request.items.map((item) => ({
          label: item.label,
          ...(item.unavailable ? { description: "Unavailable" } : {}),
          detail: item.title,
          value: item.value,
          picked: item.value === request.selectedValue,
        })),
        { title: request.title, placeHolder: `Search all ${request.control === "service" ? "Services" : "Models"}`, matchOnDescription: true, matchOnDetail: true, ignoreFocusOut: true },
      );
      return selected?.value;
    };
    const promptComposerProfile: NonNullable<ControllerEnvironment["promptComposerProfile"]> = async (request) => {
      const name = await vscode.window.showInputBox({
        title: `New ${request.serviceLabel} Profile`,
        prompt: "Enter a short Profile name. Control and invisible characters are removed before storage.",
        placeHolder: "Work, Personal, API client A",
        ignoreFocusOut: true,
        validateInput: (value) => sanitizeComposerProfileName(value) ? undefined : "Enter a visible Profile name",
      });
      if (name === undefined) return undefined;
      let authMode: ComposerProfileAuthMode | undefined = request.authModes[0];
      if (request.authModes.length > 1) {
        const selected = await vscode.window.showQuickPick(
          request.authModes.map((mode) => ({ label: mode === "api-key" ? "API key" : "Subscription", value: mode })),
          { title: `Authentication for ${sanitizeComposerProfileName(name)}`, placeHolder: "Select how this Profile authenticates", ignoreFocusOut: true },
        );
        authMode = selected?.value;
      }
      return authMode ? { name, authMode } : undefined;
    };
    const stager = workspaceRoot ? new ContextStager(workspaceRoot) : undefined;
    const imageStager = workspaceRoot ? new ImageStager(workspaceRoot) : undefined;
    const imageAssembler = imageStager ? new ImageChunkAssembler(imageStager) : undefined;
    const diffProvider = workspaceRoot ? new KaizenDiffProvider(workspaceRoot) : undefined;
    if (diffProvider) context.subscriptions.push(diffProvider, vscode.workspace.registerTextDocumentContentProvider(KaizenDiffProvider.scheme, diffProvider));
    const imageCacheRoot = workspaceRoot ? vscode.Uri.file(artifactRoot(workspaceRoot, "images")) : undefined;
    const mentions = workspaceRoot ? new MentionIndex(workspaceRoot, async () => {
      const uris = await vscode.workspace.findFiles("**/*", undefined, 50);
      return uris.flatMap((uri) => {
        const relative = normalizeRelativePath(path.relative(workspaceRoot, uri.fsPath));
        return relative ? [relative] : [];
      });
    // UIX-092: `git` is an executable action even though it is not the interpreter, so the mention
    // index passes the same central gate. A refusal falls through to the vscode.workspace.findFiles
    // fallback above, which starts no process.
    }, (cwd) => { executableAuthority.assert("git ls-files"); return runGitList(cwd); }) : undefined;
    this.lastTextEditor = vscode.window.activeTextEditor;
    context.subscriptions.push(vscode.window.onDidChangeActiveTextEditor((editor) => {
      if (editor?.document.uri.scheme === "file") this.lastTextEditor = editor;
    }));
    const stageRelative = (relativePath: string) => {
      if (!stager || !workspaceRoot) throw new ContextStageError("DENIED_WORKSPACE_UNAVAILABLE", "Open a workspace before adding context");
      return stager.file(`context-${randomUUID()}`, path.resolve(workspaceRoot, relativePath));
    };
    /** Open one native picker; workspace files stage directly and explicit external choices import a copy. */
    const pickFile = async (): Promise<StagedContext | undefined> => {
      if (!stager || !workspaceRoot) throw new ContextStageError("DENIED_WORKSPACE_UNAVAILABLE", "Open a workspace before adding context");
      const selected = await vscode.window.showOpenDialog({
        canSelectFiles: true,
        canSelectFolders: false,
        canSelectMany: false,
        defaultUri: vscode.Uri.file(workspaceRoot),
        title: UI_TEXT.dialogs.addFileContext,
      });
      const uri = selected?.[0];
      if (!uri) return undefined;
      if (uri.scheme !== "file") {
        throw new ContextStageError("DENIED_CONTEXT_IMPORT_SOURCE", UI_TEXT.dialogs.externalFile.filesystemOnly);
      }
      const contextId = `context-${randomUUID()}`;
      if (stager.isWorkspacePath(uri.fsPath)) return stager.file(contextId, uri.fsPath);
      const importAction = UI_TEXT.dialogs.externalFile.importAction;
      const choice = await vscode.window.showWarningMessage(
        UI_TEXT.dialogs.externalFile.confirm(uri.fsPath, workspaceRoot),
        { modal: true },
        importAction,
      );
      if (choice !== importAction) return undefined;
      const destination = await vscode.window.showSaveDialog({
        defaultUri: vscode.Uri.file(await stager.suggestImportDestination(uri.fsPath)),
        title: UI_TEXT.dialogs.externalFile.saveTitle,
        saveLabel: UI_TEXT.dialogs.externalFile.saveLabel,
      });
      if (!destination) return undefined;
      if (destination.scheme !== "file") {
        throw new ContextStageError("DENIED_CONTEXT_IMPORT_DESTINATION", UI_TEXT.dialogs.externalFile.filesystemOnly);
      }
      return stager.importFile(contextId, uri.fsPath, destination.fsPath);
    };
    const pickSelection = async (): Promise<StagedContext | undefined> => {
      const editor = vscode.window.activeTextEditor?.document.uri.scheme === "file"
        ? vscode.window.activeTextEditor
        : this.lastTextEditor;
      if (!editor || editor.document.uri.scheme !== "file") {
        throw new ContextStageError("DENIED_CONTEXT_SELECTION_REQUIRED", "Open a workspace text editor and select text first");
      }
      const selection = editor.selection;
      if (selection.isEmpty) {
        throw new ContextStageError("DENIED_CONTEXT_SELECTION_REQUIRED", "Select text before adding selection context");
      }
      if (!stager) throw new ContextStageError("DENIED_WORKSPACE_UNAVAILABLE", "Open a workspace before adding context");
      return stager.selection(
        `context-${randomUUID()}`,
        editor.document.uri.fsPath,
        {
          start: { line: selection.start.line, character: selection.start.character },
          end: { line: selection.end.line, character: selection.end.character },
        },
        editor.document.getText(selection),
      );
    };
    /** Resolve a surfaced viewer path strictly inside the workspace root; reject traversal and workspace-less hosts. */
    const resolveWorkspaceFile = (sourcePath: string): vscode.Uri => {
      if (!workspaceRoot) throw new ContextStageError("DENIED_WORKSPACE_UNAVAILABLE", "Open a workspace before viewing files");
      const resolved = path.resolve(workspaceRoot, sourcePath);
      const relative = path.relative(workspaceRoot, resolved);
      if (relative === "" || relative.startsWith("..") || path.isAbsolute(relative)) {
        throw new ContextStageError("DENIED_PATH", "The file is outside the workspace");
      }
      return vscode.Uri.file(resolved);
    };
    /** Read a surfaced workspace file as UTF-8 text plus its absolute path for the UIX-077 faithful frame. */
    const readFile = async (sourcePath: string): Promise<{ label: string; content: string; fsPath: string }> => {
      const uri = resolveWorkspaceFile(sourcePath);
      const bytes = await vscode.workspace.fs.readFile(uri);
      return { label: path.basename(uri.fsPath), content: Buffer.from(bytes).toString("utf-8"), fsPath: uri.fsPath };
    };
    /** Persist the raw viewer buffer to the surfaced workspace file as UTF-8 text; return its absolute path. */
    const writeFile = async (sourcePath: string, content: string): Promise<{ fsPath: string }> => {
      const uri = resolveWorkspaceFile(sourcePath);
      await vscode.workspace.fs.writeFile(uri, Buffer.from(content, "utf-8"));
      return { fsPath: uri.fsPath };
    };
    /** Open a surfaced workspace file in the host editor (UIX-075). */
    const openInEditor = async (sourcePath: string): Promise<void> => {
      const uri = resolveWorkspaceFile(sourcePath);
      await vscode.window.showTextDocument(uri, { preview: false });
    };
    /**
     * UIX-077 (amended): lazily bind the loopback preview service on the first HTML view and resolve the
     * token-guarded URL for the workspace-relative file plus its directory base for relative Markdown images.
     * The service confines resolution to the workspace root itself, independent of the host path check above.
     */
    const previewUrls = async (sourcePath: string): Promise<{ previewUri: string; previewBaseUri: string }> => {
      if (!workspaceRoot) throw new ContextStageError("DENIED_WORKSPACE_UNAVAILABLE", "Open a workspace before viewing files");
      // Re-validate containment so a traversal path never reaches the server's URL builder unchecked.
      resolveWorkspaceFile(sourcePath);
      if (!this.previewServer) this.previewServer = new PreviewServer({ workspaceRoot });
      await this.previewServer.start();
      const relative = normalizeRelativePath(path.relative(workspaceRoot, path.resolve(workspaceRoot, sourcePath)));
      if (!relative) throw new ContextStageError("DENIED_PATH", "The file is outside the workspace");
      const previewUri = this.previewServer.urlFor(relative);
      const directory = relative.includes("/") ? relative.slice(0, relative.lastIndexOf("/")) : "";
      const previewBaseUri = directory ? `${this.previewServer.urlFor(directory)}/` : `${this.previewServer.origin}/${this.previewServer.token}/`;
      return { previewUri, previewBaseUri };
    };
    /** Open one native file picker rooted at the workspace for the viewer; cancellation presents nothing (UIX-076, UIX-012). */
    const pickFileForViewer = async (): Promise<{ sourcePath: string; label: string } | undefined> => {
      if (!workspaceRoot) throw new ContextStageError("DENIED_WORKSPACE_UNAVAILABLE", "Open a workspace before viewing files");
      const selected = await vscode.window.showOpenDialog({
        canSelectFiles: true,
        canSelectFolders: false,
        canSelectMany: false,
        defaultUri: vscode.Uri.file(workspaceRoot),
        title: UI_TEXT.dialogs.openFileInViewer,
      });
      const uri = selected?.[0];
      if (!uri) return undefined;
      const relative = normalizeRelativePath(path.relative(workspaceRoot, uri.fsPath));
      if (!relative) throw new ContextStageError("DENIED_PATH", "The file is outside the workspace");
      return { sourcePath: relative, label: path.basename(uri.fsPath) };
    };
    const dependencies: PanelManagerDependencies = {
      createPanel: (title) => new VsCodePanel(vscode.window.createWebviewPanel(
        ChatPanelManager.viewType,
        title,
        vscode.ViewColumn.Active,
        { enableScripts: true },
      )),
      createController: (_conversationId, memento) => new ConversationController(
        memento,
        (callbacks) => new SessionClient(kaizenRoot ? sessionRequest : (() => Promise.reject(new DaemonUnreachable(rootContext.reason ?? "Kaizen root unavailable"))), callbacks),
        prompts,
        sessionIndex,
        {
          ...environment,
          pickComposerChoice,
          promptComposerProfile,
          ...(environment.loadComposerState
            ? { loadComposerState: environment.loadComposerState }
            : composerProfileStore ? { loadComposerState: () => composerProfileStore.load() } : {}),
          ...(environment.saveComposerState
            ? { saveComposerState: environment.saveComposerState }
            : composerProfileStore ? { saveComposerState: (value) => composerProfileStore.save(value) } : {}),
          ...(environment.manageComposerProfileTransfer
            ? { manageComposerProfileTransfer: environment.manageComposerProfileTransfer }
            : manageComposerProfileTransfer ? { manageComposerProfileTransfer } : {}),
        },
        // D21: read the current engine guard lazily so it can be wired after construction.
        this.ensureEngine ? () => this.ensureEngine!() : undefined,
        settings,
        // ARC-039: daemon-less capability hydration reader (C9), wired only when a Kaizen root resolves.
        kaizenRoot ? snapshotCapabilities : undefined,
        // C8: exact model-I/O transcript and Audit Output reads remain available without waking the daemon.
        kaizenRoot ? sessionReads : undefined,
      ),
      createRenderer: (rendererId, conversationId, panel, controller, actions) => new ChatRenderer(
        rendererId,
        conversationId,
        asVsCodePanel(panel).webview,
        context.extensionUri,
        controller as ConversationController,
        actions,
        imageCacheRoot,
      ),
      confirmLoss: (loss) => prompts.confirmEphemeralLoss?.(loss) ?? Promise.resolve(true),
      ...(mentions ? { findMentions: (query: string) => mentions.search(query) } : {}),
      stageMention: stageRelative,
      pickFile,
      pickSelection,
      contextError: (error) => {
        const code = error && typeof error === "object" && "code" in error && typeof error.code === "string"
          ? ` [${error.code}]`
          : "";
        void vscode.window.showWarningMessage(`${error instanceof Error ? error.message : String(error)}${code}`);
      },
      pickImages: async (remaining) => {
        if (remaining < 1 || !workspaceRoot || !imageStager) return [];
        const selected = await vscode.window.showOpenDialog({
          canSelectFiles: true,
          canSelectFolders: false,
          canSelectMany: remaining > 1,
          defaultUri: vscode.Uri.file(workspaceRoot),
          filters: { Images: ["png", "jpg", "jpeg", "webp", "gif"] },
          title: UI_TEXT.dialogs.addImages(remaining),
        });
        return Promise.all((selected ?? []).slice(0, remaining).map((uri) =>
          imageStager.file(`image-${randomUUID()}`, uri.fsPath)));
      },
      ...(imageAssembler ? {
        pasteStart: (start: import("./imageStager").PasteStart) => imageAssembler.begin(start),
        pasteChunk: (uploadId: string, index: number, bytes: number[]) => imageAssembler.chunk(uploadId, index, bytes),
        pasteFinish: (uploadId: string) => imageAssembler.finish(uploadId, `image-${randomUUID()}`),
        pasteCancel: (uploadId: string) => imageAssembler.cancel(uploadId),
      } : {}),
      ...(diffProvider ? { previewDiff: (approval: import("./conversationController").PendingDiffApproval, isCurrent: () => boolean) => diffProvider.preview({ ...approval, isCurrent }) } : {}),
      confirmMetadataDiff: async (approval) => {
        const count = approval.diff.fileChanges.filter((change) => change.previewMode === "metadata").length;
        const choice = await vscode.window.showWarningMessage(
          `Accept revision ${approval.diff.revision}? ${count} change${count === 1 ? "" : "s"} can only be confirmed by metadata. This accepts the whole request.`,
          { modal: true },
          "Accept whole request",
        );
        return choice === "Accept whole request";
      },
      diffError: (error) => {
        void vscode.window.showWarningMessage(error instanceof Error ? error.message : String(error));
      },
      ...(diffProvider ? { refreshDiffDocuments: () => diffProvider.refreshLifecycle() } : {}),
      ...(sessionBound ? { sessionBound } : {}),
      readFile,
      writeFile,
      openInEditor,
      pickFileForViewer,
      ...(workspaceRoot ? { previewUrls } : {}),
      ...(codeAuditPanel ? { openCodeAudit: (findingType) => codeAuditPanel.open(findingType) } : {}),
      ...(health ? { health } : {}),
    };
    this.core = new ChatPanelManagerCore(state, sessionIndex, dependencies);
  }

  initialize(): Promise<void> {
    return this.core.initialize();
  }

  openOrFocus(): Promise<string> {
    return this.core.openOrFocus();
  }

  newConversation(): Promise<string> {
    return this.core.newConversation();
  }

  showHistory(): Promise<string> {
    return this.core.showHistory();
  }

  addFile(): Promise<boolean> {
    return this.core.addFile();
  }

  addSelection(): Promise<boolean> {
    return this.core.addSelection();
  }

  addImages(): Promise<boolean> {
    return this.core.addImages();
  }

  previewDiff(): Promise<boolean> {
    return this.core.previewDiff();
  }

  acceptDiff(): Promise<boolean> {
    return this.core.acceptDiff();
  }

  rejectDiff(): Promise<boolean> {
    return this.core.rejectDiff();
  }

  reopenClosed(): Promise<string | undefined> {
    return this.core.reopenClosed();
  }

  focusInput(): Promise<string> {
    return this.core.focusInput();
  }

  refreshSessions(): Promise<unknown> {
    return this.core.refreshSessions();
  }

  refreshActiveCapabilities(): Promise<void> {
    return this.core.refreshActiveCapabilities();
  }

  reloadCapabilitySnapshots(): Promise<void> {
    return this.core.reloadCapabilitySnapshots();
  }

  /** UIX-021/UIX-004: ensure the engine and load the freshly probed catalog on the active chat. */
  discoverActiveCapabilities(): Promise<boolean> {
    return this.core.discoverActiveCapabilities();
  }

  /** UIX-035: route the daemon's new deterministic status steps to the active conversation. */
  ingestStatusFeed(steps: readonly StatusFeedStep[], reset = false): void {
    this.core.ingestStatusFeed(steps, reset);
  }

  /**
   * Fold the derived-vector plane off the daemon status the poll already fetched into the shared
   * health projection (ARC-063/UIX-063, task 3.8).
   *
   * The plane's authority is the partitioned integrity report, and this payload is the extension's
   * only copy of it that costs no read: a reader over K1 would run an operator-full scan, which may
   * start a corpus funnel, on every poll tick. `null` when no daemon answered.
   */
  ingestVectorPlane(status: unknown): void {
    this.health?.ingestVectorPlane(status);
  }

  /** Broadcast root/transport state to every open editor tab. */
  setEnvironment(environment: ControllerEnvironment): void { this.core.setEnvironment(environment); }

  /** Wire the D21 turn-starting engine guard; controllers created later read it lazily. */
  setEnsureEngine(ensureEngine: EnsureEngine): void { this.ensureEngine = ensureEngine; }

  /** Flush metadata-only panel persistence before deactivation returns. */
  flush(): Promise<void> { return this.core.flush(); }

  deserializeWebviewPanel(webviewPanel: vscode.WebviewPanel, state: unknown): Promise<void> {
    return this.core.revive(new VsCodePanel(webviewPanel), state).then(() => undefined);
  }

  dispose(): void {
    this.core.dispose();
    // UIX-077 (amended): the loopback listener lives no longer than the chat panels; deactivate disposes this manager.
    this.previewServer?.dispose();
    this.previewServer = undefined;
  }
}

class VsCodePanel implements EditorPanelPort {
  constructor(readonly panel: vscode.WebviewPanel) {}

  reveal(): void {
    this.panel.reveal(this.panel.viewColumn ?? vscode.ViewColumn.Active, true);
  }

  dispose(): void {
    this.panel.dispose();
  }

  setTitle(title: string): void {
    this.panel.title = title;
  }

  onDidDispose(listener: () => void): DisposablePort {
    return this.panel.onDidDispose(listener);
  }

  onDidActivate(listener: () => void): DisposablePort {
    return this.panel.onDidChangeViewState((event) => {
      if (event.webviewPanel.active) listener();
    });
  }
}

function asVsCodePanel(panel: EditorPanelPort): vscode.WebviewPanel {
  if (!(panel instanceof VsCodePanel)) throw new Error("Chat renderer requires a VS Code panel adapter");
  return panel.panel;
}
