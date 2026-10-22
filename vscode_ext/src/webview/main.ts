/** CSP-safe editor-panel renderer. Durable state is supplied by the extension host. */

import type {
  ConversationSnapshot,
  HostToWebview,
  ImageChipView,
  ThreadRating,
  WebviewToHost,
} from "../webviewProtocol.js";
import { fileContextDenial, profileUsable as claudeProfileUsable, providerTargetMode, selectedCapability, selectedProviderTarget } from "./profileControls.js";
import { bindWorkflowView, renderWorkflowView, WorkflowElements } from "./workflowView.js";
import { AuditElements, bindAuditView, renderAuditView } from "./auditView.js";
import { ProfileRenderer } from "./profileRenderer.js";
import { ShellRenderer } from "./shellRenderer.js";
import { NotificationCenter } from "./notificationCenter.js";
import { renderVectorDataWarnings } from "./vectorWarningRenderer.js";
import { renderCodeAuditWarnings } from "./codeAuditWarningRenderer.js";
import { configureTimelineRenderer, renderTimeline, setTimelineViewMode, timelineRawText, timelineViewMode, type MessageViewMode } from "./timeline-renderer.js";
import { beginStatusTurn, configureStatusStrip, ingestStatusFeed, observeLiveTurnEvent, renderStatusStrip } from "./status-strip-controller.js";
import { FileViewer, FileViewMode } from "./fileViewer.js";
import { bindViewMenuKeyboard } from "./menuKeyboard.js";
import { uiText } from "./uiText.js";

declare function acquireVsCodeApi(): {
  postMessage(message: unknown): void;
  setState(state: { conversationId: string; screen: ConversationSnapshot["view"]["screen"]; previousScreen?: string; selectedWorkflowId?: string }): void;
};
const vscode = acquireVsCodeApi();
const MAX_IMAGES = 4;
const MAX_IMAGE_BYTES = 4 * 1024 * 1024;
const IMAGE_CHUNK_BYTES = 64 * 1024;
type PastedImage = File & { type: ImageChipView["mediaType"] };

