/** Stateful timeline rendering for messages, tools, approvals, and provider activity. */

import type {
  ApprovalView,
  ConversationSnapshot,
  ProviderActivityCardView,
  ProviderActivityRevisionView,
  TimelineItemView,
  ToolCardView,
  TranscriptMessageView,
  WebviewToHost,
} from "../webviewProtocol.js";
import { createSafeHtmlPreviewDocument, extractHtmlPreview, MAX_HTML_PREVIEW_CHARS, MAX_HTML_PREVIEW_FRAMES } from "./safeHtmlPreview.js";
import { renderSafeMarkdown } from "./safeMarkdown.js";

export type MessageViewMode = "markdown" | "html" | "source";

let transcript: HTMLElement;
let postMessage: (message: WebviewToHost) => void;
let snapshotReader: () => ConversationSnapshot | undefined;
let messageViewMode: MessageViewMode = "markdown";
let htmlPreviewSources = new Map<string, string>();
const timelineNodes = new Map<string, HTMLElement>();
const rawMessageText = new WeakMap<HTMLElement, string>();
const renderedMessageState = new WeakMap<HTMLElement, { role: "user" | "assistant" | "system"; text: string; label: string; view: MessageViewMode; htmlPreview: boolean }>();
const streamingNode = document.createElement("article");

export function configureTimelineRenderer(
  element: HTMLElement,
  post: (message: WebviewToHost) => void,
  readSnapshot: () => ConversationSnapshot | undefined,
): void {
  transcript = element;
  postMessage = post;
  snapshotReader = readSnapshot;
}

export function timelineViewMode(): MessageViewMode {
  return messageViewMode;
}

export function setTimelineViewMode(mode: MessageViewMode): void {
  messageViewMode = mode;
}

export function timelineRawText(node: HTMLElement): string | undefined {
  return rawMessageText.get(node);
}

function currentSnapshot(): ConversationSnapshot | undefined {
  return snapshotReader();
}

function post(message: WebviewToHost): void {
  postMessage(message);
}

export function renderTimeline(next: ConversationSnapshot): void {
  htmlPreviewSources = selectNewestHtmlPreviews(next.timeline);
  const liveKeys = new Set(next.timeline.map((item) => item.key));
  for (const [key, node] of timelineNodes) {
    if (liveKeys.has(key)) continue;
    node.remove();
    timelineNodes.delete(key);
  }

  const orderedNodes = next.timeline.map((item) => {
    let node = timelineNodes.get(item.key);
    if (!node) {
      node = document.createElement("article");
      node.className = "timeline-item";
      node.dataset.timelineKey = item.key;
      timelineNodes.set(item.key, node);
    }
    updateTimelineNode(node, item);
    return node;
  });
  if (next.streamingBubble) {
    const streamingLabel = messageRoleLabel({ role: "assistant", text: next.streamingBubble.text, source: "driven", provider: next.streamingBubble.provider, model: next.streamingBubble.model });
    streamingNode.className = "timeline-item message streaming-message";
    streamingNode.dataset.role = "assistant";
    streamingNode.dataset.turnId = next.streamingBubble.turnId;
    streamingNode.replaceChildren(textDiv("message-role", streamingLabel), textDiv("message-body plain-text", next.streamingBubble.text));
    transcript.replaceChildren(...orderedNodes, streamingNode);
  } else {
    transcript.replaceChildren(...orderedNodes);
  }
}

/** Bound isolated documents and reserve them for the newest previewable replies. */
function selectNewestHtmlPreviews(items: readonly TimelineItemView[]): Map<string, string> {
  const selected = new Map<string, string>();
  if (messageViewMode !== "html") return selected;
  for (let index = items.length - 1; index >= 0 && selected.size < MAX_HTML_PREVIEW_FRAMES; index -= 1) {
    const item = items[index];
    if (item.kind !== "message" || item.message.text.length > MAX_HTML_PREVIEW_CHARS) continue;
    const html = extractHtmlPreview(item.message.text);
    if (html !== undefined && html.length <= MAX_HTML_PREVIEW_CHARS) selected.set(item.key, html);
  }
  return selected;
}

function updateTimelineNode(node: HTMLElement, item: TimelineItemView): void {
  node.dataset.agentRunId = item.agentRunId;
  node.dataset.sequenceNo = String(item.sequenceNo);
  if (item.kind === "message") {
    renderMessage(node, item.message);
  } else if (item.kind === "tool") {
    renderedMessageState.delete(node);
    rawMessageText.delete(node);
    renderToolCard(node, item.card);
  } else if (item.kind === "approval") {
    renderedMessageState.delete(node);
    rawMessageText.delete(node);
    renderApprovalCard(node, item.approval);
  } else {
    renderedMessageState.delete(node);
    rawMessageText.delete(node);
    renderProviderActivityCard(node, item.activity);
  }
}

