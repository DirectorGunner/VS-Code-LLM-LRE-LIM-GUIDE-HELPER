import type { ConversationSnapshot, LocalRuntimeActivity } from "../webviewProtocol";

/** UIX-019: the built-in webview language; the only pack that ships today. Unknown ids resolve back to this. */
export const DEFAULT_LANGUAGE = "en";

/** Replaceable wording for newly added conversation identity, view, and prune controls. */
export const uiText = {
  views: {
    source: "Source",
    markdown: "Markdown",
    html: "HTML",
  },
  viewLabels: {
    source: "Source",
    markdown: "MD",
    html: "HTML",
  },
  viewPickerTitle: (label: string): string => `Change conversation view; current view is ${label}`,
  viewOptionTitle: (label: string): string => `Switch conversation view to ${label}`,
  viewChanged: (label: string): string => `Conversation view changed to ${label}.`,
  openFileAction: "Open file…",
  openFileActionTitle: "Open a workspace file in the file viewer",
  fileViewer: {
    open: (label: string): string => `View ${label}`,
    close: "Close file viewer",
    closeAriaLabel: "Close the file viewer",
    pickerTitle: (label: string): string => `Change file view; current view is ${label}`,
    optionTitle: (label: string): string => `Switch file view to ${label}`,
    changed: (label: string): string => `File view changed to ${label}.`,
    openInEditor: (label: string): string => `Open ${label} in the editor`,
    save: "Save",
    saveTitle: (label: string): string => `Save ${label}`,
    undo: "Undo",
    undoTitle: (label: string): string => `Revert ${label} to the last loaded content`,
    loading: "Loading file…",
    saved: (label: string): string => `Saved ${label}.`,
    dirty: "Unsaved changes",
    previewTooLarge: "Markdown preview is limited to 4 MiB; showing source.",
    previewFailed: "Markdown preview failed; showing source.",
    previewUnavailable: "The saved file could not be loaded for preview.",
    mermaidFailed: "Mermaid diagram failed to render; showing source.",
  },
  codeAudit: {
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
    warningAria: (label: string, count: number): string =>
      `${label}, ${count}. Open Code Audit.`,
    warningTitle: (label: string): string => `Open Code Audit filtered to ${label}`,
  },
  copyThreadTitle: (threadId: string): string => `Copy the full Thread ID ${threadId} to the clipboard`,
  copyHistoryThreadTitle: (title: string): string => `Copy the full Thread ID for ${title} to the clipboard`,
  copyThreadUnavailable: "Open a conversation before copying its Thread ID",
  pruneActiveTitle: "Permanently delete all related Kaizen database data for this conversation",
  pruneHistoryTitle: (title: string, threadId: string): string => `Permanently delete all related Kaizen database data for ${title} (${threadId})`,
  pruneUnavailable: "Open a conversation before pruning it",
  pruneRunning: "Stop or kill the running conversation before pruning it",
  /**
   * UIX-009/017: the status strip absorbs turn progress. These synthesized local states render in the
   * strip when no fresher backend step or streaming turn event exists; the strip is now the single
   * turn-progress surface (there is no separate turn-activity row) and the elapsed timer renders at the
   * strip's right, left of the Stop icon.
   */
  turnActivity: {
    submitting: "Sending your message to Agent Kaizen…",
    starting: "Request accepted. Starting the model turn…",
    working: "Agent Kaizen is working on your request…",
    reconnecting: "Connection lost; this run may still be working. Reconnecting…",
    stopRequested: "Stop requested; waiting for the current operation to end…",
    stopped: (state: string): string => `Conversation stopped: ${state}.`,
    elapsed: (value: string): string => `Elapsed ${value}`,
    /** Streamed deltas keep the line fresh with a growing reply-size indicator (chars already on-hand). */
    respondingSized: (chars: number): string => `Model responding… (${chars} chars)`,
    /** A running tool span observed on the transcript. */
    tool: (name: string): string => `Running ${name}…`,
    /** The durable assistant reply has landed for this turn. */
    replied: "Model reply received.",
  },
  /** UIX-079/018: icon-only Stop control at the right of the status strip; disabled rules unchanged (UIX-014). */
  turnStop: {
    stop: "Stop the Kaizen engine",
    requested: "Kaizen engine stop requested…",
    stopping: "Stopping the Kaizen engine…",
    disabled: "No active Kaizen engine is available to stop",
  },
  /**
   * UIX-017: deterministic status-strip step text. Keys are `<scope>.<stage>` (the `turn:<agentRunId>`
   * scope is collapsed to `turn`); each entry maps the start and the finish state. Unknown ids fall back
   * to the verbatim `scope stage code` string so a new daemon step is always legible, never blank.
   */
  statusStrip: {
    checking: "Checking daemon status\u2026",
    daemon: (state: ConversationSnapshot["connection"]["state"]): string => {
      switch (state) {
        case "stopped": return "Daemon off.";
        case "starting": return "Daemon starting\u2026";
        case "connected": return "Daemon running.";
        case "unavailable": return "Daemon unavailable.";
      }
    },
    runtime: (platform: LocalRuntimeActivity["platform"], state: LocalRuntimeActivity["state"]): string => {
      const label = platform === "ollama" ? "Ollama" : "llama.cpp";
      switch (state) {
        case "starting": return `Starting ${label} runtime…`;
        case "owned": return `${label} runtime is running.`;
        case "external": return `Using external ${label} endpoint.`;
        case "stopping": return `Stopping ${label} runtime…`;
        case "stopped": return `${label} runtime stopped.`;
        case "cancelled": return `${label} readiness wait cancelled.`;
        case "failed": return `${label} runtime did not start.`;
      }
    },
    step: (scope: string, stage: string, state: "start" | "finish", code: string): string => {
      const key = `${scope.startsWith("turn:") ? "turn" : scope}.${stage}`;
      const entry = STATUS_STRIP_STEPS[key];
      const text = entry?.[state];
      if (text) return text;
      // Verbatim fallback keeps every unmapped deterministic step legible.
      return `${scope} ${stage} ${code}`.trim();
    },
  },
  /** UIX-016: one fixed-label Files composer control; its dropdown lists only staged items (UIX-013). */
  fileSelection: {
    idle: "Files",
    staged: (_count: number): string => "Files",
    idleTitle: "Attach a file as governed context; external files are imported as workspace copies",
    stagedTitle: (count: number): string => `${count} file${count === 1 ? "" : "s"} staged as governed context`,
    /** UIX-010/081: File Selection degrades disabled-not-hidden; each denial carries its truthful reason. */
    deniedObserve: "File selection is unavailable in Observe mode",
    deniedPending: "File selection is unavailable while a turn is pending",
    deniedUnsupported: "The selected provider does not support governed file context",
    selectMore: "Select more files…",
    selectMoreTitle: "Attach another file as governed context; external files are imported as workspace copies",
    addSelection: "Add editor selection",
    addSelectionTitle: "Attach the current editor selection as governed context",
    remove: (label: string): string => `Remove ${label}`,
    /** UIX-020: the owner's default wording is the base string; when the host resolves an effective limit
     * it appends the applied numbers and scope so the cap notice states the limit actually enforced. */
    capNotice: (applied?: { maxFiles: number; maxTotalKib: number; scope: string }): string =>
      `Max files selected for selected model${applied ? ` (${applied.maxFiles} files / ${applied.maxTotalKib} KB for ${applied.scope})` : ""}`,
    selectionKind: "selection",
    tokens: (count: number): string => `~${count} tokens`,
    tokensUnknown: "size pending",
    tooltip: (path: string, size: string, modified: string | undefined, importedFrom?: string): string =>
      `${importedFrom ? `Imported from ${importedFrom} · workspace copy ` : ""}${path} · ${size}${modified ? ` · ${importedFrom ? "source modified" : "modified"} ${modified}` : ""}`,
    changed: (label: string): string => `File Selection: ${label}.`,
  },
  /** UIX-083: staged governed-context chip wording relocated out of the renderer. */
  contextChips: {
    remove: (label: string): string => `Remove ${label}`,
    kindFile: "file",
    kindSelection: "selection",
  },
  /** UIX-083: image attachment chip wording relocated out of the renderer. */
  imageChips: {
    remove: (label: string): string => `Remove ${label}`,
    label: (label: string, size: string): string => `${label} (${size})`,
  },
  provider: {
    localPrefix: "Local:",
    localLabel: (label: string): string => `Local: ${label}`,
    llamaCpp: "llama.cpp",
  },
  profileSelectors: {
    provider: "Select a provider",
    discoverProviders: "Detect Services to load choices",
    providerTitle: (label: string, reason: string): string => `${label}. ${reason}`,
    providerTitleEmpty: "Select the provider surface for the next conversation",
    effortAfterProvider: "Select a provider to view effort options",
    permissionAfterProvider: "Select a provider to view permission modes",
    /** UIX-010/079: compact closed Permission label pre-selection; the full instruction rides the open menu, title, and aria. */
    permissionClosed: "Perm",
    permissionTitle: (value: string): string => `Permission mode: ${value}`,
    modelTitle: (value: string): string => `Model: ${value}`,
    permissionUnavailable: "No permission modes advertised",
    authenticationAfterProvider: "Select a provider to view authentication modes",
    authenticationUnavailable: "No authentication modes advertised",
  },
  observe: {
    instruction: (label: string, partial: boolean): string =>
      `Observe mode: prompt in ${label}; Agent Kaizen records provider-visible activity to the local Kaizen database.` +
      (label === "Codex CLI" || label === "Codex Extension"
        ? " Configured shared hook capture is partial; review and trust it in Codex via /hooks. Hook events cannot distinguish Codex CLI from Codex Extension and may omit transient provider-visible content."
        : partial
          ? " Partial capture: some provider-visible content may be unavailable."
          : ""),
    promptPlaceholder: (label: string): string => `Prompt in ${label} to capture provider-visible activity`,
    sendDenied: "Observe mode is read-only here [DENIED_PROVIDER_OBSERVE_ONLY]",
  },
  /** UIX-005: Provider/Model placeholder wording resolved from the availability code before the daemon message. */
  modelPlaceholder: {
    noProvider: "Select a provider first",
    discovering: "Discovering available models…",
    discoveryPending: "Model discovery pending",
    // Compact option text so it never truncates in the select; the full instruction rides the select title.
    runtimeNotRunning: "Runtime not running",
    runtimeNotRunningTitle: "Runtime not running. Use the Play button beside Service or Fleet & Engines.",
    unavailable: "Provider unavailable",
    noInstalledModels: "No installed models found - Detect Services",
    noAvailableModels: "No available models found - Detect Services",
    providerDefaultPreflight: "Provider default (resolved before prompt)",
    ready: "Select a model to enable Send",
  },
  localRuntime: {
    start: (label: string): string => `Start ${label} runtime…`,
  },
  modelRecovery: {
    unavailableLabel: (label: string): string => `${label} (unavailable)`,
    findLocation: "Find new location...",
    redownload: "Re-download model...",
    deleteRecord: "Delete model record...",
    details: (label: string, locations: readonly string[], checkedAt: string | undefined, code: string | undefined, message: string | undefined): string =>
      [`Model: ${label}`, `State: unavailable${code ? ` [${code}]` : ""}`, checkedAt ? `Checked: ${checkedAt}` : undefined, locations.length ? `Locations: ${locations.join("; ")}` : "Locations: none recorded", message].filter((value): value is string => !!value).join("\n"),
  },
} as const;