const $ = <T extends HTMLElement>(id: string): T => document.getElementById(id) as T;
const welcome = $<HTMLElement>("welcome");
const welcomeDiscover = $<HTMLElement>("welcomeDiscover");
const chatScreen = $<HTMLElement>("chatScreen");
const historyScreen = $<HTMLElement>("historyScreen");
const historyList = $<HTMLElement>("historyList");
const historyMeta = $<HTMLElement>("historyMeta");
const historyDriven = $<HTMLButtonElement>("historyDriven");
const historyCatchUp = $<HTMLButtonElement>("historyCatchUp");
const historyRatingButtons = {
  all: $<HTMLButtonElement>("historyRatingAll"),
  unrated: $<HTMLButtonElement>("historyRatingUnrated"),
  poor: $<HTMLButtonElement>("historyRatingPoor"),
  acceptable: $<HTMLButtonElement>("historyRatingAcceptable"),
  excellent: $<HTMLButtonElement>("historyRatingExcellent"),
} as const;
const historyErrorButtons = {
  all: $<HTMLButtonElement>("historyErrorsAll"),
  errors: $<HTMLButtonElement>("historyErrorsOnly"),
} as const;
const workflowScreen = $<HTMLElement>("workflowScreen");
const auditScreen = $<HTMLElement>("auditScreen");
const transcript = $<HTMLElement>("transcript");
const warnings = $<HTMLElement>("warnings");
const vectorWarnings = $<HTMLElement>("vectorWarnings");
const codeAuditWarnings = $<HTMLElement>("codeAuditWarnings");
const rootStatus = $<HTMLElement>("rootStatus");
const runtimeStatus = $<HTMLElement>("runtimeStatus");
const banner = $<HTMLElement>("banner");
const continuationBanner = $<HTMLElement>("continuationBanner");
const lossWarning = $<HTMLElement>("lossWarning");
const status = $<HTMLElement>("status");
const queueChips = $<HTMLElement>("queueChips");
const contextChips = $<HTMLElement>("contextChips");
const imageChips = $<HTMLElement>("imageChips");
const contextActions = $<HTMLElement>("contextActions");
const mentionResults = $<HTMLElement>("mentionResults");
const providerInstruction = $<HTMLElement>("providerInstruction");
const namedProfile = $<HTMLSelectElement>("namedProfile");
const provider = $<HTMLSelectElement>("provider");
const model = $<HTMLSelectElement>("model");
const effort = $<HTMLSelectElement>("effort");
const permission = $<HTMLSelectElement>("permission");
const auth = $<HTMLSelectElement>("auth");
const authField = $<HTMLElement>("authField");
const maxTurns = $<HTMLInputElement>("maxTurns");
const maxTurnsField = $<HTMLElement>("maxTurnsField");
const refreshCapabilities = $<HTMLButtonElement>("refreshCapabilities");
const discoverProviders = $<HTMLButtonElement>("discoverProviders");
const kill = $<HTMLButtonElement>("kill");
const threadRatingButtons: Readonly<Record<ThreadRating, HTMLButtonElement>> = {
  poor: $<HTMLButtonElement>("threadRatingPoor"),
  acceptable: $<HTMLButtonElement>("threadRatingAcceptable"),
  excellent: $<HTMLButtonElement>("threadRatingExcellent"),
};
const threadRatingClear = $<HTMLButtonElement>("threadRatingClear");
const threadRatingStatus = $<HTMLElement>("threadRatingStatus");
const prompt = $<HTMLTextAreaElement>("prompt");
const send = $<HTMLButtonElement>("send");
const turnStop = $<HTMLButtonElement>("turnStop");
const localRuntimeAction = $<HTMLButtonElement>("localRuntimeAction");
const newConversation = $<HTMLButtonElement>("newSession");
const historyButton = $<HTMLButtonElement>("historyButton");
const workflowButton = $<HTMLButtonElement>("workflowButton");
const auditButton = $<HTMLButtonElement>("auditButton");
const fileSelection = $<HTMLDetailsElement>("fileSelection");
const fileSelectionToggle = $<HTMLElement>("fileSelectionToggle");
const fileSelectionActive = $<HTMLElement>("fileSelectionActive");
const fileSelectionMenu = $<HTMLElement>("fileSelectionMenu");
const fileSelectionAnnouncement = $<HTMLElement>("fileSelectionAnnouncement");
const addImage = $<HTMLButtonElement>("addImage");
const statusStrip = $<HTMLElement>("statusStrip");
const statusStripText = $<HTMLElement>("statusStripText");
const statusStripElapsed = $<HTMLElement>("statusStripElapsed");
const composerSelectionSummary = $<HTMLElement>("composerSelectionSummary");
const viewAnnouncement = $<HTMLElement>("viewAnnouncement");
const viewPicker = $<HTMLDetailsElement>("viewPicker");
const viewToggle = $<HTMLElement>("viewToggle");
const viewMenu = $<HTMLElement>("viewMenu");
const viewActive = $<HTMLElement>("viewActive");
const viewOpenFile = $<HTMLButtonElement>("viewOpenFile");
const viewButtons: Record<MessageViewMode, HTMLButtonElement> = {
  source: $<HTMLButtonElement>("viewSource"),
  markdown: $<HTMLButtonElement>("viewMarkdown"),
  html: $<HTMLButtonElement>("viewHtml"),
};
const fileViewerViewButtons: Record<FileViewMode, HTMLButtonElement> = {
  source: $<HTMLButtonElement>("fileViewSource"),
  markdown: $<HTMLButtonElement>("fileViewMarkdown"),
  html: $<HTMLButtonElement>("fileViewHtml"),
};
const fileViewer = new FileViewer({
  container: $<HTMLElement>("fileViewer"),
  title: $<HTMLElement>("fileViewerTitle"),
  openInEditor: $<HTMLButtonElement>("fileViewerOpenInEditor"),
  close: $<HTMLButtonElement>("fileViewerClose"),
  picker: $<HTMLDetailsElement>("fileViewerPicker"),
  toggle: $<HTMLElement>("fileViewerToggle"),
  menu: $<HTMLElement>("fileViewerMenu"),
  active: $<HTMLElement>("fileViewerActive"),
  announcement: $<HTMLElement>("fileViewerAnnouncement"),
  viewButtons: fileViewerViewButtons,
  openFile: $<HTMLButtonElement>("fileViewerOpenFile"),
  error: $<HTMLElement>("fileViewerError"),
  rendered: $<HTMLElement>("fileViewerRendered"),
  raw: $<HTMLElement>("fileViewerRaw"),
  edit: $<HTMLTextAreaElement>("fileViewerEdit"),
  save: $<HTMLButtonElement>("fileViewerSave"),
  undo: $<HTMLButtonElement>("fileViewerUndo"),
  status: $<HTMLElement>("fileViewerStatus"),
}, post);
const notificationDetails = $<HTMLDetailsElement>("notificationCenter");
const overflow = $<HTMLDetailsElement>("overflow");
const notificationCenter = new NotificationCenter({
  details: notificationDetails,
  summary: $<HTMLElement>("notificationSummary"),
  badge: $<HTMLElement>("notificationCount"),
  panel: $<HTMLElement>("notificationPanel"),
  empty: $<HTMLElement>("notificationEmpty"),
  announcement: $<HTMLElement>("notificationAnnouncement"),
  warningGroups: [warnings, codeAuditWarnings, vectorWarnings],
  notifications: [lossWarning, rootStatus, runtimeStatus, banner, continuationBanner],
  overflow,
});

