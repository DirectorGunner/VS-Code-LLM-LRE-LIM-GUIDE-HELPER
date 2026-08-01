/** Shared chat-asset test helpers; run-tests.mjs pins cwd to extension/ before resolving production assets. */
import assert from "node:assert/strict";
import * as fs from "node:fs";
import * as path from "node:path";

export const root = path.resolve(process.cwd());
export const repoRoot = path.resolve(root, "..");
export const read = (...parts: string[]) => fs.readFileSync(path.join(root, ...parts), "utf-8");
const chatCssFiles = ["chat-shell.css", "chat-workflows-history.css", "chat-transcript.css", "chat-composer.css", "chat-file-viewer.css"];
/** Aggregate the imported stylesheet modules for selector-level contract assertions. */
export const readChatCss = () => chatCssFiles.map((name) => read("media", "webview", name)).join("\n");
/** Aggregate the activation coordinator and its extracted command, catalog, and runtime helpers. */
export const extensionSource = () => [
  "extension.ts",
  "command-registrations.ts",
  "extension-model-catalog.ts",
  "extension-runtime-utils.ts",
].map((name) => read("src", name)).join("\n");
const shellRendererFiles = ["shell-renderer-types.ts", "shell-renderer-support.ts", "shell-renderer-base.ts", "shellRenderer.ts"];
/** Aggregate the public shell renderer with its bounded type, helper, and implementation layers. */
export const shellRendererSource = () => shellRendererFiles.map((name) => read("src", "webview", name)).join("\n");
/** Flatten the compiled shell layers for focused VM tests that intentionally remove ESM imports. */
export const sandboxableShellRenderer = () => shellRendererFiles
  .map((name) => read("out", "webview", name.replace(/\.ts$/, ".js")).replace(/^import .*;$/gm, "").replace(/^export /gm, ""))
  .join("\n");
/** Aggregate coordinator and extracted renderers for implementation-contract assertions. */
export const webviewSource = () => [
  read("src", "webview", "main.ts"),
  read("src", "webview", "profileRenderer.ts"),
  shellRendererSource(),
  read("src", "webview", "status-strip-controller.ts"),
  read("src", "webview", "timeline-renderer.ts"),
].join("\n");
/** Aggregate the event-reducer facade with its bounded type, support, and core layers. */
export const reducerSource = () => ["eventReducer.ts", "event-reducer-types.ts", "event-reducer-support.ts", "event-reducer-core.ts"]
  .map((name) => read("src", name)).join("\n");
/** Aggregate the conversation coordinator and its extracted responsibility modules for implementation-contract assertions. */
export const controllerSource = () => [
  "conversationController.ts",
  "conversation-controller-base.ts",
  "conversation-capabilities.ts",
  "conversation-submission.ts",
  "conversation-events.ts",
  "conversation-history.ts",
  "conversationControllerSupport.ts",
  "conversationModelIo.ts",
  "conversationProfileState.ts",
  "conversationWorkflowCommands.ts",
].map((name) => read("src", name)).join("\n");