export type WebviewTextMap = typeof uiText;

/**
 * UIX-019: the webview language-pack registry. English is the built-in map; a future pack registers a
 * partial override here and every webview string resolves through the selected pack with English fallback.
 * The webview receives only the language id in the snapshot; it resolves the pack locally so the host never
 * ships resolved maps over the wire. Only "en" ships today — the seam is the deliverable.
 */
const WEBVIEW_PACKS: Readonly<Record<string, WebviewTextMap>> = {
  [DEFAULT_LANGUAGE]: uiText,
};

/** Return the webview text pack for a language id, falling back to the built-in English map for any unknown id. */
export function resolveTextPack(language: string | undefined): WebviewTextMap {
  return (language && WEBVIEW_PACKS[language]) || WEBVIEW_PACKS[DEFAULT_LANGUAGE];
}

/** UIX-016: compact, codicon-free file-type glyphs derived from the filename extension. */
const FILE_TYPE_GLYPHS: Readonly<Record<string, string>> = {
  ts: "TS", tsx: "TS", js: "JS", jsx: "JS", mjs: "JS", cjs: "JS",
  py: "PY", rs: "RS", go: "GO", java: "JV", c: "C", h: "H", cpp: "C+", cc: "C+", hpp: "H+", cs: "C#",
  json: "{}", yaml: "YM", yml: "YM", toml: "TM", xml: "<>", html: "<>", css: "##",
  md: "MD", txt: "TX", rst: "TX", sh: "$_", ps1: "$_", bat: "$_",
  png: "IM", jpg: "IM", jpeg: "IM", gif: "IM", webp: "IM", svg: "IM",
  pdf: "PD", zip: "ZP", sql: "DB",
};