let snapshot: ConversationSnapshot | null = null;
let submittedPromptToken: string | undefined;
let profileSelectionPending = false;
let promptTokenSequence = 0;
const workflowElements: WorkflowElements = {
  screen: workflowScreen,
  list: $<HTMLElement>("workflowList"),
  status: $<HTMLElement>("workflowStatus"),
  detail: $<HTMLElement>("workflowDetail"),
  detailTitle: $<HTMLElement>("workflowDetailTitle"),
  detailMeta: $<HTMLElement>("workflowDetailMeta"),
  detailDescription: $<HTMLElement>("workflowDetailDescription"),
  controls: $<HTMLElement>("workflowControls"),
  refresh: $<HTMLButtonElement>("workflowRefresh"),
  discover: $<HTMLButtonElement>("workflowDiscover"),
  discoverRoot: $<HTMLInputElement>("workflowDiscoverRoot"),
  editSource: $<HTMLTextAreaElement>("workflowEditSource"),
  editReason: $<HTMLInputElement>("workflowEditReason"),
  revise: $<HTMLButtonElement>("workflowRevise"),
};
const auditElements: AuditElements = {
  screen: auditScreen,
  status: $<HTMLElement>("auditStatus"),
  toggle: $<HTMLInputElement>("auditToggle"),
  list: $<HTMLElement>("auditList"),
};
const profileRenderer = new ProfileRenderer(
  {
    namedProfile, provider, model, effort, permission, auth, authField, maxTurns, maxTurnsField, refreshCapabilities, overflow,
    selectionSummary: composerSelectionSummary,
    runtimeAction: localRuntimeAction,
    profileCompact: {
      picker: $<HTMLDetailsElement>("profilePicker"),
      toggle: $<HTMLElement>("profileToggle"),
      active: $<HTMLElement>("profileActive"),
      menu: $<HTMLElement>("profileMenu"),
    },
    providerCompact: {
      picker: $<HTMLDetailsElement>("providerPicker"),
      toggle: $<HTMLElement>("providerToggle"),
      active: $<HTMLElement>("providerActive"),
      menu: $<HTMLElement>("providerMenu"),
    },
    modelCompact: {
      picker: $<HTMLDetailsElement>("modelPicker"),
      toggle: $<HTMLElement>("modelToggle"),
      active: $<HTMLElement>("modelActive"),
      menu: $<HTMLElement>("modelMenu"),
    },
    effortCompact: {
      picker: $<HTMLDetailsElement>("effortPicker"),
      toggle: $<HTMLElement>("effortToggle"),
      active: $<HTMLElement>("effortActive"),
      menu: $<HTMLElement>("effortMenu"),
    },
    permissionCompact: {
      picker: $<HTMLDetailsElement>("permissionPicker"),
      toggle: $<HTMLElement>("permissionToggle"),
      active: $<HTMLElement>("permissionActive"),
      menu: $<HTMLElement>("permissionMenu"),
    },
  },
  post,
  () => snapshot,
  () => {
    profileSelectionPending = true;
    send.disabled = true;
  },
);
const shellRenderer = new ShellRenderer({
  welcome,
  welcomeDiscover,
  chatScreen,
  historyScreen,
  historyList,
  historyMeta,
  historyDriven,
  historyCatchUp,
  historyRatingButtons,
  historyErrorButtons,
  workflowScreen,
  auditScreen,
  warnings,
  rootStatus,
  runtimeStatus,
  banner,
  continuationBanner,
  lossWarning,
  status,
  threadInfo: $<HTMLElement>("threadInfo"),
  threadId: $<HTMLElement>("threadId"),
  threadCopy: $<HTMLButtonElement>("threadCopy"),
  threadRatingButtons,
  threadRatingClear,
  threadRatingStatus,
  pruneConversation: $<HTMLButtonElement>("pruneConversation"),
  overflow,
  queueChips,
  contextChips,
  imageChips,
  contextActions,
  mentionResults,
  providerInstruction,
  prompt,
  send,
  turnStop,
  newConversation,
  fileSelection,
  fileSelectionToggle,
  fileSelectionActive,
  fileSelectionMenu,
  fileSelectionAnnouncement,
  addImage,
  discoverProviders,
  kill,
  composer: $<HTMLElement>("composer"),
}, post, (sourcePath, label) => fileViewer.open(sourcePath, label));

