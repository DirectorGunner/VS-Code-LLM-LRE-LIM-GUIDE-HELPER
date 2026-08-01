/** VS Code command registrations for daemon, runtime, session, and chat actions. */

import * as path from "path";
import * as vscode from "vscode";
import type { ChatPanelManager } from "./chatPanel";
import { type DaemonConnectionTracker, waitForDaemonReady } from "./daemonConnection";
import { DAEMON_READINESS_ATTEMPTS, DAEMON_READINESS_INTERVAL_MS, startDaemonTerminal } from "./startDaemon";
import { FLEET_ENGINE_ACTIVE_MESSAGE, fleetStartRefusedForSilentEngine } from "./engineCommands";
import type { EngineEnsureResult } from "./engineSupervisor";
import { localRuntimePlatformOf, localRuntimeProfileOf, logField } from "./extension-runtime-utils";
import * as cli from "./kaizenCli";
import {
  daemonEnvironment,
  discoverLocalRuntimeProfiles,
  LOCAL_RUNTIME_UI,
  type LocalRuntimePlatform,
  type LocalRuntimeProfile,
  selectLocalRuntimeProfile,
  validateDevrootGguf,
} from "./localRuntimeProfiles";
import {
  disposeLocalRuntimeTerminal,
  localRuntimeCatalogReady,
  revealLocalRuntimeTerminal,
  startLocalRuntimeTerminal,
  waitForLocalRuntimeReady,
} from "./localRuntimeTerminal";
import * as protocol from "./protocol";
import type { RootContext } from "./rootContext";
import { isValidKaizenRoot, serializeMasterConfiguration, writeMasterConfiguration } from "./rootContext";
import { runStartLocalRuntime } from "./runtimeStartCommand";
import type { RequestFn } from "./sessionClient";
import { bindSession, type Bindings, unbindSession } from "./state";
import type { LocalRuntimeActivity } from "./webviewProtocol";
import type { FleetProvider, Store } from "./views";
import { UI_TEXT } from "./uiText";

export interface ExtensionReadinessState {
  controller?: AbortController;
}

interface ExtensionCommandPorts {
  root: string | null;
  workspaceRoot: string | null;
  runtimeDevroot: string | undefined;
  rootContext: RootContext;
  logs: vscode.OutputChannel;
  store: Store;
  providers: Array<{ refresh(): void }>;
  fleet: FleetProvider;
  panels: ChatPanelManager;
  connection: DaemonConnectionTracker;
  readiness: ExtensionReadinessState;
  externalRuntimeEndpoints: Partial<Record<LocalRuntimePlatform, boolean>>;
  stopDaemon(...args: any[]): any;
  python(): string;
  /** UIX-092 central trust gate, for the executable actions that do not go through `python()`. */
  assertExecutable(action: string): void;
  sessionRequest: RequestFn;
  refresh(): Promise<void>;
  control(op: string, args: Record<string, unknown>, timeoutMs?: number): Promise<protocol.LoopbackResponse | null>;
  sessionIdOf(target: unknown): string | undefined;
  saveBindings(bindings: Bindings): void;
  ensureEngine(): Promise<EngineEnsureResult>;
  syncRuntimeRunning(): void;
  transitionLocalRuntimeActivity(platform: LocalRuntimePlatform, state: LocalRuntimeActivity["state"]): void;
  transitionConnection(state: "stopped" | "starting" | "connected" | "unavailable", detail?: string): void;
}