/** Return a compact file-type glyph for a filename or path; unknown extensions get a neutral file glyph. */
export function fileTypeGlyph(name: string): string {
  const base = name.slice(Math.max(name.lastIndexOf("/"), name.lastIndexOf("\\")) + 1);
  const dot = base.lastIndexOf(".");
  const ext = dot > 0 ? base.slice(dot + 1).toLowerCase() : "";
  return FILE_TYPE_GLYPHS[ext] ?? "▤";
}

/** UIX-017: `<scope>.<stage>` → start/finish display text for the deterministic status strip. */
const STATUS_STRIP_STEPS: Readonly<Record<string, { start?: string; finish?: string }>> = {
  "daemon-start.core": { start: "Starting the engine core…", finish: "Engine core ready." },
  "daemon-start.loopback": { start: "Opening the loopback transport…", finish: "Loopback transport ready." },
  "daemon-start.fleet": { start: "Starting the fleet service…", finish: "Fleet service ready." },
  "daemon-start.local": { start: "Probing local model providers…", finish: "Local model providers probed." },
  "daemon-start.completion": { start: "Finishing engine startup…", finish: "Engine ready." },
  "daemon-start.ollama": { start: "Probing Ollama models…", finish: "Ollama models probed." },
  "daemon-start.claude": { start: "Probing Claude availability…", finish: "Claude availability probed." },
  "daemon-start.codex": { start: "Probing Codex availability…", finish: "Codex availability probed." },
  "capability-refresh.local": { start: "Refreshing local model providers…", finish: "Local model providers refreshed." },
  "capability-refresh.ollama": { start: "Probing Ollama models…", finish: "Ollama models probed." },
  "capability-refresh.claude": { start: "Probing Claude availability…", finish: "Claude availability probed." },
  "capability-refresh.codex": { start: "Probing Codex availability…", finish: "Codex availability probed." },
  "capability-refresh.diff": { start: "Publishing the updated model catalog…", finish: "Model catalog updated." },
  "capability-refresh.snapshot": { start: "Saving the model catalog snapshot…", finish: "Model catalog snapshot saved." },
  "capability-refresh.completion": { start: "Finishing model discovery…", finish: "Model discovery complete." },
  "turn.envelope": { start: "Validating your request…", finish: "Request validated." },
  "turn.context": { start: "Staging governed context…", finish: "Governed context staged." },
  "turn.worker-open": { start: "Opening the model worker…", finish: "Model worker ready." },
  "turn.prompt-compose": { start: "Composing the governed prompt…", finish: "Governed prompt composed." },
  "turn.backend-dispatch": { start: "Sending the request to the model…", finish: "Request sent to the model." },
  // UIX-017: the live generation phase. start lands when the backend begins producing output (and repeats
  // as coarse EVENTS_<n> progress markers); finish carries the turn's outcome code.
  "turn.generation": { start: "Model responding…", finish: "Model response complete." },
  "turn.finalization": { start: "Finalizing the turn…", finish: "Turn finalized." },
};