function post(message: WebviewToHost): void {
  vscode.postMessage(message);
}

configureTimelineRenderer(transcript, post, () => snapshot ?? undefined);
configureStatusStrip({ strip: statusStrip, text: statusStripText, elapsed: statusStripElapsed }, () => snapshot, () => submittedPromptToken !== undefined);

window.addEventListener("message", (event: MessageEvent) => {
  const message = event.data as HostToWebview;
  if (message.type === "snapshot") {
    if (message.snapshot.conversationId) vscode.setState({ conversationId: message.snapshot.conversationId, ...message.snapshot.view });
    render(message.snapshot);
  } else if (message.type === "focusInput") {
    shellRenderer.show("chat");
    prompt.focus();
  } else if (message.type === "showHistory") {
    shellRenderer.show("history");
  } else if (message.type === "showChat") {
    shellRenderer.show("chat");
    prompt.focus();
  } else if (message.type === "mentionResults") {
    shellRenderer.renderMentionResults(message.items);
  } else if (message.type === "fileContent" || message.type === "fileError") {
    fileViewer.handleMessage(message);
  } else if (message.type === "openFileInViewer") {
    fileViewer.open(message.sourcePath, message.label);
  } else if (message.type === "statusFeed") {
    ingestStatusFeed(message.steps, message.reset === true);
  }
});


function render(next: ConversationSnapshot): void {
  const wasNearBottom = transcript.scrollHeight - transcript.scrollTop - transcript.clientHeight < 80;
  snapshot = next;
  profileSelectionPending = false;
  reconcilePrompt(next);
  profileRenderer.render(next);
  renderTimeline(next);
  renderWorkflowView(next, workflowElements, post);
  renderAuditView(next, auditElements, post);
  shellRenderer.render(next, submittedPromptToken !== undefined);
  renderVectorDataWarnings(vectorWarnings, next.vectorDataWarnings);
  renderCodeAuditWarnings(codeAuditWarnings, next.codeAuditStatus, post, uiText.codeAudit);
  observeLiveTurnEvent(next);
  // A fresh snapshot may carry a folded status ring (initial hydrate / reconnect); merge it in seq order.
  if (next.statusFeed && next.statusFeed.length > 0) ingestStatusFeed(next.statusFeed, false);
  else renderStatusStrip(next);
  notificationCenter.refresh();
  if (wasNearBottom) transcript.scrollTop = transcript.scrollHeight;
}