/** Replace the compiled ESM imports with inert collaborators for focused DOM-function sandbox tests. */
export function sandboxableMain(compiled: string): string {
  const imports = compiled.match(/^import .*;$/gm) ?? [];
  assert.equal(imports.length, 13, "sandbox shim must account for every bounded webview module import");
  const moduleSource = (name: string, exposed: readonly string[]): string => {
    const source = read("out", "webview", name)
      .replace(/^import .*;$/gm, "")
      .replace(/^export /gm, "");
    return `const { ${exposed.join(", ")} } = (() => {\n${source}\nreturn { ${exposed.join(", ")} };\n})();`;
  };
  const timelineModule = moduleSource("timeline-renderer.js", [
    "configureTimelineRenderer",
    "renderTimeline",
    "setTimelineViewMode",
    "timelineRawText",
    "timelineViewMode",
    "renderToolCard",
    "renderProviderActivityCard",
    "renderApprovalCard",
    "selectNewestHtmlPreviews",
  ]);
  const statusModule = moduleSource("status-strip-controller.js", [
    "beginStatusTurn",
    "configureStatusStrip",
    "ingestStatusFeed",
    "observeLiveTurnEvent",
    "renderStatusStrip",
  ]);
  const stubs = `
const bindViewMenuKeyboard = () => undefined;
const renderSafeMarkdown = (text) => text;
const createSafeHtmlPreviewDocument = (text) => text;
const extractHtmlPreview = (text) => text.startsWith("<") ? text : undefined;
const MAX_HTML_PREVIEW_CHARS = 128 * 1024;
const MAX_HTML_PREVIEW_FRAMES = 12;
const conversationVisibility = () => ({ welcome: false, chat: true, composer: true });
const historyNotes = () => [];
const historySummary = () => "";
const effortOptions = () => [{ value: "", label: "Provider default" }];
const claudeProfileUsable = () => true;
const selectedCapability = () => undefined;
const selectedProviderTarget = () => undefined;
const providerTargetMode = () => "unavailable";
const bindWorkflowView = () => undefined;
const renderWorkflowView = () => undefined;
const bindAuditView = () => undefined;
const renderAuditView = () => undefined;
let profileSelectionChangedForTest = () => undefined;
class ProfileRenderer {
  constructor(_elements, _post, _snapshot, onLocalSelectionChange) {
    profileSelectionChangedForTest = onLocalSelectionChange;
  }
  render() {}
}
class NotificationCenter { refresh() {} }
const renderVectorDataWarnings = () => undefined;
const renderCodeAuditWarnings = () => undefined;
class FileViewer { constructor() {} bind() {} open() {} hide() {} handleMessage() {} }
const uiText = {
  views: { source: "Source", markdown: "Markdown", html: "HTML" },
  viewLabels: { source: "Source", markdown: "MD", html: "HTML" },
  viewPickerTitle: (label) => "Change conversation view; current view is " + label,
  viewOptionTitle: (label) => "Switch conversation view to " + label,
  viewChanged: (label) => "Conversation view changed to " + label + ".",
  openFileAction: "Open file…",
  openFileActionTitle: "Open a workspace file in the file viewer",
  fileViewer: {
    open: (label) => "View " + label,
    close: "Close file viewer",
    closeAriaLabel: "Close the file viewer",
    pickerTitle: (label) => "Change file view; current view is " + label,
    optionTitle: (label) => "Switch file view to " + label,
    changed: (label) => "File view changed to " + label + ".",
    openInEditor: (label) => "Open " + label + " in the editor",
    save: "Save", saveTitle: (label) => "Save " + label,
    undo: "Undo", undoTitle: (label) => "Revert " + label + " to the last loaded content",
    loading: "Loading file…", saved: (label) => "Saved " + label + ".", dirty: "Unsaved changes",
  },
  turnActivity: {
    submitting: "Sending your message to Agent Kaizen…",
    starting: "Request accepted. Starting the model turn…",
    working: "Agent Kaizen is working on your request…",
    reconnecting: "Connection lost; this run may still be working. Reconnecting…",
    stopRequested: "Stop requested…",
    stopped: (state) => "Conversation stopped: " + state + ".",
    elapsed: (value) => "Elapsed " + value,
    responding: "Model responding…",
    respondingSized: (chars) => "Model responding… (" + chars + " chars)",
    tool: (name) => "Running " + name + "…",
    replied: "Model reply received.",
  },
  statusStrip: {
    checking: "Checking daemon status...",
    daemon: (state) => ({
      stopped: "Daemon off.",
      starting: "Daemon starting...",
      connected: "Daemon running.",
      unavailable: "Daemon unavailable.",
    })[state],
    runtime: (platform, state) => {
      const label = platform === "ollama" ? "Ollama" : "llama.cpp";
      const map = {
        starting: "Starting " + label + " runtime…",
        owned: label + " runtime is running.",
        external: "Using external " + label + " endpoint.",
        stopping: "Stopping " + label + " runtime…",
        stopped: label + " runtime stopped.",
        cancelled: label + " readiness wait cancelled.",
        failed: label + " runtime did not start.",
      };
      return map[state];
    },
    step: (scope, stage, state, code) => {
      const key = (scope.startsWith("turn:") ? "turn" : scope) + "." + stage;
      const map = {
        "turn.backend-dispatch": { start: "Sending the request to the model…", finish: "Request sent to the model." },
        "turn.generation": { start: "Model responding…", finish: "Model response complete." },
        "capability-refresh.ollama": { start: "Probing Ollama models…", finish: "Ollama models probed." },
      };
      return map[key]?.[state] ?? (scope + " " + stage + " " + code).trim();
    },
  },
};
class ShellRenderer {
  render(next, pending) {
    const prompt = document.getElementById("prompt");
    document.getElementById("send").disabled = pending || prompt.disabled || prompt.value.trim().length === 0 || !claudeProfileUsable(next);
    const turnStop = document.getElementById("turnStop");
    turnStop.hidden = false;
    turnStop.disabled = !next.turnStop.enabled;
  }
  show() {}
  renderMentionResults() {}
  renderLossWarning() {}
  setMentionResultsVisible() {}
  screen() { return "chat"; }
  showHistoryController() {}
}
`;
  return `${timelineModule}\n${statusModule}\n${stubs}\n${compiled.replace(/^import .*;$/gm, "")}`;
}
