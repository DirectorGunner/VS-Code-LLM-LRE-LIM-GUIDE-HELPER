/**
 * kaizen.startLocalRuntime orchestration (fix F2 runtime truth + F4 fleet refresh), extracted from the
 * extension.ts activation closure into a vscode-free seam (the engineCommands.ts pattern) so node:test can
 * assert the four-state contract (ARC-018/ARC-021, UIX-003/UIX-021) and the refresh emissions.
 * The decision is endpointReady x owned, never endpointReady alone:
 *   (a) owned terminal live AND endpoint ready -> reveal the owned terminal; managed-running wording;
 *   (b) endpoint ready but unowned             -> truthful external-endpoint wording, never "already running";
 *   (c) endpoint unavailable                   -> launch in a visible, user-stoppable terminal;
 *   (d) port/terminal conflict                 -> distinct conflict wording, not a generic launch failure.
 * Fleet & Engines convergence never rides the poll: the seam re-syncs runtime liveness and refreshes the
 * tree before the spawn decision, after spawn, after readiness (proven or failed — a terminal that died
 * during the wait drops running/Stop immediately), after engine ensure, in the catch, and finishes with
 * the same full refresh kaizen.startDaemon awaits at completion. All wording resolves through the host
 * text map (uiText.ts localRuntime), never a literal.
 */

import type { LocalRuntimePlatform, LocalRuntimeProfile } from "./localRuntimeProfiles";
import { LocalRuntimeConflictError } from "./localRuntimeTerminal";
import type { HostTextMap } from "./uiText";

/** The host text pack section every start-flow string resolves through (UIX-083). */
export type RuntimeStartText = HostTextMap["localRuntime"];
export type RuntimeActivityState = "starting" | "owned" | "external" | "cancelled" | "failed";

/** GGUF model resolution for llama.cpp cold starts; "invalid" has already surfaced its own message. */
export type ModelSelection =
  | { outcome: "selected"; modelPath?: string }
  | { outcome: "cancelled" }
  | { outcome: "invalid" };

/** Injected side-effects for the start handler; kept narrow so tests can fake and count each one. */
export interface RuntimeStartPorts<THandle = unknown> {
  /** True when DEVROOT resolves; false surfaces the installer guidance. */
  devrootAvailable(): boolean;
  /** Re-discover installed profiles into the store so a stale catalog never resolves a profile. */
  discoverCatalog(): Promise<void>;
  /** Resolve the target/active profile (may quick-pick); undefined surfaces the select-first guidance. */
  resolveProfile(): Promise<LocalRuntimeProfile | undefined>;
  /** One bounded catalog probe of the configured loopback endpoint (shape only, no ownership claim). */
  endpointReady(profile: LocalRuntimeProfile): Promise<boolean>;
  /** Reveal the exact selected profile's live owned terminal; true only when one exists (state a). */
  revealOwnedTerminal(profile: LocalRuntimeProfile): boolean;
  /** Resolve the launch model for llama.cpp cold starts. */
  selectModel(profile: LocalRuntimeProfile): Promise<ModelSelection>;
  /** Verify + launch the visible user-stoppable terminal (state c); throws LocalRuntimeConflictError on (d). */
  launchTerminal(profile: LocalRuntimeProfile, modelPath: string | undefined): Promise<{ created: boolean; handle: THandle }>;
  /** Bounded, cancellable readiness wait against the launched terminal. */
  waitForReady(profile: LocalRuntimeProfile, started: THandle): Promise<{ ready: boolean; cancelled: boolean }>;
  /** Turn-starting engine guard (ARC-039): a stopped daemon must start to persist the catalog snapshot. */
  ensureEngine(): Promise<{ ok: boolean; code?: string }>;
  /** Post-start capability refresh; false = it could not run (surfaced by the seam, never swallowed). */
  refreshCapabilities(): Promise<boolean>;
  /** Record the last observed endpoint externality for the platform's Fleet row (state b). */
  markExternal(platform: LocalRuntimePlatform, external: boolean): void;
  /** Project the same lifecycle transition into every open Agent Kaizen Chat status strip. */
  runtimeActivity(platform: LocalRuntimePlatform, state: RuntimeActivityState): void;
  /** syncRuntimeRunning() + fleet.refresh(): one immediate tree-convergence emission. */
  syncFleet(): void;
  /** The full `await refresh()` at completion (the startDaemon:474 pattern). */
  completeRefresh(): Promise<void>;
  info(message: string): void;
  warn(message: string): void;
  log(message: string): void;
}