function renderMessage(node: HTMLElement, message: TranscriptMessageView): void {
  const { role, text } = message;
  node.className = "timeline-item message";
  node.dataset.role = role;
  rawMessageText.set(node, text);
  const htmlSource = messageViewMode === "html" ? htmlPreviewSources.get(node.dataset.timelineKey ?? "") : undefined;
  const htmlPreview = htmlSource !== undefined;
  const label = messageRoleLabel(message);
  const prior = renderedMessageState.get(node);
  if (prior?.role === role && prior.text === text && prior.label === label && prior.view === messageViewMode && prior.htmlPreview === htmlPreview) return;
  const head = document.createElement("div");
  head.className = "message-head";
  head.append(textDiv("message-role", label));
  if (role === "user" || role === "assistant") {
    const copy = document.createElement("button");
    copy.type = "button";
    copy.className = "message-copy";
    copy.textContent = "Copy";
    const copyLabel = role === "assistant" ? "model reply" : `${role} message`;
    copy.setAttribute("aria-label", `Copy full ${copyLabel}`);
    copy.title = `Copy full ${copyLabel}`;
    head.append(copy);
  }
  const body = document.createElement("div");
  renderMessageBody(body, role, text, htmlSource);
  node.replaceChildren(head, body);
  renderedMessageState.set(node, { role, text, label, view: messageViewMode, htmlPreview });
}

/** Label a durable reply from its own immutable run provenance, never from the current selector. */
function messageRoleLabel(message: TranscriptMessageView): string {
  if (message.role !== "assistant") return message.role === "user" ? "User" : "System";
  if (!message.provider || !message.model) return "Provider/model unavailable";
  return `${providerLabel(message.provider)} \u00b7 ${message.model}`;
}

function providerLabel(providerId: string): string {
  const labels: Readonly<Record<string, string>> = {
    claude: "Claude",
    codex: "Codex",
    llama_cpp: "llama.cpp",
    ollama: "Ollama",
    openai_compatible: "llama.cpp",
    vllm: "vLLM",
  };
  return labels[providerId] ?? providerId;
}

/** Render from authoritative raw text according to the panel-local conversation view. */
function renderMessageBody(body: HTMLElement, role: "user" | "assistant" | "system", text: string, htmlSource: string | undefined): void {
  if (messageViewMode === "source") {
    body.className = "message-body source-view";
    const source = document.createElement("pre");
    source.className = "message-source";
    source.textContent = text;
    body.replaceChildren(source);
    return;
  }
  if (messageViewMode === "html" && htmlSource !== undefined && renderHtmlPreview(body, role, htmlSource)) return;
  if (role === "user") {
    body.className = "message-body plain-text";
    body.textContent = text;
  } else {
    body.className = "message-body markdown";
    // Transcript messages never load image bytes (UIX-078): alt text is linked to the source instead.
    body.innerHTML = renderSafeMarkdown(text, { allowImages: false });
  }
}

/** Render bounded HTML only inside an empty-token sandbox; return false for inert Markdown fallback. */
function renderHtmlPreview(body: HTMLElement, role: "user" | "assistant" | "system", html: string): boolean {
  try {
    const frame = document.createElement("iframe");
    frame.className = "html-preview";
    frame.title = `Scriptless HTML preview of ${role} message`;
    frame.loading = "lazy";
    frame.referrerPolicy = "no-referrer";
    frame.setAttribute("sandbox", "");
    frame.srcdoc = createSafeHtmlPreviewDocument(html);
    body.className = "message-body html-preview-body";
    body.replaceChildren(frame);
    return true;
  } catch {
    return false;
  }
}

function renderToolCard(node: HTMLElement, card: ToolCardView): void {
  node.className = "timeline-item tool-card";
  node.dataset.status = card.status;
  const head = document.createElement("div");
  head.className = "card-head";
  head.append(textDiv("card-title", card.tool), textDiv("card-badge", toolBadge(card)));
  const children: Node[] = [head, textDiv("card-summary", card.summary)];
  if (card.code) children.push(textDiv("card-code", card.code));
  if (card.process) {
    const process = document.createElement("div");
    process.className = "process-grid";
    const rows: Array<[string, string]> = [
      ["Executable", card.process.executable],
      ["Arguments", card.process.argv.length ? JSON.stringify(card.process.argv) : "[]"],
      ["Working directory", card.process.cwd],
      ["Timeout", `${card.process.timeoutMs} ms`],
      ["Decision", card.process.decision],
      ["Exit", card.process.timedOut === true
        ? "timed out"
        : card.process.exitCode === undefined ? (card.status === "running" ? "pending" : card.status) : String(card.process.exitCode)],
      ["Truncated", typeof card.process.truncated === "boolean" ? (card.process.truncated ? "yes" : "no") : card.status === "running" ? "pending" : "unknown"],
    ];
    for (const [label, value] of rows) {
      process.append(textDiv("process-label", label), textDiv("process-value", value));
    }
    children.push(process, textDiv(
      "process-boundary",
      "Application-level permission mediation only; no OS containment. Process effects may be unknown.",
    ));
  }
  node.replaceChildren(...children);
}