function submit(): void {
  const text = prompt.value.trim();
  if (profileSelectionPending || !text || !snapshot || submittedPromptToken) return;
  const target = selectedProviderTarget(snapshot);
  if (providerTargetMode(target) === "observe") {
    providerInstruction.textContent = `${target ? uiText.observe.instruction(target.label, target.advertised?.observation.state === "partial") : uiText.observe.sendDenied} [DENIED_PROVIDER_OBSERVE_ONLY]`;
    providerInstruction.hidden = false;
    return;
  }
  if (text !== "/workflows" && !claudeProfileUsable(snapshot)) return;
  submittedPromptToken = `popout-${Date.now()}-${++promptTokenSequence}`;
  beginStatusTurn();
  welcome.hidden = true;
  chatScreen.hidden = false;
  // The strip is the sole turn-progress surface, so show immediate feedback and start elapsed
  // at 0s in the strip the instant the prompt is submitted, before any backend step arrives.
  prompt.disabled = true;
  send.disabled = true;
  post({ type: "userPrompt", prompt: text, requestToken: submittedPromptToken });
}

function reconcilePrompt(next: ConversationSnapshot): void {
  if (!submittedPromptToken || next.settledPromptToken !== submittedPromptToken) return;
  if (next.acceptedPromptToken === submittedPromptToken || next.queuedPromptToken === submittedPromptToken) {
    prompt.value = "";
  }
  submittedPromptToken = undefined;
  post({ type: "ephemeralState", hasDraft: prompt.value.length > 0 });
}

for (const [mode, button] of Object.entries(viewButtons) as Array<[MessageViewMode, HTMLButtonElement]>) {
  button.addEventListener("click", () => setMessageView(mode));
}
viewPicker.addEventListener("toggle", () => viewToggle.setAttribute("aria-expanded", String(viewPicker.open)));
viewOpenFile.addEventListener("click", () => { viewPicker.open = false; post({ type: "openFilePicker" }); });
bindViewMenuKeyboard(viewPicker, viewToggle, viewMenu);
updateViewPicker();

discoverProviders.addEventListener("click", () => {
  discoverProviders.disabled = true;
  post({ type: "discoverEngine" });
});
kill.addEventListener("click", () => {
  overflow.open = false;
  post({ type: "kill" });
});
turnStop.addEventListener("click", () => post({ type: "stopDaemon" }));
send.addEventListener("click", submit);
prompt.addEventListener("input", () => {
  if (snapshot) send.disabled = profileSelectionPending || prompt.disabled || prompt.value.trim().length === 0 || (prompt.value.trim() !== "/workflows" && !claudeProfileUsable(snapshot));
  shellRenderer.renderLossWarning();
  notificationCenter.refresh();
  post({ type: "ephemeralState", hasDraft: prompt.value.length > 0 });
  const query = mentionQuery(prompt.value);
  if (query !== undefined && snapshot && fileContextDenial(snapshot) === undefined) {
    post({ type: "mentionQuery", query });
  } else {
    shellRenderer.setMentionResultsVisible(false);
  }
});
prompt.addEventListener("keydown", (event: KeyboardEvent) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    submit();
  }
});
newConversation.addEventListener("click", () => post({ type: "newConversation", hasDraft: prompt.value.length > 0 }));
historyButton.addEventListener("click", () => {
  if (shellRenderer.screen() === "history") {
    post({ type: "navigate", screen: "chat" });
  } else {
    post({ type: "showHistory" });
  }
});
workflowButton.addEventListener("click", () => post({ type: "navigate", screen: shellRenderer.screen() === "workflows" || shellRenderer.screen() === "workflow-detail" ? "back" : "workflows" }));
auditButton.addEventListener("click", () => post({ type: "navigate", screen: shellRenderer.screen() === "audit" ? "back" : "audit" }));
historyDriven.addEventListener("click", () => shellRenderer.showHistoryController("kaizen_controlled"));
historyCatchUp.addEventListener("click", () => shellRenderer.showHistoryController("externally_controlled"));
addImage.addEventListener("click", () => post({ type: "addImage" }));
prompt.addEventListener("paste", (event: ClipboardEvent) => {
  if (!snapshot || selectedCapability(snapshot)?.features.image_attachments !== true) return;
  const files = Array.from(event.clipboardData?.files ?? []).filter(
    (file): file is PastedImage => isImageMediaType(file.type),
  );
  const remaining = Math.max(0, MAX_IMAGES - snapshot.imageChips.length);
  if (!files.length || remaining === 0) return;
  event.preventDefault();
  void stagePastedImages(files.slice(0, remaining));
});
transcript.addEventListener("click", (event) => {
  const target = event.target as HTMLElement;
  const messageButton = target.closest<HTMLButtonElement>(".message-copy");
  if (messageButton) {
    const message = messageButton.closest<HTMLElement>(".message");
    const raw = message ? timelineRawText(message) : undefined;
    if (raw !== undefined) void copyText(messageButton, raw);
    return;
  }
  const codeButton = target.closest<HTMLButtonElement>(".copy-code");
  const code = codeButton?.closest<HTMLElement>(".code-block")?.querySelector<HTMLElement>("code");
  if (codeButton && code) void copyText(codeButton, code.textContent ?? "");
});

