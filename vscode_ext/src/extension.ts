/**
 * Activation + command wiring. The extension is a thin controller UI over the
 * supervisor daemon: CONTROL goes through the owner-only loopback ({op,args,token} JSON-lines:
 * approve/steer/attach/orchestrate/status), READS go through kaizen.py --output_json (manage harness
 * status and the session timeline), and every pane↔session binding + replay cursor persists in
 * workspaceState so panes survive a reload.
 */

import * as vscode from "vscode";
import { ChatPanelManager } from "./chatPanel";
import type { ControllerPrompts, ModelRecoveryRequest } from "./conversationController";
import type { LocalRuntimeActivity, StatusFeedStep } from "./webviewProtocol";
import * as path from "path";
import * as protocol from "./protocol";
import { configureProjectPaths, projectWorkingDirectory } from "./projectPaths";
import { SessionClient } from "./sessionClient";
import { SessionIndex } from "./sessionIndex";
import { SessionReadClient } from "./sessionReadClient";
import { DAEMON_READINESS_ATTEMPTS, DAEMON_READINESS_INTERVAL_MS, disposeDaemonTerminal, startDaemonTerminal } from "./startDaemon";
import { DaemonConnectionTracker, waitForDaemonReady } from "./daemonConnection";
import { EngineChildPort, EngineEnsureResult, EngineSupervisor } from "./engineSupervisor";
import { createStopDaemonHandler, FLEET_ENGINE_ACTIVE_MESSAGE, fleetStartRefusedForSilentEngine, StopDaemonOutcome } from "./engineCommands";
import { DaemonPidRecord, DaemonPidStore, adoptPriorDaemon, authenticateEngineIdentity } from "./daemonPidTracker";
import { spawn } from "node:child_process";
import { isValidKaizenRoot, resolveRootContext, resolveRuntimeDevroot, RootContext } from "./rootContext";
import { advanceCursor, Bindings, bindSession, EMPTY_BINDINGS, runtimeRunState, unbindSession } from "./state";
import { ApprovalsProvider, FleetProvider, SessionsProvider, Store } from "./views";
import { UI_TEXT } from "./uiText";
import {
  daemonEnvironment,
  discoverLocalRuntimeProfiles,
  LOCAL_RUNTIME_UI,
  LocalRuntimeCatalog,
  LocalRuntimePlatform,
  LocalRuntimeProfile,
  selectLocalRuntimeProfile,
  validateDevrootGguf,
  verifyRuntimeExecutable,
} from "./localRuntimeProfiles";
import { disposeLocalRuntimeTerminal, isLocalRuntimeRunning, localRuntimeCatalogReady, revealLocalRuntimeTerminal, startLocalRuntimeTerminal, waitForLocalRuntimeReady } from "./localRuntimeTerminal";
import { runStartLocalRuntime } from "./runtimeStartCommand";
import { discoverExtensionRuntimeRegistrations, InstalledExtensionDescriptor } from "./extensionRuntimeRegistrations";
import { localRuntimePlatformOf, localRuntimeProfileOf, logField, logResponseMetadata, rootView } from "./extension-runtime-utils";
import { environmentFingerprint } from "./healthProjection";
import { createModelCatalogController } from "./extension-model-catalog";
import { registerExtensionCommands, type ExtensionReadinessState } from "./command-registrations";
import { ExecutableAuthority, machineScopedSetting } from "./workspaceTrust";

const BINDINGS_KEY = "kaizen.bindings";
const DAEMON_PID_KEY = "kaizen.daemonPid";
/** User-facing Stop Daemon outcomes: every stop surfaces one, never a silent return. */
const STOP_OUTCOME_MESSAGE: Record<StopDaemonOutcome, string> = {
  "stopped-gracefully": "Kaizen daemon stopped.",
  "force-stopped": "Kaizen daemon was stopped immediately.",
  "force-killed": "Kaizen daemon did not stop gracefully; the engine process and any visible daemon terminal were force-stopped.",
  "nothing-found": "No running Kaizen daemon or engine was found to stop.",
};
let activePanels: ChatPanelManager | undefined;

