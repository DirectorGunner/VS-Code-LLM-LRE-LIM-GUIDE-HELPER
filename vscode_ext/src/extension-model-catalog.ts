/** Capability snapshot hydration and owner-confirmed model recovery actions. */

import * as path from "path";
import * as vscode from "vscode";
import type { ModelRecoveryRequest } from "./conversationController";
import {
  discoverLocalRuntimeProfiles,
  type LocalRuntimeCatalog,
  verifyRuntimeExecutable,
} from "./localRuntimeProfiles";
import {
  normalizeEngineCapability,
  normalizeProviderTargetCapabilities,
  normalizeWorkspaceTargeting,
} from "./sessionClient";
import type { CapabilitiesResult } from "./sessionTypes";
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
  /** Central trust gate, for the ollama pull terminal that does not go through `python()`. */
  assertExecutable(action: string): void;
  sessionReadClient: SessionReadClient;
  runtimeCatalog: {
    get(): LocalRuntimeCatalog;
    set(value: LocalRuntimeCatalog): void;
  };
  log(message: string): void;
}

/**
 * Create one activation-scoped controller. No kaizen.py command checks or changes the model catalog outside a
 * task, so a requested check is logged as unavailable, and relink and delete warn that they are unavailable.
 */
export function createModelCatalogController(ports: ModelCatalogPorts): ModelCatalogController {
  async function recoverModel(request: ModelRecoveryRequest): Promise<boolean> {
    const text = UI_TEXT.modelRecovery;
    const expectedTarget = request.model.storage_kind === "ollama_manifest" ? "ollama"
      : request.model.storage_kind === "gguf" ? "llama_cpp"
      : request.model.storage_kind === "huggingface_snapshot" ? "transformers" : undefined;
    if (!expectedTarget || expectedTarget !== request.targetId || !ports.root || !ports.workspaceRoot) {
      void vscode.window.showWarningMessage(text.invalidTarget);
      return false;
    }
    if (request.action === "relink" || request.action === "delete") {
      void vscode.window.showWarningMessage(text.catalogUnavailable);
      return false;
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
      // The ollama binary is an executable action that never reaches the interpreter supplier.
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
          path.join(ports.root, "vscode_ext", "scripts", "model_catalog_download.py"),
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
    if (forceModelCatalogCheck) ports.log("model catalog check unavailable: no kaizen.py command runs it outside a task");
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