bindWorkflowView(workflowElements, post);
bindAuditView(auditElements, post);
fileViewer.bind();

post({ type: "ready" });
post({ type: "ephemeralState", hasDraft: false });

/** Switch the whole transcript view without persisting message text or replacing its raw authority. */
function setMessageView(mode: MessageViewMode): void {
  const wasNearBottom = transcript.scrollHeight - transcript.scrollTop - transcript.clientHeight < 80;
  setTimelineViewMode(mode);
  updateViewPicker();
  viewPicker.open = false;
  viewAnnouncement.textContent = uiText.viewChanged(uiText.views[mode]);
  if (snapshot) renderTimeline(snapshot);
  if (wasNearBottom) transcript.scrollTop = transcript.scrollHeight;
}

/** Keep the single visible label and menu selection state aligned with the active renderer. */
function updateViewPicker(): void {
  const activeTitle = uiText.viewPickerTitle(uiText.views[timelineViewMode()]);
  viewActive.textContent = uiText.viewLabels[timelineViewMode()];
  viewToggle.title = activeTitle;
  viewToggle.setAttribute("aria-label", activeTitle);
  for (const [candidate, button] of Object.entries(viewButtons) as Array<[MessageViewMode, HTMLButtonElement]>) {
    const optionTitle = uiText.viewOptionTitle(uiText.views[candidate]);
    button.textContent = uiText.viewLabels[candidate];
    button.title = optionTitle;
    button.setAttribute("aria-label", optionTitle);
    button.setAttribute("aria-checked", String(candidate === timelineViewMode()));
  }
}

/** Copy the supplied raw authority and provide bounded success/failure feedback. */
async function copyText(button: HTMLButtonElement, text: string): Promise<void> {
  const original = button.textContent ?? "Copy";
  try {
    await navigator.clipboard.writeText(text);
    button.textContent = "Copied";
  } catch {
    button.textContent = "Copy failed";
  }
  window.setTimeout(() => { button.textContent = original; }, 1200);
}


async function stagePastedImages(files: PastedImage[]): Promise<void> {
  for (const file of files) {
    const uploadId = `paste-${Date.now()}-${Math.random().toString(16).slice(2)}`;
    try {
      if (file.size < 1 || file.size > MAX_IMAGE_BYTES) throw new Error("image paste exceeds 4 MiB");
      const content = new Uint8Array(await file.arrayBuffer());
      post({ type: "imagePasteStart", uploadId, name: file.name || "pasted-image", mediaType: file.type, bytes: content.byteLength });
      for (let offset = 0, index = 0; offset < content.length; offset += IMAGE_CHUNK_BYTES, index += 1) {
        post({ type: "imagePasteChunk", uploadId, index, data: base64(content.subarray(offset, offset + IMAGE_CHUNK_BYTES)) });
      }
      post({ type: "imagePasteEnd", uploadId });
    } catch {
      post({ type: "imagePasteCancel", uploadId });
    }
  }
}

function base64(bytes: Uint8Array): string {
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary);
}

function isImageMediaType(value: string): value is ImageChipView["mediaType"] {
  return value === "image/png" || value === "image/jpeg" || value === "image/webp" || value === "image/gif";
}

function mentionQuery(value: string): string | undefined {
  const match = /(?:^|\s)@([^\s]*)$/.exec(value);
  return match?.[1];
}