/** Human label for a runtime platform, matching the Fleet tree rows. */
export function runtimePlatformLabel(platform: LocalRuntimePlatform): string {
  return platform === "ollama" ? "Ollama" : "llama.cpp";
}

/**
 * Start (or truthfully describe) the selected local runtime. Returns true only when the runtime's
 * catalog endpoint is proven usable — owned (a), external (b), or freshly launched and ready (c).
 */
export async function runStartLocalRuntime<THandle>(ports: RuntimeStartPorts<THandle>, text: RuntimeStartText): Promise<boolean> {
  if (!ports.devrootAvailable()) {
    ports.warn(text.devrootUnavailable);
    return false;
  }
  await ports.discoverCatalog();
  // Pre-spawn-decision truth: a runtime terminal killed since the last poll must not still render Stop.
  ports.syncFleet();
  const profile = await ports.resolveProfile();
  if (!profile) {
    ports.info(text.selectProfileFirst);
    return false;
  }
  const label = runtimePlatformLabel(profile.platform);
  let runtimeProven = false;
  try {
    const endpointReady = await ports.endpointReady(profile);
    let modelPath: string | undefined;
    if (!endpointReady && profile.platform === "llama.cpp") {
      const selection = await ports.selectModel(profile);
      if (selection.outcome !== "selected") return false;
      modelPath = selection.modelPath;
    }
    if (endpointReady) {
      // endpointReady x owned: only a live Kaizen terminal proves process ownership (state a). A healthy
      // endpoint alone stays external (state b) — used, never managed, and never called "already running".
      const owned = ports.revealOwnedTerminal(profile);
      ports.markExternal(profile.platform, !owned);
      ports.runtimeActivity(profile.platform, owned ? "owned" : "external");
      runtimeProven = true;
      ports.log(`runtime endpoint reused ownership=${owned ? "owned-terminal" : "external"} platform=${profile.platform} selection=${profile.selectionId}`);
      ports.syncFleet();
      ports.info(owned ? text.ownedRunning(label) : text.externalEndpoint(label, profile.baseUrl));
    } else {
      ports.runtimeActivity(profile.platform, "starting");
      const started = await ports.launchTerminal(profile, modelPath);
      ports.markExternal(profile.platform, false);
      ports.log(`runtime terminal ${started.created ? "created" : "reused"} platform=${profile.platform} selection=${profile.selectionId}`);
      // After spawn the owned row and its Stop appear immediately, never on the next poll.
      ports.syncFleet();
      const { ready, cancelled } = await ports.waitForReady(profile, started.handle);
      if (!ready) {
        // A terminal that died during the wait must drop running/Stop now, not at the next poll tick.
        ports.syncFleet();
        ports.runtimeActivity(profile.platform, cancelled ? "cancelled" : "failed");
        if (cancelled) ports.info(text.waitCancelled(label));
        else ports.warn(text.notReady(label));
        return false;
      }
      ports.syncFleet();
      ports.runtimeActivity(profile.platform, "owned");
      runtimeProven = true;
      ports.log(`runtime ready platform=${profile.platform} selection=${profile.selectionId}`);
    }
    const ensured = await ports.ensureEngine();
    // After engine ensure (success or failure) the Daemon/Engines rows re-render before the slow refresh.
    ports.syncFleet();
    const refreshed = await ports.refreshCapabilities();
    if (!ensured.ok) {
      ports.log(`runtime ready but engine ensure failed code=${ensured.code ?? ""}`);
      ports.warn(text.engineEnsureFailed(label));
    } else if (!refreshed) {
      // fix F2: the capability refresh's transport failure surfaces truthfully instead of a silent log.
      ports.warn(text.capabilityRefreshFailed(label));
    }
    // Completion mirrors kaizen.startDaemon: one awaited full refresh so the tree converges without polling.
    await ports.completeRefresh();
    return true;
  } catch (error) {
    // A failed launch re-renders truthfully too (the spawn-time row may already be stale).
    ports.syncFleet();
    if (!runtimeProven) ports.runtimeActivity(profile.platform, "failed");
    const message = error instanceof Error ? error.message : String(error);
    if (error instanceof LocalRuntimeConflictError) ports.warn(text.conflict(message));
    else ports.warn(text.launchFailed(message));
    return false;
  }
}
