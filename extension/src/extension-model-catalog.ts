/** Model-catalog reconciliation, snapshot hydration, and owner-confirmed recovery actions. */

import * as path from "path";
import * as vscode from "vscode";
import type { ModelRecoveryRequest } from "./conversationController";
import { logField } from "./extension-runtime-utils";
import * as cli from "./kaizenCli";
import {
  discoverLocalRuntimeProfiles,
  type LocalRuntimeCatalog,
  verifyRuntimeExecutable,
} from "./localRuntimeProfiles";
import {
  type CapabilitiesResult,
  normalizeEngineCapability,
  normalizeProviderTargetCapabilities,
  normalizeWorkspaceTargeting,
} from "./sessionClient";
import type { SessionReadClient } from "./sessionReadClient";
import { UI_TEXT } from "./uiText";

export interface ModelCatalogController {
  snapshotCapabilities(targetWorkspaceRoot: string, forceModelCatalogCheck?: boolean): Promise<CapabilitiesResult>;
  recoverModel(request: ModelRecoveryRequest): Promise<boolean>;
}

interface ModelCatalogPorts {
  root: string | null;
  workspaceRoot: string | null;
  runtimeDevroot: string | undefined;
  python(): string;
  /** UIX-092 central trust gate, for the ollama pull terminal that does not go through `python()`. */
  assertExecutable(action: string): void;
  sessionReadClient: SessionReadClient;
  runtimeCatalog: {
    get(): LocalRuntimeCatalog;
    set(value: LocalRuntimeCatalog): void;
  };
  reloadCapabilitySnapshots(): Promise<void> | undefined;
  log(message: string): void;
}