/** Render captured provider-visible lifecycle revisions as one expandable, append-only chronological card. */
function renderProviderActivityCard(node: HTMLElement, activity: ProviderActivityCardView): void {
  const priorOpen = node.querySelector<HTMLDetailsElement>("details")?.open === true;
  node.className = "timeline-item provider-activity-card";
  node.dataset.partial = String(activity.partial);
  node.dataset.transport = activity.transportId;
  const details = document.createElement("details");
  details.className = "provider-activity-details";
  details.open = priorOpen;
  const latest = activity.revisions.at(-1);
  const summary = document.createElement("summary");
  summary.className = "provider-activity-summary";
  const state = activity.partial ? "Partial capture" : "Captured";
  const eventCount = `${activity.revisions.length} event${activity.revisions.length === 1 ? "" : "s"}`;
  const latestLabel = latest ? providerActivityLabel(latest) : "Provider activity";
  summary.textContent = `${providerLabel(activity.providerId)} activity · ${eventCount} · ${latestLabel} · ${state}`;
  summary.title = `${providerLabel(activity.providerId)} via ${activity.transportId}. Expand to replay every captured provider-visible lifecycle event in chronological order.`;
  summary.setAttribute("aria-label", summary.title);
  const revisions = document.createElement("ol");
  revisions.className = "provider-activity-revisions";
  for (const revision of activity.revisions) {
    const item = document.createElement("li");
    item.className = "provider-activity-revision";
    item.dataset.kind = revision.captureKind;
    item.dataset.partial = String(revision.partial);
    const head = document.createElement("div");
    head.className = "provider-activity-revision-head";
    head.append(
      textDiv("provider-activity-kind", providerActivityLabel(revision)),
      textDiv("provider-activity-time", revision.sourceTimestamp ?? `Event ${revision.sequenceNo}`),
    );
    const children: Node[] = [head];
    if (revision.text) children.push(textDiv("provider-activity-text", revision.text));
    if (revision.partial) children.push(textDiv("provider-activity-partial", "Partial capture"));
    item.replaceChildren(...children);
    revisions.append(item);
  }
  details.replaceChildren(summary, revisions);
  node.replaceChildren(details);
}

/** Name only provider-displayed evidence; never imply access to hidden chain-of-thought. */
function providerActivityLabel(revision: ProviderActivityRevisionView): string {
  switch (revision.captureKind) {
    case "user_prompt": return "User prompt";
    case "visible_reasoning_summary": return "Provider-displayed reasoning summary";
    case "assistant_delta": return "Assistant response update";
    case "assistant_message": return "Assistant message";
    case "assistant_final": return "Assistant final response";
    case "action_start": return "Action started";
    case "action_progress": return "Action progress";
    case "action_result": return "Action result";
    case "approval_request": return "Approval requested";
    case "approval_result": return "Approval result";
    case "error": return "Provider error";
    case "status": return "Provider status";
    case "session_start": return "Provider session started";
    case "session_end": return "Provider session ended";
    case "gap": return "Capture gap — provider-visible content may be missing";
  }
}

/** Translate typed denial codes without guessing from mutable selector state. */
function toolBadge(card: ToolCardView): string {
  if (card.status !== "blocked") return card.status;
  if (card.code === "DENIED_TOOL_INPUT_INVALID") return "invalid tool request";
  if (card.code === "MODE_CEILING:exec") return "blocked by Plan mode";
  return "denied";
}