/** Bind the complete command surface and return disposables for the extension subscription ledger. */
export function registerExtensionCommands(ports: ExtensionCommandPorts): vscode.Disposable[] {
  const {
    root, workspaceRoot, runtimeDevroot, rootContext, logs, store, providers, fleet, panels,
    connection, readiness, externalRuntimeEndpoints, stopDaemon, python, assertExecutable, sessionRequest, refresh,
    control, sessionIdOf, saveBindings, ensureEngine, syncRuntimeRunning,
    transitionLocalRuntimeActivity, transitionConnection,
  } = ports;
  let localRuntimeStartInFlight: Promise<boolean> | undefined;
  return [
    vscode.commands.registerCommand("kaizen.refresh", refresh),
    vscode.commands.registerCommand("kaizen.copySessionId", async (target: unknown) => {
      const sessionId = sessionIdOf(target);
      if (!sessionId) return;
      await vscode.env.clipboard.writeText(sessionId);
      void vscode.window.showInformationMessage("Session ID copied.");
    }),

    // D21: the visible-terminal daemon is now the FLEET/multi-machine surface only. The silent
    // on-demand engine (engineSupervisor) serves normal chat and has no chat-side Start. Owner policy
    // 2026-07-10 still holds: no machine-level persistence, no hidden processes — the terminal IS the
    // python process; a second click reveals the live terminal. Starting the fleet daemon while the
    // silent engine owns the workspace lock refuses with guidance instead of a handoff. The reusable
    // fleet-refusal + stop-proof logic lives in engineCommands.ts for node:test.
    vscode.commands.registerCommand("kaizen.startDaemon", async () => {
      if (!root || !workspaceRoot) {
        void vscode.window.showWarningMessage(rootContext.reason ?? "Select a valid Agent Kaizen master project.", "Select Master Project").then((choice) => {
          if (choice === "Select Master Project") void vscode.commands.executeCommand("kaizen.selectMasterProject");
        });
        return;
      }
      // Fleet refusal: the silent on-demand engine (status.owner=="extension-silent") must be stopped
      // first — the fleet daemon is a distinct surface and never takes over the engine's lock.
      const statusReply = await sessionRequest("status", {}).catch(() => null);
      if (fleetStartRefusedForSilentEngine(statusReply)) {
        logs.appendLine("fleet daemon start refused: on-demand engine owns the workspace lock");
        void vscode.window.showInformationMessage(FLEET_ENGINE_ACTIVE_MESSAGE);
        return;
      }
      // An immediate click can precede initial/poll refresh. Re-read active pointers before every
      // terminal decision so a newly created daemon inherits the selected loopback endpoints.
      store.runtimeCatalog = await discoverLocalRuntimeProfiles(runtimeDevroot);
      fleet.refresh();
      if (connection.snapshot().state === "starting") {
        const existing = startDaemonTerminal(vscode.window, python(), root, path.join(root, "kaizen.py"), workspaceRoot, daemonEnvironment(store.runtimeCatalog));
        logs.appendLine(`daemon terminal ${existing.created ? "created" : "reused"}; readiness already pending`);
        return;
      }
      readiness.controller?.abort();
      const controller = new AbortController();
      readiness.controller = controller;
      transitionConnection("starting");
      const started = startDaemonTerminal(vscode.window, python(), root, path.join(root, "kaizen.py"), workspaceRoot, daemonEnvironment(store.runtimeCatalog));
      logs.appendLine(`daemon terminal ${started.created ? "created" : "reused"}`);
      const ready = await waitForDaemonReady(() => sessionRequest("status", {}), { attempts: DAEMON_READINESS_ATTEMPTS, intervalMs: DAEMON_READINESS_INTERVAL_MS, signal: controller.signal });
      if (readiness.controller !== controller || controller.signal.aborted) return;
      readiness.controller = undefined;
      transitionConnection(ready ? "connected" : "unavailable", ready ? undefined : "Readiness probe exhausted; inspect the visible terminal.");
      await refresh();
    }),

    // Stop Daemon (fix daemon-lifecycle, ARC-016 user-stoppable + bounded cleanup): graceful loopback
    // `shutdown` stops WHICHEVER process holds the lock; on a null reply (unreachable while alive) or an
    // unaccepted/unclean proof it ESCALATES — force-kills the tracked silent engine child and disposes
    // the visible fleet-daemon terminal — then always surfaces the outcome (never a silent return). Title
    // stays generic. Confirmed first: stopping force-finalizes any active conversation.
    vscode.commands.registerCommand("kaizen.stopDaemon", stopDaemon),

    vscode.commands.registerCommand("kaizen.selectLocalRuntime", async (target?: unknown) => {
      if (!runtimeDevroot) {
        void vscode.window.showWarningMessage("DEVROOT is unavailable; installed local runtime profiles cannot be selected.");
        return;
      }
      store.runtimeCatalog = await discoverLocalRuntimeProfiles(runtimeDevroot);
      fleet.refresh();
      const platform = localRuntimePlatformOf(target);
      const candidates = store.runtimeCatalog.profiles.filter((profile) => !platform || profile.platform === platform);
      if (!candidates.length) {
        void vscode.window.showInformationMessage(LOCAL_RUNTIME_UI.noProfiles);
        return;
      }
      const items = candidates.map((profile) => ({
        label: `${profile.platform === "ollama" ? "Ollama" : "llama.cpp"}: ${profile.fork}`,
        description: `Version ${profile.version} · tag ${profile.tag} · ${profile.variant}`,
        detail: `${profile.selectionId} · ${profile.sourceRepository} · ${profile.baseUrl}`,
        picked: store.runtimeCatalog.active[profile.platform]?.selectionId === profile.selectionId,
        profile,
      }));
      const selected = await vscode.window.showQuickPick(items, {
        title: LOCAL_RUNTIME_UI.select,
        placeHolder: "Choose an installed fork, version, and variant for the next visible launch",
        matchOnDescription: true,
        matchOnDetail: true,
      });
      if (!selected) return;
      try {
        store.runtimeCatalog = await selectLocalRuntimeProfile(runtimeDevroot, selected.profile);
        fleet.refresh();
        logs.appendLine(`runtime profile selected platform=${logField(selected.profile.platform)} selection=${logField(selected.profile.selectionId, 256)} next_launch=true`);
        void vscode.window.showInformationMessage(LOCAL_RUNTIME_UI.restartNotice);
      } catch (error) {
        void vscode.window.showWarningMessage(`Local runtime selection failed: ${error instanceof Error ? error.message : String(error)}`);
      }
    }),

    // fix F2/F4: the start orchestration lives in runtimeStartCommand.runStartLocalRuntime (a vscode-free
    // seam, the engineCommands.ts pattern) so the four-state endpointReady x owned contract and every fleet
    // refresh emission are node:test-able. This registration only wires the ports.
    vscode.commands.registerCommand("kaizen.startLocalRuntime", (target?: unknown) => {
      if (localRuntimeStartInFlight) return localRuntimeStartInFlight;
      const runtimeText = UI_TEXT.localRuntime;
      const operation = runStartLocalRuntime<{ terminal: vscode.Terminal }>({
        devrootAvailable: () => !!runtimeDevroot,
        discoverCatalog: async () => {
          store.runtimeCatalog = await discoverLocalRuntimeProfiles(runtimeDevroot);
        },
        resolveProfile: async () => {
          let profile = localRuntimeProfileOf(store.runtimeCatalog, target);
          if (!profile) {
            const active = Object.values(store.runtimeCatalog.active).filter((candidate): candidate is LocalRuntimeProfile => !!candidate);
            if (active.length === 1) profile = active[0];
            else if (active.length > 1) {
              const selected = await vscode.window.showQuickPick(active.map((candidate) => ({ label: candidate.platform === "ollama" ? "Ollama" : "llama.cpp", description: `${candidate.fork} · ${candidate.version} · ${candidate.variant}`, detail: `tag ${candidate.tag} · ${candidate.selectionId}`, profile: candidate })), { title: LOCAL_RUNTIME_UI.launch });
              profile = selected?.profile;
            }
          }
          return profile;
        },
        endpointReady: (profile) => localRuntimeCatalogReady(profile),
        // UIX-021: only a live Kaizen terminal proves process ownership; revealing it IS the state-(a) action.
        revealOwnedTerminal: (profile) => revealLocalRuntimeTerminal(vscode.window, profile) !== undefined,
        selectModel: async () => {
          const selected = await vscode.window.showOpenDialog({
            canSelectFiles: true,
            canSelectFolders: false,
            canSelectMany: false,
            defaultUri: vscode.Uri.file(runtimeDevroot ?? ""),
            filters: { "GGUF model": ["gguf"] },
            title: runtimeText.selectGgufTitle,
          });
          if (!selected?.[0]) return { outcome: "cancelled" };
          try {
            return { outcome: "selected", modelPath: await validateDevrootGguf(runtimeDevroot ?? "", selected[0].fsPath) };
          } catch (error) {
            void vscode.window.showWarningMessage(error instanceof Error ? error.message : String(error));
            return { outcome: "invalid" };
          }
        },
        launchTerminal: async (profile, modelPath) => {
          // UIX-092: ollama / llama.cpp are executable actions that never touch the interpreter
          // supplier, so the central gate is asserted here, immediately before the terminal is created.
          assertExecutable(`local runtime ${profile.platform}`);
          const started = await startLocalRuntimeTerminal(vscode.window, profile, runtimeDevroot ?? "", modelPath);
          return { created: started.created, handle: { terminal: started.terminal } };
        },
        waitForReady: async (profile, started) => {
          let cancelled = false;
          const ready = await vscode.window.withProgress(
            {
              location: vscode.ProgressLocation.Notification,
              title: runtimeText.startingProgress(profile.platform, profile.tag || profile.version),
              cancellable: true,
            },
            async (_progress, token) => {
              const controller = new AbortController();
              const cancellation = token.onCancellationRequested(() => {
                cancelled = true;
                controller.abort();
              });
              try {
                return await waitForLocalRuntimeReady(profile, { signal: controller.signal, terminal: started.terminal });
              } finally {
                cancellation.dispose();
              }
            },
          );
          return { ready, cancelled };
        },
        // UIX-021/UIX-004: the runtime's endpoint proved ready, so trigger the capability-refresh path with no
        // manual Discover. Ensure the on-demand engine first (a stopped daemon must be started to probe this
        // runtime and persist its catalog snapshot, ARC-039); then discover on the active chat so its composer
        // populates. Ensuring directly also covers the no-open-chat case so a later panel serves the snapshot.
        ensureEngine,
        refreshCapabilities: async () => {
          const discovered = await panels.discoverActiveCapabilities();
          // fix glue-shutdown / PART A #3: with NO open chat, discoverActiveCapabilities/refreshActiveCapabilities
          // both no-op (no active controller). Drive the daemon DIRECTLY with a forced refresh so the snapshot
          // updates now (bypassing the TTL fresh-gate against a snapshot recorded while the runtime was down); the
          // next-opened panel then hydrates the healed catalog. fix F2: a transport failure is logged here and
          // surfaced truthfully by the seam — never a silent swallow.
          if (!discovered) {
            try {
              // 210s matches the session client's heavy-refresh envelope (Ollama+Codex+Claude probes).
              await sessionRequest("session/capabilities", { refresh: true, force: true }, 210_000);
            } catch (error) {
              logs.appendLine(`runtime-start direct capability refresh failed transport=${logField(error instanceof Error ? error.name : "Error")}`);
              return false;
            }
          }
          return true;
        },
        markExternal: (platform, external) => {
          externalRuntimeEndpoints[platform] = external;
        },
        runtimeActivity: transitionLocalRuntimeActivity,
        syncFleet: () => {
          syncRuntimeRunning();
          fleet.refresh();
        },
        completeRefresh: () => refresh(),
        info: (message) => void vscode.window.showInformationMessage(message),
        warn: (message) => void vscode.window.showWarningMessage(message),
        log: (message) => logs.appendLine(logField(message, 512)),
      }, runtimeText).catch((error: unknown) => {
        void vscode.window.showWarningMessage(runtimeText.launchFailed(error instanceof Error ? error.message : String(error)));
        return false;
      });
      localRuntimeStartInFlight = operation;
      const clear = (): void => { if (localRuntimeStartInFlight === operation) localRuntimeStartInFlight = undefined; };
      void operation.then(clear, clear);
      return operation;
    }),

    // UIX-021: Stop a running local runtime — dispose its visible terminal (kills the process tree), then
    // refresh the tree and re-discover so the catalog truthfully shows the stopped-runtime placeholder.
    vscode.commands.registerCommand("kaizen.stopLocalRuntime", async (target?: unknown) => {
      syncRuntimeRunning();
      let platform = localRuntimePlatformOf(target);
      if (!platform) {
        // Palette invocation (no tree target): if exactly one runtime is OWNED-live, stop it; otherwise guide.
        // Stop is keyed to owned only — an external endpoint is never Agent Kaizen's to stop (fix F2).
        const live = (["ollama", "llama.cpp"] as LocalRuntimePlatform[]).filter((candidate) => store.runtimeRunning[candidate] === "owned");
        if (live.length === 1) platform = live[0];
      }
      if (!platform) {
        void vscode.window.showInformationMessage("Select a running local runtime to stop from the Fleet & Engines view.");
        return false;
      }
      if (store.runtimeRunning[platform] !== "owned") {
        const label = platform === "ollama" ? "Ollama" : "llama.cpp";
        const message = store.runtimeRunning[platform] === "external"
          ? `${label} is running at an external endpoint that Agent Kaizen does not own and will not stop.`
          : `${label} is not running in an Agent Kaizen-owned terminal.`;
        void vscode.window.showInformationMessage(message);
        return false;
      }
      transitionLocalRuntimeActivity(platform, "stopping");
      const disposed = disposeLocalRuntimeTerminal(vscode.window, platform);
      logs.appendLine(`runtime stop platform=${logField(platform)} disposed=${disposed}`);
      syncRuntimeRunning();
      fleet.refresh();
      transitionLocalRuntimeActivity(platform, "stopped");
      void vscode.window.showInformationMessage(LOCAL_RUNTIME_UI.stopped(disposed));
      // The provider catalog must reflect the now-stopped runtime; refresh the active chat so the composer
      // shows the runtime-not-running placeholder rather than a stale live catalog.
      await panels.refreshActiveCapabilities();
      return disposed;
    }),

    vscode.commands.registerCommand("kaizen.selectMasterProject", async () => {
      const devroot = runtimeDevroot;
      if (!devroot) {
        void vscode.window.showWarningMessage("DEVROOT is unavailable; run the Agent Kaizen installer before selecting a master project.");
        return;
      }
      const selected = await vscode.window.showOpenDialog({ canSelectFiles: false, canSelectFolders: true, canSelectMany: false, defaultUri: vscode.Uri.file(devroot), title: "Select the master Agent Kaizen project" });
      const candidate = selected?.[0]?.fsPath;
      if (!candidate) return;
      if (!isValidKaizenRoot(candidate)) {
        void vscode.window.showWarningMessage("The selected folder is not a valid Agent Kaizen master project.");
        return;
      }
      let serialized: string;
      try { serialized = serializeMasterConfiguration(candidate, devroot); } catch (error) {
        void vscode.window.showWarningMessage(error instanceof Error ? error.message : String(error));
        return;
      }
      const configurationPath = rootContext.configurationPath ?? path.join(devroot, "agent-kaizen-setup", "kaizen-extension.json");
      const choice = await vscode.window.showWarningMessage(`Use ${candidate} as the master Agent Kaizen project? This writes only ${configurationPath} and does not modify the open workspace.`, { modal: true }, "Select Master Project");
      if (choice !== "Select Master Project") return;
      try {
        writeMasterConfiguration(configurationPath, serialized, devroot);
      } catch (error) {
        void vscode.window.showWarningMessage(error instanceof Error ? error.message : String(error));
        return;
      }
      logs.appendLine(`master configuration updated path=${logField(configurationPath, 512)}`);
      const reload = await vscode.window.showInformationMessage("Master project selected. Reload this window to apply the new root context.", "Reload Window");
      if (reload === "Reload Window") void vscode.commands.executeCommand("workbench.action.reloadWindow");
    }),

    vscode.commands.registerCommand("kaizen.approve", async (target: unknown) => {
      const approvalId = (target as { approvalId?: string } | undefined)?.approvalId;
      if (approvalId) {
        await control("approve", { approval_id: approvalId, decision: "approve" });
        await refresh();
      }
    }),

    vscode.commands.registerCommand("kaizen.deny", async (target: unknown) => {
      const approvalId = (target as { approvalId?: string } | undefined)?.approvalId;
      if (approvalId) {
        await control("approve", { approval_id: approvalId, decision: "deny" });
        await refresh();
      }
    }),

    vscode.commands.registerCommand("kaizen.steer", async (target: unknown) => {
      const sessionId = sessionIdOf(target) ?? (await vscode.window.showInputBox({ prompt: "Session id to steer" }));
      if (!sessionId) return;
      const instruction = await vscode.window.showInputBox({ prompt: `Steer ${sessionId}` });
      if (!instruction) return;
      await control("steer", { session_id: sessionId, instruction });
      await refresh();
    }),

    vscode.commands.registerCommand("kaizen.setGoal", async (target: unknown) => {
      if (!root) {
        void vscode.window.showWarningMessage(rootContext.reason ?? "Select a valid Agent Kaizen master project.");
        return;
      }
      const sessionId = sessionIdOf(target);
      if (!sessionId) return;
      const title = await vscode.window.showInputBox({ prompt: `Goal title for ${sessionId}` });
      if (!title) return;
      try {
        await cli.kaizenRead(root, python(), ["C3", "--session-id", sessionId, "--title", title, "--summary", title]);
      } catch (err) {
        void vscode.window.showWarningMessage(`Kaizen C3 failed: ${err instanceof Error ? err.message : err}`);
      }
      await refresh();
    }),

    vscode.commands.registerCommand("kaizen.bindSession", async () => {
      const sessionId = await vscode.window.showInputBox({ prompt: "Session id to bind as a pane (from R0/C1)" });
      if (!sessionId) return;
      saveBindings(bindSession(store.bindings, sessionId));
      await refresh();
    }),

    vscode.commands.registerCommand("kaizen.unbindSession", (target: unknown) => {
      const sessionId = sessionIdOf(target);
      if (!sessionId) return;
      saveBindings(unbindSession(store.bindings, sessionId));
      store.timelines.delete(sessionId);
      store.newEvents.delete(sessionId);
      providers.forEach((p) => p.refresh());
    }),

    vscode.commands.registerCommand("kaizen.attach", async (target: unknown) => {
      const sessionId = sessionIdOf(target);
      if (!sessionId) return;
      const session = store.timelines.get(sessionId)?.session as Record<string, unknown> | undefined;
      if (!session) {
        void vscode.window.showWarningMessage("Timeline not loaded yet — refresh first.");
        return;
      }
      // §B.5/§D: attach asserts the epoch the UI SAW; a concurrent take elsewhere means the daemon
      // refuses DENIED_STALE_FENCE and the pane stays read-only after the refresh (stale-epoch reject).
      const resp = await control("attach", {
        session_id: sessionId,
        expected_owning_node: session.owning_node,
        expected_node_epoch: session.node_epoch,
      });
      if (resp?.status === "OK") void vscode.window.showInformationMessage(`Attached ${sessionId} to this node.`);
      await refresh();
    }),

    vscode.commands.registerCommand("kaizen.orchestrate", async () => {
      const engines = Array.isArray(store.status?.engines)
        ? store.status.engines.filter((engine): engine is string => typeof engine === "string")
        : [];
      if (engines.length) {
        // The dynamic lane selector: PRESENT lanes only (absent reserved lanes stay greyed in the
        // Fleet view); informational here — the dispatch executor picks its configured runner.
        await vscode.window.showQuickPick(engines, { title: "Registered engine lanes (dispatch runner is daemon-configured)" });
      }
      const scope = await vscode.window.showInputBox({ prompt: "Lease scope key (must be granted to this node)" });
      if (!scope) return;
      const task = await vscode.window.showInputBox({ prompt: "Task" });
      if (!task) return;
      await control("orchestrate", { scope, task });
      await refresh();
    }),

    // Owner design decision 2026-07-10 (post-H2 visual review): the chat control surface is the
    // EDITOR panel (center, like a document), not a sidebar view — the sidebar keeps its three
    // sections (Approvals, Sessions & Timeline, Fleet & Engines). Reveal-if-open (singleton).
    vscode.commands.registerCommand("kaizen.openChat", () => panels.openOrFocus()),
    vscode.commands.registerCommand("kaizen.newConversation", () => panels.newConversation()),
    vscode.commands.registerCommand("kaizen.focusInput", () => panels.focusInput()),
    vscode.commands.registerCommand("kaizen.reopenClosed", async () => {
      if (!(await panels.reopenClosed())) void vscode.window.showInformationMessage("No recently closed Agent Kaizen conversation.");
    }),
    vscode.commands.registerCommand("kaizen.history", () => panels.showHistory()),
    vscode.commands.registerCommand("kaizen.addFile", () => panels.addFile()),
    vscode.commands.registerCommand("kaizen.addSelection", () => panels.addSelection()),
    vscode.commands.registerCommand("kaizen.addImage", () => panels.addImages()),
    vscode.commands.registerCommand("kaizen.acceptDiff", async () => {
      if (!(await panels.acceptDiff())) void vscode.window.showInformationMessage("No active acceptable negotiated diff revision.");
    }),
    vscode.commands.registerCommand("kaizen.rejectDiff", async () => {
      if (!(await panels.rejectDiff())) void vscode.window.showInformationMessage("No active pending negotiated diff revision.");
    }),
    vscode.commands.registerCommand("kaizen.showLogs", () => logs.show(true)),

    // Preserve the legacy command ID while using the capability-driven editor-tab conversation path.
    vscode.commands.registerCommand("kaizen.tailSession", () => panels.newConversation()),
  ];
}