/** Create one activation-scoped controller; successful checks are cached by portable workspace identity. */
export function createModelCatalogController(ports: ModelCatalogPorts): ModelCatalogController {
  const checks = new Map<string, Promise<Record<string, unknown>>>();
  const forcedChecks = new Map<string, Promise<Record<string, unknown>>>();

  function workspaceKey(targetWorkspaceRoot: string): string {
    const resolved = path.resolve(targetWorkspaceRoot);
    return process.platform === "win32" ? resolved.toLowerCase() : resolved;
  }

  async function ensure(targetWorkspaceRoot: string, force = false): Promise<Record<string, unknown>> {
    if (!ports.root) return { status: "DENIED", code: "KAIZEN_ROOT_UNAVAILABLE" };
    const key = workspaceKey(targetWorkspaceRoot);
    const startCheck = (): Promise<Record<string, unknown>> => cli.kaizenCommand(
      ports.root ?? "",
      ports.python(),
      ["C11", "--action", "check", "--workspace-root", targetWorkspaceRoot],
      60_000,
    ).catch((error) => ({
      status: "ERROR",
      code: "MODEL_CATALOG_CHECK_FAILED",
      message: error instanceof Error ? error.message : String(error),
    }));
    if (force) {
      let forced = forcedChecks.get(key);
      if (!forced) {
        const current = checks.get(key);
        if (current) await current;
        forced = forcedChecks.get(key);
        if (!forced) {
          checks.delete(key);
          const operation = startCheck().finally(() => forcedChecks.delete(key));
          forcedChecks.set(key, operation);
          checks.set(key, operation);
          forced = operation;
        }
      }
      const result = await forced;
      if (result.status !== "OK") checks.delete(key);
      return result;
    }
    let operation = checks.get(key);
    if (!operation) {
      operation = startCheck();
      checks.set(key, operation);
      void operation.then((result) => {
        if (result.status !== "OK") return;
        const reload = ports.reloadCapabilitySnapshots();
        if (reload) void reload.catch((error: unknown) => ports.log(`capability snapshot reload failed error=${logField(error instanceof Error ? error.message : String(error))}`));
      });
    }
    const result = await operation;
    if (result.status !== "OK") checks.delete(key);
    return result;
  }

  async function mutate(
    action: "relink" | "delete",
    targetId: string,
    modelId: string,
    modelPath?: string,
  ): Promise<Record<string, unknown>> {
    if (!ports.root || !ports.workspaceRoot) return { status: "DENIED", code: "KAIZEN_ROOT_UNAVAILABLE" };
    const key = workspaceKey(ports.workspaceRoot);
    checks.set(key, Promise.resolve({ status: "OK" }));
    try {
      const result = await cli.kaizenCommand(ports.root, ports.python(), [
        "C11", "--action", action, "--workspace-root", ports.workspaceRoot,
        "--target-id", targetId, "--model-id", modelId,
        ...(modelPath ? ["--path", modelPath] : []),
      ], 60_000);
      if (result.status !== "OK") checks.delete(key);
      return result;
    } catch (error) {
      checks.delete(key);
      throw error;
    }
  }

  function showMutation(result: Record<string, unknown>, modelId: string, action: "relink" | "delete"): boolean {
    const text = UI_TEXT.modelRecovery;
    if (result.status !== "OK") {
      const code = typeof result.code === "string" ? result.code : "DENIED_MODEL_CATALOG_RECONCILE";
      void vscode.window.showWarningMessage(text.denied(code));
      return false;
    }
    void vscode.window.showInformationMessage(action === "relink" ? text.relinked(modelId) : text.deleted(modelId));
    return true;
  }

  async function recoverModel(request: ModelRecoveryRequest): Promise<boolean> {
    const text = UI_TEXT.modelRecovery;
    const expectedTarget = request.model.storage_kind === "ollama_manifest" ? "ollama"
      : request.model.storage_kind === "gguf" ? "llama_cpp"
      : request.model.storage_kind === "huggingface_snapshot" ? "transformers" : undefined;
    if (!expectedTarget || expectedTarget !== request.targetId || !ports.root || !ports.workspaceRoot) {
      void vscode.window.showWarningMessage(text.invalidTarget);
      return false;
    }
    if (request.action === "relink") {
      const folder = request.model.storage_kind === "huggingface_snapshot";
      const location = request.model.locations?.[0];
      const defaultPath = location ? (folder ? location : path.dirname(location)) : ports.runtimeDevroot;
      const selected = await vscode.window.showOpenDialog({
        canSelectFiles: !folder,
        canSelectFolders: folder,
        canSelectMany: false,
        ...(defaultPath && path.isAbsolute(defaultPath) ? { defaultUri: vscode.Uri.file(defaultPath) } : {}),
        ...(request.model.storage_kind === "gguf" ? { filters: { "GGUF model": ["gguf"] } } : {}),
        title: text.findTitle(request.model.id, folder),
      });
      if (!selected?.[0]) return false;
      return showMutation(await mutate("relink", request.targetId, request.model.id, selected[0].fsPath), request.model.id, "relink");
    }
    if (request.action === "delete") {
      const accepted = await vscode.window.showWarningMessage(
        text.deleteWarning(request.model.id, request.model.locations ?? []),
        { modal: true },
        text.deleteAction,
      );
      if (accepted !== text.deleteAction) return false;
      return showMutation(await mutate("delete", request.targetId, request.model.id), request.model.id, "delete");
    }
    const source = request.model.source_ref?.trim();
    if (!source || request.model.storage_kind === "gguf") {
      void vscode.window.showWarningMessage(text.sourceUnavailable(request.model.id));
      return false;
    }
    const accepted = await vscode.window.showWarningMessage(
      text.redownloadWarning(request.model.id, source),
      { modal: true },
      text.redownloadAction,
    );
    if (accepted !== text.redownloadAction) return false;
    let terminal: vscode.Terminal;
    if (request.model.storage_kind === "ollama_manifest") {
      if (!ports.runtimeDevroot) {
        void vscode.window.showWarningMessage(text.devrootUnavailable);
        return false;
      }
      const catalog = await discoverLocalRuntimeProfiles(ports.runtimeDevroot);
      ports.runtimeCatalog.set(catalog);
      const profile = catalog.active.ollama;
      if (!profile) {
        void vscode.window.showWarningMessage(text.runtimeUnavailable);
        return false;
      }
      // UIX-092: the ollama binary is an executable action that never reaches the interpreter supplier.
      ports.assertExecutable("ollama pull");
      await verifyRuntimeExecutable(profile);
      terminal = vscode.window.createTerminal({
        name: text.downloadTerminal(request.model.id),
        shellPath: profile.executable,
        shellArgs: ["pull", source],
        cwd: profile.runtimeDirectory,
        env: {
          OLLAMA_HOST: profile.baseUrl.replace(/\/v1\/?$/, ""),
          OLLAMA_MODELS: path.join(ports.runtimeDevroot, "Ollama", "models"),
        },
      });
    } else {
      if (!ports.runtimeDevroot) {
        void vscode.window.showWarningMessage(text.devrootUnavailable);
        return false;
      }
      terminal = vscode.window.createTerminal({
        name: text.downloadTerminal(request.model.id),
        shellPath: ports.python(),
        shellArgs: [
          path.join(ports.root, "support_scripts", "model_catalog_download.py"),
          "--model-id", source,
          "--target-root", path.join(ports.runtimeDevroot, "models", "hub"),
        ],
        cwd: ports.root,
      });
    }
    terminal.show();
    void vscode.window.showInformationMessage(text.downloadStarted(request.model.id));
    return true;
  }

  async function snapshotCapabilities(
    targetWorkspaceRoot: string,
    forceModelCatalogCheck = false,
  ): Promise<CapabilitiesResult> {
    const check = ensure(targetWorkspaceRoot, forceModelCatalogCheck);
    if (forceModelCatalogCheck) {
      const reconciliation = await check;
      if (reconciliation.status !== "OK") {
        ports.log(`model catalog check status=${logField(reconciliation.status ?? "unknown")} code=${logField(reconciliation.code ?? "unknown")}`);
      }
    } else {
      void check.then((reconciliation) => {
        if (reconciliation.status !== "OK") {
          ports.log(`model catalog check status=${logField(reconciliation.status ?? "unknown")} code=${logField(reconciliation.code ?? "unknown")}`);
        }
      });
    }
    const raw = await ports.sessionReadClient.capabilitiesSnapshot(targetWorkspaceRoot);
    const rawEngines = (raw as { engines?: unknown }).engines;
    const rawProviderTargets = (raw as { provider_targets?: unknown }).provider_targets;
    const result = raw as CapabilitiesResult;
    result.engines = Array.isArray(rawEngines) ? rawEngines.flatMap((engine) => normalizeEngineCapability(engine)) : [];
    result.provider_targets = normalizeProviderTargetCapabilities(rawProviderTargets);
    const targeting = normalizeWorkspaceTargeting((raw as { workspace_targeting?: unknown }).workspace_targeting);
    if (targeting) result.workspace_targeting = targeting; else delete result.workspace_targeting;
    return result;
  }

  return { snapshotCapabilities, recoverModel };
}