export function activate(context: vscode.ExtensionContext): void {
  const folders = vscode.workspace.workspaceFolders ?? [];
  const activeWorkspaceRoot = vscode.window.activeTextEditor
    ? vscode.workspace.getWorkspaceFolder(vscode.window.activeTextEditor.document.uri)?.uri.fsPath
    : undefined;
  // A saved selection must lie inside DEVROOT itself, so the same DEVROOT checks it here and when the command saves it.
  const selectionDevroot = resolveRuntimeDevroot(null, process.env.DEVROOT);
  const selectedMasterProject = machineScopedSetting(vscode.workspace.getConfiguration("kaizen").inspect<string>("masterProject"));
  const rootContext = resolveRootContext(folders.map((folder) => folder.uri.fsPath), process.env.KAIZEN, selectedMasterProject, selectionDevroot, activeWorkspaceRoot);
  if (rootContext.kaizenRoot && rootContext.workspaceRoot) {
    try { configureProjectPaths(rootContext.kaizenRoot, rootContext.workspaceRoot); } catch (error) {
      rootContext.kaizenRoot = null;
      rootContext.source = "unavailable";
      rootContext.reason = String(error instanceof Error ? error.message : error);
    }
  }
  const root = rootContext.kaizenRoot;
  const workspaceRoot = rootContext.workspaceRoot;
  const runtimeDevroot = resolveRuntimeDevroot(root, process.env.DEVROOT);
  const logs = vscode.window.createOutputChannel("Kaizen");
  logs.appendLine(`root source=${logField(rootContext.source)} kaizenRoot=${logField(root ?? "unavailable", 512)} workspaceRoot=${logField(rootContext.workspaceRoot ?? "unavailable", 512)}`);
  logs.appendLine(`runtime devroot=${logField(runtimeDevroot ?? "unavailable", 512)}`);
  if (rootContext.reason) logs.appendLine(`root decision=${logField(rootContext.reason, 512)}`);
  // Cross-activation adoption: persist the engine identity a `status` reply AUTHENTICATED
  // (pid, per-run nonce, and this workspace root), so a VSIX reinstall/reload recognises the running
  // engine instead of spawning a second one. The record authorizes recognition only; nothing in this
  // path terminates a process.
  const pidStore: DaemonPidStore = {
    read: () => context.workspaceState.get<DaemonPidRecord>(DAEMON_PID_KEY),
    write: (record) => void context.workspaceState.update(DAEMON_PID_KEY, record),
    clear: () => void context.workspaceState.update(DAEMON_PID_KEY, undefined),
  };
  const connection = new DaemonConnectionTracker(
    root ? (protocol.readToken(root) ? "unavailable" : "stopped") : "unavailable",
    (message) => logs.appendLine(message),
  );
  let localRuntimeActivity: LocalRuntimeActivity | undefined;
  const environment = () => ({
    root: rootView(rootContext),
    connection: connection.snapshot(),
    engineStoppable: engineSupervisor.stoppable || store.status?.running === true
      || connection.snapshot().state === "starting" || connection.snapshot().state === "connected",
    ...(localRuntimeActivity ? { localRuntimeActivity: { ...localRuntimeActivity } } : {}),
    localRuntimeStates: { ...store.runtimeRunning },
    startLocalRuntime: async (platform: LocalRuntimePlatform) =>
      (await vscode.commands.executeCommand<boolean>("kaizen.startLocalRuntime", { runtimePlatform: platform })) === true,
    stopLocalRuntime: async (platform: LocalRuntimePlatform) =>
      (await vscode.commands.executeCommand<boolean>("kaizen.stopLocalRuntime", { runtimePlatform: platform })) === true,
    recoverModel: (request: ModelRecoveryRequest) => modelCatalog.recoverModel(request),
  });
  let updatePanelEnvironment: ((value: ReturnType<typeof environment>) => void) | undefined;
  /**
   * Publish the environment only on semantic change. Every successful loopback request calls
   * transitionConnection("connected") and every poll calls syncRuntimeRunning(), so an unconditional
   * republish would fan a fresh environment to every open chat roughly every five seconds.
   */
  let publishedEnvironment = "";
  const publishEnvironment = (): void => {
    const value = environment();
    const fingerprint = environmentFingerprint(value);
    if (fingerprint === publishedEnvironment) return;
    publishedEnvironment = fingerprint;
    updatePanelEnvironment?.(value);
  };
  const transitionLocalRuntimeActivity = (platform: LocalRuntimePlatform, state: LocalRuntimeActivity["state"]): void => {
    localRuntimeActivity = { platform, state, changedAt: Date.now() };
    publishEnvironment();
  };
  const transitionConnection = (state: "stopped" | "starting" | "connected" | "unavailable", detail?: string): void => {
    connection.transition(state, detail);
    publishEnvironment();
  };
  const sessionRequest: import("./sessionClient").RequestFn = async (op, args, timeoutMs) => {
    if (!root) {
      const error = new protocol.DaemonUnreachable(rootContext.reason ?? "Kaizen root unavailable");
      transitionConnection("unavailable", error.message);
      throw error;
    }
    try {
      const response = await protocol.request(root, op, args, timeoutMs);
      const code = typeof response.code === "string" ? response.code : "none";
      logs.appendLine(`protocol op=${logField(op)} status=${logField(response.status ?? "unknown")} code=${logField(code)}`);
      logResponseMetadata(logs, op, response);
      if (op === "session/start" && response.status === "OK") logs.appendLine(`session started session=${logField(response.session_id ?? "unknown")} run=${logField(response.agent_run_id ?? "unknown")}`);
      transitionConnection("connected");
      return response;
    } catch (error) {
      logs.appendLine(`protocol op=${logField(op)} transport=${logField(error instanceof Error ? error.name : "Error")}`);
      const state = connection.snapshot().state === "starting" ? "starting" : protocol.readToken(root) ? "unavailable" : "stopped";
      transitionConnection(state, error instanceof Error ? error.message : String(error));
      throw error;
    }
  };

  const store: Store = {
    status: null,
    harnessStatus: null,
    timelines: new Map(),
    bindings: context.workspaceState.get<Bindings>(BINDINGS_KEY, EMPTY_BINDINGS),
    newEvents: new Map(),
    runtimeCatalog: { profiles: [], active: {}, issues: [] },
    runtimeRunning: {},
  };
  const prompts: ControllerPrompts = {
    confirmFull: async () =>
      (await vscode.window.showWarningMessage(
        "Full mode relaxes vendor sandboxes within Kaizen's invariant floor for this conversation only.",
        { modal: true },
        "Start Full conversation",
      )) === "Start Full conversation",
    confirmNewConversation: async () =>
      (await vscode.window.showWarningMessage(
        "Close the idle conversation and start a new one?",
        { modal: true },
        "Close and start new",
      )) === "Close and start new",
    confirmPrune: async ({ sessionId, title, active }) =>
      (await vscode.window.showWarningMessage(
        UI_TEXT.pruneConversation.warning(sessionId, title, active),
        { modal: true },
        UI_TEXT.pruneConversation.action,
      )) === UI_TEXT.pruneConversation.action,
    confirmEphemeralLoss: async ({ hasDraft, queuedCount, contextCount, imageCount }) => {
      const parts = [
        ...(hasDraft ? ["the unsent draft"] : []),
        ...(queuedCount ? [`${queuedCount} queued follow-up${queuedCount === 1 ? "" : "s"}`] : []),
        ...(contextCount ? [`${contextCount} context chip${contextCount === 1 ? "" : "s"}`] : []),
        ...(imageCount ? [`${imageCount} image${imageCount === 1 ? "" : "s"}`] : []),
      ];
      if (parts.length === 0) return true;
      return (await vscode.window.showWarningMessage(
        `${parts.join(" and ")} ${parts.length === 1 ? "is" : "are"} temporary and will be lost. Continue?`,
        { modal: true },
        "Discard and continue",
      )) === "Discard and continue";
    },
  };
  // The ONE executable trust gate for this activation. Trust is read live on every call (VS
  // Code raises no revocation event, so a cached flag would keep authorizing launches after trust was
  // withdrawn), and the interpreter setting is read through inspect() so only the machine scope can
  // select it. Every Python launcher takes its path from here; the two non-Python launchers (git and
  // the runtime terminals) call assert() on this same object.
  const executableAuthority = new ExecutableAuthority({
    isTrusted: () => vscode.workspace.isTrusted,
    interpreterSetting: () => vscode.workspace.getConfiguration("kaizen").inspect<string>("pythonPath"),
    kaizenRoot: () => root,
  });
  // Zero-process browsing: history reads use the loopback only while a token is live and otherwise answer
  // unavailable; the capability snapshot is one no-start CLI read. Browsing never wakes or spawns an engine.
  const sessionReadClient = new SessionReadClient({
    kaizenRoot: root ?? "",
    python: () => python(),
    hasToken: () => (root ? protocol.readToken(root) !== null : false),
  });
  const sessionIndex = new SessionIndex(sessionReadClient);
  const python = () => executableAuthority.interpreter("kaizen.py");
  const discoverBundledProviderRuntimes = async () => {
    const installed: InstalledExtensionDescriptor[] = vscode.extensions.all.map((extension) => ({
      id: extension.id,
      extensionPath: extension.extensionPath,
      version: (extension.packageJSON as { version?: unknown } | undefined)?.version,
    }));
    const registrations = await discoverExtensionRuntimeRegistrations(installed);
    logs.appendLine(`extension runtime registration scan eligible=${registrations.length}`);
    return registrations;
  };
  // Discovery reads installed package metadata/files only; it never activates either provider extension.
  void discoverBundledProviderRuntimes();

  // On-demand engine: spawned only by turn-starting actions/mutations, never by browsing/polls.
  // One window_id per activation; stdin held open so the child's --parent-watch stdin-EOF watch fires
  // on host teardown. Adopt-if-token-live else silent spawn; keepalive drop => reconnect/respawn next.
  const engineSupervisor = new EngineSupervisor({
    // The same live gate the interpreter supplier uses, so ADOPTING a running engine is refused
    // under a revocation exactly as spawning one is. Nothing here can terminate: the gate holds no handle.
    assertExecutable: (action) => executableAuthority.assert(action),
    resolvePython: () => python(),
    roots: () => ({ kaizenRoot: root ?? "", workspaceRoot: workspaceRoot ?? "" }),
    // The extension host IS the owner; its pid drives the daemon's parent-death watch.
    ownerPid: () => process.pid,
    environment: () => daemonEnvironment(store.runtimeCatalog),
    hasToken: () => (root ? protocol.readToken(root) !== null : false),
    status: () => {
      if (!root) return Promise.reject(new protocol.DaemonUnreachable(rootContext.reason ?? "Kaizen root unavailable"));
      return protocol.request(root, "status", {});
    },
    spawn: (interpreter, args, env): EngineChildPort => spawn(interpreter, args, {
      cwd: root ? projectWorkingDirectory(root) : undefined,
      windowsHide: true,
      detached: false,
      stdio: ["pipe", "pipe", "pipe"],
      env: { ...process.env, ...env },
    }) as unknown as EngineChildPort,
    waitForReady: () => {
      if (!root) return Promise.resolve(false);
      return waitForDaemonReady(() => protocol.request(root, "status", {}), { attempts: DAEMON_READINESS_ATTEMPTS, intervalMs: DAEMON_READINESS_INTERVAL_MS });
    },
    openKeepalive: async (windowId) => {
      if (!root) return Promise.reject(new protocol.DaemonUnreachable("Kaizen root unavailable"));
      const token = protocol.readToken(root);
      if (token === null) return Promise.reject(new protocol.DaemonUnreachable("no control.token for keepalive"));
      const runtimeRegistrations = await discoverBundledProviderRuntimes();
      return protocol.openPersistentConnection(root, "engine/keepalive", { window_id: windowId, runtime_registrations: runtimeRegistrations }, token);
    },
    trackEngine: (identity) => {
      if (!workspaceRoot) return;
      if (identity) pidStore.write({ ...identity, workspaceRoot });
      else pidStore.clear();
    },
    log: (message) => logs.appendLine(message),
  });
  context.subscriptions.push({ dispose: () => engineSupervisor.dispose() });
  context.subscriptions.push(vscode.extensions.onDidChange(() => {
    void (engineSupervisor.connected
      ? engineSupervisor.refreshKeepalive().then((result) => {
          if (result && !result.ok) logs.appendLine(`engine keepalive runtime refresh failed code=${logField(result.code ?? "unknown")}`);
        })
      : discoverBundledProviderRuntimes().then(() => undefined));
  }));
  /** Turn-starting guard: ensure a reachable engine and relabel the connection from the outcome. */
  const ensureEngine = async (): Promise<EngineEnsureResult> => {
    const result = await engineSupervisor.ensureEngine();
    if (result.ok) transitionConnection("connected");
    else if (result.code === "DAEMON_SPAWN_FAILED") transitionConnection("unavailable", result.message);
    // Chat-originated engine starts update Fleet/Engines immediately; refresh() is single-flight.
    void refresh();
    return result;
  };

  let bindPanelSession: ((binding: { sessionId: string }) => void) | undefined;
  const modelCatalog = createModelCatalogController({
    root,
    workspaceRoot,
    runtimeDevroot,
    python,
    // The ollama model-download terminal launches a non-Python executable, so it asserts here.
    assertExecutable: (action) => executableAuthority.assert(action),
    sessionReadClient,
    runtimeCatalog: {
      get: () => store.runtimeCatalog,
      set: (value) => { store.runtimeCatalog = value; },
    },
    log: (message) => logs.appendLine(message),
  });
  const panels = new ChatPanelManager(context, rootContext, sessionIndex, prompts, environment(), sessionRequest, executableAuthority, (binding) => bindPanelSession?.(binding), modelCatalog.snapshotCapabilities, sessionReadClient);
  // Wire the turn-starting engine guard after construction so the constructor call remains stable.
  panels.setEnsureEngine(ensureEngine);
  updatePanelEnvironment = (value) => panels.setEnvironment(value);
  activePanels = panels;
  const readiness: ExtensionReadinessState = {};
  context.subscriptions.push(
    logs,
    sessionIndex,
    panels,
    { dispose: () => readiness.controller?.abort() },
    vscode.window.registerWebviewPanelSerializer(ChatPanelManager.viewType, panels),
  );
  const providers = [new ApprovalsProvider(store), new SessionsProvider(store), new FleetProvider(store)];
  const [approvals, sessions, fleet] = providers;
  context.subscriptions.push(
    vscode.window.registerTreeDataProvider("kaizenApprovals", approvals),
    vscode.window.registerTreeDataProvider("kaizenSessions", sessions),
    vscode.window.registerTreeDataProvider("kaizenFleet", fleet),
  );

  const saveBindings = (b: Bindings) => {
    store.bindings = b;
    void context.workspaceState.update(BINDINGS_KEY, b);
  };

  /** Return null when unreachable; otherwise surface DENIED/ERROR without throwing. */
  async function control(op: string, args: Record<string, unknown>, timeoutMs?: number): Promise<protocol.LoopbackResponse | null> {
    if (!root) {
      void vscode.window.showWarningMessage(rootContext.reason ?? "Select a valid Agent Kaizen master project.");
      return null;
    }
    try {
      const resp = await sessionRequest(op, args, timeoutMs);
      if (resp.status !== "OK") {
        void vscode.window.showWarningMessage(`Kaizen ${op}: ${resp.code ?? resp.status}`);
      }
      return resp;
    } catch (err) {
      void vscode.window.showWarningMessage(`Kaizen daemon unreachable: ${err instanceof Error ? err.message : err}`);
      return null;
    }
  }

  let refreshInFlight: Promise<void> | undefined;
  let runtimeIssueFingerprint = "";
  // The last daemon status-feed seq the extension has forwarded. The status poll passes it as
  // `since` so replies stay small, then forwards only the new steps to the active conversation. A reply
  // whose progress_seq rewound below our cursor (daemon restart) resets the strip and replays from zero.
  let lastProgressSeq = 0;

  /** Coerce one raw daemon ring entry into a sanitized StatusFeedStep, dropping malformed rows. */
  function parseStatusStep(raw: unknown): StatusFeedStep | undefined {
    if (!raw || typeof raw !== "object") return undefined;
    const row = raw as Record<string, unknown>;
    const seq = row.seq;
    const state = row.state;
    if (typeof seq !== "number" || !Number.isSafeInteger(seq)) return undefined;
    if (typeof row.scope !== "string" || typeof row.stage !== "string" || typeof row.code !== "string") return undefined;
    if (state !== "start" && state !== "finish") return undefined;
    return {
      seq, scope: row.scope, stage: row.stage, state, code: row.code,
      ...(typeof row.elapsed_ms === "number" ? { elapsedMs: row.elapsed_ms } : {}),
    };
  }

  /**
   * Diff the daemon's progress_seq against the last-forwarded cursor and forward only new steps.
   * A rewound seq (daemon restart) resets the strip; the active controller folds the steps and, when a
   * capability-refresh completion lands, reloads capabilities so the composer heals immediately.
   */
  function forwardStatusFeed(status: protocol.LoopbackResponse): void {
    if (status.status !== "OK") return;
    const seq = typeof status.progress_seq === "number" && Number.isSafeInteger(status.progress_seq) ? status.progress_seq : lastProgressSeq;
    const reset = seq < lastProgressSeq;
    if (reset) lastProgressSeq = 0;
    const rows = Array.isArray(status.progress) ? status.progress : [];
    const steps = rows
      .map(parseStatusStep)
      .filter((step): step is StatusFeedStep => step !== undefined && step.seq > lastProgressSeq);
    if (steps.length === 0 && !reset) { lastProgressSeq = Math.max(lastProgressSeq, seq); return; }
    panels.ingestStatusFeed(steps, reset);
    lastProgressSeq = Math.max(seq, ...steps.map((step) => step.seq), lastProgressSeq);
  }
  // The last observed endpoint externality per platform (contract state b), recorded by the start
  // command's endpointReady x owned decision; an owned terminal always wins, and a cold launch clears it.
  const externalRuntimeEndpoints: Partial<Record<LocalRuntimePlatform, boolean>> = {};
  /**
   * Recompute per-platform runtime row state: "owned" exactly when a visible runtime terminal
   * owns that platform (Stop offered), "external" when only an unowned endpoint was observed, else stopped.
   */
  function syncRuntimeRunning(): void {
    store.runtimeRunning = {
      ollama: runtimeRunState(isLocalRuntimeRunning(vscode.window, "ollama"), externalRuntimeEndpoints.ollama === true),
      "llama.cpp": runtimeRunState(isLocalRuntimeRunning(vscode.window, "llama.cpp"), externalRuntimeEndpoints["llama.cpp"] === true),
    };
    publishEnvironment();
  }
  /** Refresh all panes, swallowing per-source failures and persisting replay cursors. */
  async function refresh(): Promise<void> {
    if (refreshInFlight) return refreshInFlight;
    refreshInFlight = (async () => {
      await panels.refreshSessions();
      store.runtimeCatalog = await discoverLocalRuntimeProfiles(runtimeDevroot);
      syncRuntimeRunning();
      const nextIssueFingerprint = store.runtimeCatalog.issues.map((issue) => `${issue.path}\0${issue.reason}`).sort().join("\0");
      if (nextIssueFingerprint !== runtimeIssueFingerprint) {
        runtimeIssueFingerprint = nextIssueFingerprint;
        for (const issue of store.runtimeCatalog.issues) logs.appendLine(`runtime profile rejected path=${logField(issue.path, 512)} reason=${logField(issue.reason, 512)}`);
      }
      if (!root || !workspaceRoot) {
        store.status = null;
        store.harnessStatus = null;
        providers.forEach((provider) => provider.refresh());
        return;
      }
      try {
        const status = await sessionRequest("status", { since: lastProgressSeq });
        store.status = status;
        forwardStatusFeed(status);
        // The derived-vector plane rides on this same payload, so the Bell renders it with
        // no read of its own, and never through a path that could start a corpus funnel.
        panels.ingestVectorPlane(status);
      } catch {
        store.status = null;
        panels.ingestVectorPlane(null);
      }
      try {
        // Automatic polling is loopback-only; a cold engine produces no child process.
        store.harnessStatus = await sessionReadClient.pollHarnessStatus();
      } catch {
        store.harnessStatus = null;
      }
      for (const sessionId of store.bindings.sessions) {
        try {
          const timeline = await sessionReadClient.pollTimeline(sessionId);
          store.timelines.set(sessionId, timeline);
          const length =
            ((timeline.instructions as unknown[])?.length ?? 0) +
            ((timeline.goals as unknown[])?.length ?? 0) +
            ((timeline.approvals as unknown[])?.length ?? 0);
          const { bindings, newEvents } = advanceCursor(store.bindings, sessionId, length);
          saveBindings(bindings);
          store.newEvents.set(sessionId, newEvents);
        } catch {
          store.timelines.delete(sessionId); // session unreadable -> pane shows "not loaded", stays bound
          store.newEvents.delete(sessionId);
        }
      }
      providers.forEach((p) => p.refresh());
    })();
    try {
      await refreshInFlight;
    } finally {
      refreshInFlight = undefined;
    }
  }

  const sessionIdOf = (target: unknown): string | undefined =>
    typeof target === "string" ? target : (target as { sessionId?: string } | undefined)?.sessionId;

  const pollSeconds = vscode.workspace.getConfiguration("kaizen").get<number>("pollSeconds", 5);
  const refreshTimers = new Set<ReturnType<typeof setTimeout>>();
  const scheduleRefresh = (delayMs: number, retries = 0): void => {
    const timer = setTimeout(() => {
      refreshTimers.delete(timer);
      void refresh().finally(() => {
        if (retries > 0) scheduleRefresh(delayMs, retries - 1);
      });
    }, delayMs);
    refreshTimers.add(timer);
  };
  bindPanelSession = ({ sessionId }) => {
    const bindings = bindSession(store.bindings, sessionId);
    if (bindings === store.bindings) return;
    saveBindings(bindings);
    providers.forEach((provider) => provider.refresh());
    scheduleRefresh(0);
  };
  context.subscriptions.push({
    dispose: () => {
      for (const timer of refreshTimers) clearTimeout(timer);
      refreshTimers.clear();
    },
  });

  const stopDaemon = createStopDaemonHandler({
    confirm: async () => (await vscode.window.showWarningMessage(
      "Stop the Kaizen daemon? Active conversations and runs will be finalized.",
      { modal: true },
      "Stop Daemon",
    )) === "Stop Daemon",
    cancelReadiness: () => { readiness.controller?.abort(); readiness.controller = undefined; },
    shutdown: () => control("shutdown", {}, 2500),
    applyProof: (proof) => {
      const detail = proof.recoveryRequired ? proof.accepted ? "Shutdown accepted without complete child-cleanup proof; recovery is required." : "Shutdown was not accepted; recovery is required." : undefined;
      transitionConnection(proof.accepted && proof.childrenClean ? "stopped" : "unavailable", detail);
    },
    killEngineChild: () => engineSupervisor.killChild(),
    disposeVisibleTerminal: () => root ? disposeDaemonTerminal(vscode.window, root) : false,
    report: (outcome: StopDaemonOutcome) => {
      if (outcome !== "stopped-gracefully") transitionConnection("stopped");
      store.status = null;
      providers.forEach((provider) => provider.refresh());
      void vscode.window.showInformationMessage(STOP_OUTCOME_MESSAGE[outcome]);
      scheduleRefresh(1000, 4);
    },
    log: (message) => logs.appendLine(message),
  });

  context.subscriptions.push(...registerExtensionCommands({
    root,
    workspaceRoot,
    runtimeDevroot,
    selectionDevroot,
    rootContext,
    logs,
    store,
    providers,
    fleet,
    panels,
    connection,
    readiness,
    externalRuntimeEndpoints,
    stopDaemon,
    python,
    // The local-runtime terminals launch ollama / llama.cpp, not Python, so they assert here.
    assertExecutable: (action) => executableAuthority.assert(action),
    sessionRequest,
    refresh,
    control,
    sessionIdOf,
    saveBindings,
    ensureEngine,
    syncRuntimeRunning,
    transitionLocalRuntimeActivity,
    transitionConnection,
  }));

  // Always-visible chat launcher: the view/title icon is hover-only, so the status bar carries a
  // persistent affordance.
  const chatLauncher = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 50);
  chatLauncher.text = "$(comment-discussion) Kaizen";
  chatLauncher.tooltip = "Open Kaizen chat";
  chatLauncher.command = "kaizen.openChat";
  chatLauncher.show();
  context.subscriptions.push(chatLauncher);

  if (pollSeconds > 0) {
    const timer = setInterval(() => void refresh(), pollSeconds * 1000);
    context.subscriptions.push({ dispose: () => clearInterval(timer) });
  }
  void (async () => {
    await reconcilePriorDaemon();
    await panels.initialize();
    await refresh();
  })();

  /**
   * Cross-activation reconciliation, authenticated. On activation the engine currently
   * answering `status` is asked to prove itself (its own pid, its own per-run nonce, and this
   * workspace root), and the record a PRIOR activation persisted is adopted only when it agrees on all
   * of them. A legacy record from before nonces existed is upgraded once the engine confirms its pid.
   * A record the live engine contradicts is dropped. Nothing here terminates a process, because a
   * matching command line is no credential to kill a pid. A genuinely wedged engine is handled
   * by the user-initiated Stop Daemon path, whose escalation acts on this activation's own child.
   */
  async function reconcilePriorDaemon(): Promise<void> {
    if (!root || !workspaceRoot) return;
    const reply = await sessionRequest("status", {}).catch(() => undefined);
    const identity = authenticateEngineIdentity(reply, workspaceRoot);
    const decision = adoptPriorDaemon(pidStore, workspaceRoot, identity);
    if (decision.action === "none") return;
    logs.appendLine(`prior engine ${decision.action} pid=${logField(decision.pid)}`);
  }
}


export async function deactivate(): Promise<void> {
  await activePanels?.flush();
  activePanels = undefined;
}
