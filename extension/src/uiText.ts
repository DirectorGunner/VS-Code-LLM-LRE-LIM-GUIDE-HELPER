const UNTITLED_CONVERSATION = "(Untitled conversation)";

/** UIX-035: compact staleness suffix for a capability entry hydrated from a persisted snapshot
 * (ARC-039). Returns undefined for a freshly live-confirmed entry (no probed_at) or an unparseable
 * stamp, so the label CLEARS the moment a live pass confirms the entry. Never invents availability -- it
 * only describes WHEN the recorded state was last validated. `now` is injectable for deterministic tests. */
export function snapshotAgeLabel(probedAt: string | undefined, now: number = Date.now()): string | undefined {
  if (!probedAt) return undefined;
  const probed = Date.parse(probedAt);
  if (!Number.isFinite(probed)) return undefined;
  const seconds = Math.max(0, Math.floor((now - probed) / 1000));
  if (seconds < 60) return "validated just now";
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `validated ${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `validated ${hours}h ago`;
  const days = Math.floor(hours / 24);
  return `validated ${days}d ago`;
}

/** UIX-019: the built-in language; the only pack that ships today. Unknown ids resolve back to this. */
export const DEFAULT_LANGUAGE = "en";

/** Replaceable host-owned user text boundary for future localization. */
export const UI_TEXT = {
  sessions: {
    untitled: "Untitled session",
    copyCommandTitle: "Copy Session ID",
    copyTooltip: (sessionId: string, fullName: string): string => `click to copy ID: ${sessionId}\n${fullName}`,
  },
  // UIX-083 (MUST): every host-owned native dialog title routes through this map, never a literal.
  dialogs: {
    addFileContext: "Add governed file context",
    openFileInViewer: "Open a workspace file in the file viewer",
    addImages: (remaining: number): string => `Add up to ${remaining} image${remaining === 1 ? "" : "s"}`,
    externalFile: {
      importAction: "Import Copy...",
      confirm: (sourcePath: string, workspaceRoot: string): string =>
        `The selected file is outside the active workspace. Agent Kaizen can import it as a new workspace copy without sending the external path to the engine or overwriting an existing file.\n\nSelected: ${sourcePath}\nWorkspace: ${workspaceRoot}`,
      saveTitle: "Save a new governed context copy inside the active workspace",
      saveLabel: "Import Copy",
      filesystemOnly: "Governed file context must use a filesystem path",
    },
  },
  codeAudit: {
    title: "Code Audit",
    filtersLabel: "Code Audit filters",
    statusUnavailable: "Code Audit status is unavailable.",
    noSnapshot: "No completed Code Audit snapshot is available.",
    noMatchingFindings: "No findings match the current filters and search.",
    snapshotChanged: "Code Audit snapshot changed during refresh; refresh again.",
    alreadyRunning: "A Code Audit is already running.",
    lineNoLongerExists: (line: number, path: string): string =>
      `Line ${line} no longer exists in ${path}.`,
    lastComplete: (completedAt: string, count: number): string =>
      `Last complete snapshot: ${count} finding${count === 1 ? "" : "s"}, completed ${completedAt}.`,
    running: (checked: number, total: number, stale: boolean): string =>
      `${stale ? "Stale audit" : "Audit running"}: ${checked} of ${total} files checked.`,
    runAction: "Run Audit",
    refreshAction: "Refresh",
    searchLabel: "Search returned finding metadata",
    typeLabel: "Finding type",
    severityLabel: "Severity",
    allTypes: "All finding types",
    allSeverities: "All severities",
    severityLabels: {
      MUST: "MUST",
      SHOULD: "SHOULD",
    },
    openSource: (location: string): string => `Open ${location} in the editor`,
    observed: (value: string): string => `Observed: ${value}`,
    limit: (value: string): string => `Limit: ${value}`,
    pageStatus: (start: number, end: number, total: number): string =>
      `${start}\u2013${end} of ${total}`,
    previousAction: "Previous page",
    nextAction: "Next page",
    terminalName: "Agent Kaizen Code Audit",
    terminalMessage: "Running Q11 Code Audit in this visible terminal. Press Ctrl+C to stop it.\r\n",
    findingTypes: {
      "code-line-count": "Code line count",
      "comment-docstring-line-count": "Comment/docstring line count",
      "line-character-count": "Line character count",
      "whole-file-token-count": "Whole-file token count",
      "file-name-length": "File name length",
      "directory-name-length": "Directory name length",
      "repository-path-length": "Repository path length",
      "repository-path-depth": "Repository path depth",
      "positional-name": "Positional name",
      "module-independence": "Module independence",
      "filename-purpose": "Filename purpose",
      "directory-purpose": "Directory purpose",
      "reviewer-unconfigured": "Filename reviewer unconfigured",
      "reviewer-unavailable": "Filename reviewer unavailable",
    },
  },
  // ARC-018/UIX-003/UIX-021 (fix F2 runtime truth): the Start-runtime four-state wording. State (a)
  // owned terminal live + endpoint ready, (b) reachable external endpoint (never described with the words
  // "already running"), (c) visible launch, (d) distinct port/terminal conflict. UIX-083: every string the
  // start flow and the Fleet tree surface for local runtimes routes through this map, never a literal.
  localRuntime: {
    devrootUnavailable: "DEVROOT is unavailable; the selected local runtime cannot be started.",
    selectProfileFirst: "Select an installed local runtime profile first.",
    selectGgufTitle: "Select one DEVROOT-contained GGUF model for llama.cpp",
    startingProgress: (platform: string, version: string): string => `Starting ${platform} ${version}`,
    ownedRunning: (label: string): string =>
      `The ${label} runtime managed by Agent Kaizen is running in its visible terminal; its model catalog is being refreshed.`,
    externalEndpoint: (label: string, endpoint: string): string =>
      `A reachable external ${label} endpoint is serving ${endpoint}. Agent Kaizen uses it but does not manage or stop it; its model catalog is being refreshed.`,
    waitCancelled: (label: string): string =>
      `Stopped waiting for ${label}; its visible terminal remains under your control. Use Detect Services when it is ready.`,
    notReady: (label: string): string =>
      `The selected ${label} runtime did not expose a usable model catalog. Inspect its visible terminal, then use Detect Services.`,
    conflict: (detail: string): string => `Local runtime conflict: ${detail}`,
    launchFailed: (detail: string): string => `Local runtime launch failed: ${detail}`,
    engineEnsureFailed: (label: string): string =>
      `The ${label} runtime is ready, but the Kaizen engine could not be started to load its catalog. Use Detect Services in a chat.`,
    capabilityRefreshFailed: (label: string): string =>
      `The ${label} runtime is ready, but Agent Kaizen could not refresh its model catalog. Use Detect Services in a chat to load it.`,
    externalDescription: (label: string): string => `${label} reachable at an external endpoint Agent Kaizen does not manage`,
    externalTooltip: (label: string): string =>
      `A ${label} endpoint answers on its configured loopback port, but no Agent Kaizen terminal owns that process. Agent Kaizen uses the endpoint for model catalogs and cannot stop it; stop it from whatever started it.`,
  },
  modelRecovery: {
    findTitle: (model: string, folder: boolean): string => `Find ${folder ? "snapshot folder" : "model file"} for ${model}`,
    deleteAction: "Delete model record",
    deleteWarning: (model: string, locations: readonly string[]): string =>
      `Delete only the persisted local model-catalog record for ${model}?\n\nRecorded locations:\n${locations.length ? locations.join("\n") : "None"}\n\nNo model files will be deleted.`,
    redownloadAction: "Start re-download",
    redownloadWarning: (model: string, source: string): string =>
      `Re-download ${model} from ${source}?\n\nThe command will run in a visible terminal that you can stop. Agent Kaizen will not claim the model is available until a later catalog check succeeds.`,
    sourceUnavailable: (model: string): string => `No trusted download source is recorded for ${model}. Use Find new location instead.`,
    devrootUnavailable: "DEVROOT is unavailable; the selected model cannot be re-downloaded.",
    runtimeUnavailable: "Select a validated Ollama runtime in Fleet & Engines before re-downloading this model.",
    invalidTarget: "The selected persisted model has an invalid recovery target. Detect Services and retry.",
    denied: (code: string): string => `Model catalog recovery was denied [${code}].`,
    failed: (detail: string): string => `Model catalog recovery failed: ${detail}`,
    relinked: (model: string): string => `Validated and saved the new location for ${model}.`,
    deleted: (model: string): string => `Deleted the persisted catalog record for ${model}; no model files were removed.`,
    downloadTerminal: (model: string): string => `Agent Kaizen model download: ${model}`,
    downloadStarted: (model: string): string => `Re-download started for ${model} in a visible terminal. Use Detect Services after it completes.`,
  },
  pruneConversation: {
    action: "Prune conversation",
    untitled: UNTITLED_CONVERSATION,
    warning: (sessionId: string, title: string | undefined, active: boolean): string =>
      `${active ? "The active thread will be closed first. " : ""}Pruning will permanently delete all related Kaizen database data for this conversation.\n\nTitle: ${title ?? UNTITLED_CONVERSATION}\nThread ID: ${sessionId}\n\nThis deletion may be unrecoverable.`,
    errors: {
      invalidIdentity: "The conversation identity is invalid",
      actionPending: "A conversation action is in progress",
      refreshRequired: "Refresh Conversation history before pruning this thread",
      running: "Stop or kill the running turn before pruning this conversation",
      responseInvalid: "Session prune returned an invalid or mismatched commit receipt",
      denied: "Conversation prune denied",
      historyRefreshFailed: "Conversation history refresh failed after prune",
      failed: "Conversation prune failed",
    },
  },
} as const;

export type HostTextMap = typeof UI_TEXT;

/**
 * UIX-019: the host-side language-pack registry. English is the built-in map; a future pack registers a
 * partial override here and every host string resolves through the selected pack with English fallback.
 * Only "en" ships today; the seam is the deliverable, not a second language.
 */
const HOST_PACKS: Readonly<Record<string, HostTextMap>> = {
  [DEFAULT_LANGUAGE]: UI_TEXT,
};

/** Return the host text pack for a language id, falling back to the built-in English map for any unknown id. */
export function resolveHostTextPack(language: string | undefined): HostTextMap {
  return (language && HOST_PACKS[language]) || HOST_PACKS[DEFAULT_LANGUAGE];
}