function renderApprovalCard(node: HTMLElement, approval: ApprovalView): void {
  node.className = "timeline-item approval-card";
  node.dataset.status = approval.status;
  const head = document.createElement("div");
  head.className = "card-head";
  head.append(textDiv("card-title", "Approval"), textDiv("card-badge", approval.status));
  const children: Node[] = [head, textDiv("card-summary", approval.summary)];
  const answerInputs = new Map<string, HTMLTextAreaElement>();
  if (approval.code) children.push(textDiv("card-code", approval.code));
  if (approval.diff) {
    const textCount = approval.diff.files.filter((file) => file.previewMode === "text").length;
    const metadataCount = approval.diff.files.length - textCount;
    children.push(textDiv(
      "approval-note diff-summary",
      `Revision ${approval.diff.revision} · ${approval.diff.files.length} file${approval.diff.files.length === 1 ? "" : "s"} · ${textCount} text preview${metadataCount ? ` · ${metadataCount} metadata-only` : ""}`,
    ));
    if (approval.diff.status === "corrupt") {
      children.push(textDiv("approval-note diff-corrupt", "Snapshot bytes are missing or corrupt. Accept is disabled."));
    }
  }
  if (approval.diffError) {
    children.push(textDiv("approval-note diff-corrupt", `${approval.diffError.message} [${approval.diffError.code}]`));
  }
  if (approval.questions?.length) {
    const questions = document.createElement("div");
    questions.className = "approval-questions";
    for (const item of approval.questions) {
      const group = document.createElement("div");
      group.className = "approval-question";
      if (item.header) group.append(textDiv("approval-question-header", item.header));
      group.append(textDiv("approval-question-text", item.question));
      if (item.options.length) {
        const options = document.createElement("ul");
        options.className = "approval-question-options";
        for (const option of item.options) {
          const entry = document.createElement("li");
          entry.textContent = option.description ? `${option.label} — ${option.description}` : option.label;
          options.append(entry);
        }
        group.append(options);
      } else if (approval.status === "pending" && !approval.displayOnly && !approval.pending) {
        const input = document.createElement("textarea");
        input.className = "approval-answer";
        input.rows = 3;
        input.required = true;
        input.placeholder = "Enter an explicit answer";
        input.setAttribute("aria-label", item.header || item.question);
        input.title = item.question;
        answerInputs.set(item.id, input);
        group.append(input);
      } else {
        group.append(textDiv("approval-note", "An explicit free-text answer is required."));
      }
      questions.append(group);
    }
    children.push(questions);
  }
  if (approval.status === "pending") {
    if (currentSnapshot()?.auditOutput.enabled) {
      children.push(textDiv("approval-note", "Audit Output mode is enabled. Review the committed original in the Audit screen before resolving this action."));
      children.push(actionButton("Open Audit Output", "audit-button", () => post({ type: "navigate", screen: "audit" })));
    } else if (approval.displayOnly) {
      children.push(textDiv("approval-note", "Display only - this conversation is not controlled here."));
    } else if (approval.pending) {
      children.push(textDiv("approval-note", "Waiting for engine acknowledgement..."));
    } else {
      const actions = document.createElement("div");
      actions.className = "approval-actions";
      if (approval.diff) {
        if (approval.diff.status !== "corrupt") {
          actions.append(
            actionButton("Preview", "preview-button", () => decideDiff(approval, "previewDiff")),
            actionButton("Accept", "approve-button", () => decideDiff(approval, "acceptDiff")),
          );
        }
        actions.append(actionButton("Reject", "deny-button", () => decideDiff(approval, "rejectDiff")));
      } else if (approval.diffError) {
        actions.append(actionButton("Reject", "deny-button", () => decide(approval, "deny")));
      } else {
        actions.append(
          actionButton("Approve", "approve-button", () => decide(approval, "approve", answerInputs)),
          actionButton("Deny", "deny-button", () => decide(approval, "deny")),
        );
      }
      children.push(actions);
    }
  }
  node.replaceChildren(...children);
}

function decide(
  approval: ApprovalView,
  decision: "approve" | "deny",
  answerInputs: ReadonlyMap<string, HTMLTextAreaElement> = new Map(),
): void {
  const answers: Record<string, string> = {};
  if (decision === "approve") {
    for (const [id, input] of answerInputs) {
      if (!input.value.trim()) {
        input.setCustomValidity("Enter an explicit answer before approving.");
        input.reportValidity();
        return;
      }
      input.setCustomValidity("");
      answers[id] = input.value;
    }
  }
  post({
    type: decision,
    correlationId: approval.correlationId,
    agentRunId: approval.agentRunId,
    ...(decision === "approve" && answerInputs.size ? { answers } : {}),
  });
}

function decideDiff(approval: ApprovalView, type: "previewDiff" | "acceptDiff" | "rejectDiff"): void {
  post({ type, correlationId: approval.correlationId, agentRunId: approval.agentRunId });
}

function textDiv(className: string, text: string): HTMLDivElement {
  const div = document.createElement("div");
  div.className = className;
  div.textContent = text;
  return div;
}

function actionButton(label: string, className: string, action: () => void): HTMLButtonElement {
  const button = document.createElement("button");
  button.type = "button";
  button.className = className;
  button.textContent = label;
  button.title = label;
  button.setAttribute("aria-label", label);
  button.addEventListener("click", action);
  return button;
}
