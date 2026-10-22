/** Inert provider-original/user-revision Audit Output renderer. */

import type { AuditOutputItemView, AuditRevisionMetadataView, ConversationSnapshot, WebviewToHost } from "../webviewProtocol.js";

export interface AuditElements {
  screen: HTMLElement;
  status: HTMLElement;
  toggle: HTMLInputElement;
  list: HTMLElement;
}

type Post = (message: WebviewToHost) => void;

/** Attach the explicit per-conversation Audit Output mode control once. */
export function bindAuditView(elements: AuditElements, post: Post): void {
  elements.toggle.addEventListener("change", () => post({ type: "auditToggle", enabled: elements.toggle.checked }));
}

/** Render metadata immediately and exact payloads only after an explicit selection. */
export function renderAuditView(snapshot: ConversationSnapshot, elements: AuditElements, post: Post): void {
  const value = snapshot.auditOutput;
  elements.toggle.checked = value.enabled;
  elements.toggle.disabled = !value.available || !snapshot.conversation;
  elements.status.textContent = value.available
    ? `${value.enabled ? "Audit Output review gate enabled" : "Audit Output review gate disabled"}. ${value.items.length} original metadata row${value.items.length === 1 ? "" : "s"}; exact payloads load only when selected.`
    : value.reason ?? "Audit Output is unavailable.";
  const gates = value.pendingGates.map((gate) => gateCard(gate, post));
  const originals = value.items.map((item) => auditCard(item, value.available, post));
  const revisions = value.revisionItems.map((item) => revisionCard(item, post));
  elements.list.replaceChildren(...(gates.length || originals.length || revisions.length ? [...gates, ...originals, ...revisions] : [plain("audit-empty", "No model-I/O metadata is available.")]));
}

/** Render one daemon-blocked action whose reference must resolve to selected exact callback bytes. */
function gateCard(gate: ConversationSnapshot["auditOutput"]["pendingGates"][number], post: Post): HTMLElement {
  const card = document.createElement("article");
  card.className = "audit-card audit-gate";
  const heading = document.createElement("h3");
  heading.textContent = "Action awaiting Audit Output review";
  card.append(heading, plain("audit-meta", `${gate.summary} · correlation ${gate.correlationId}`));
  if (gate.unavailableReason) card.append(plain("audit-edit-error", gate.unavailableReason));
  else card.append(plain("audit-meta", `${gate.selectedRevisionId ? `Selected user revision ${gate.selectedRevisionId}` : "Selected immutable original"} · original ${gate.originalId} · ${gate.payloadLoaded ? "exact payload verified" : "exact payload not loaded"}`));
  const actions = document.createElement("div");
  actions.className = "approval-actions";
  const approve = action(gate.selectedRevisionId ? "Approve selected revision" : "Approve original", () => post({ type: "auditDecision", correlationId: gate.correlationId, agentRunId: gate.agentRunId, originalId: gate.originalId ?? "", decision: "approve" }));
  approve.disabled = !gate.originalId || !gate.payloadLoaded;
  const reject = action("Reject", () => post({ type: "auditDecision", correlationId: gate.correlationId, agentRunId: gate.agentRunId, originalId: gate.originalId ?? "", decision: "deny" }));
  if (gate.originalId && !gate.payloadLoaded) actions.append(action("Load exact original", () => post({ type: "auditSelect", modelIoId: gate.originalId ?? "" })));
  actions.append(approve, reject);
  card.append(actions);
  return card;
}

/** Create one immutable original card and its currently selected user revision. */
function auditCard(item: AuditOutputItemView, available: boolean, post: Post): HTMLElement {
  const card = document.createElement("article");
  card.className = "audit-card";
  const heading = document.createElement("h3");
  heading.textContent = item.origin === "provider-original" ? "Provider original (immutable)" : "Kaizen original (immutable)";
  card.append(heading, plain("audit-meta", `${item.boundaryKind} · ${item.direction} · ${item.createdAt} · id ${item.id} · ${item.payloadBytes} bytes · sha256 ${item.payloadSha256}`));
  if (item.loaded) {
    const body = document.createElement("pre");
    body.className = "audit-payload";
    body.textContent = item.payload ?? "";
    card.append(body);
  } else {
    card.append(action("Load exact payload", () => post({ type: "auditSelect", modelIoId: item.id })));
  }
  for (const revision of item.revisions) {
    const section = document.createElement("section");
    section.className = "audit-revision";
    section.append(plain("audit-revision-title", "User revision (not provider-origin)"), plain("audit-meta", `${revision.reason} · id ${revision.id} · ${revision.payloadBytes} bytes · sha256 ${revision.payloadSha256}`));
    const revised = document.createElement("pre");
    revised.className = "audit-payload";
    revised.textContent = revision.payload ?? "";
    section.append(revised);
    card.append(section);
  }
  if (available && item.loaded) card.append(revisionForm(item, post));
  return card;
}

/** Render revision metadata independently until the user explicitly selects its exact bytes. */
function revisionCard(item: AuditRevisionMetadataView, post: Post): HTMLElement {
  const card = document.createElement("article");
  card.className = "audit-card audit-revision";
  const heading = document.createElement("h3");
  heading.textContent = "User revision metadata (not provider-origin)";
  card.append(heading, plain("audit-meta", `${item.createdAt} · id ${item.id} · ${item.payloadBytes} bytes · sha256 ${item.payloadSha256}`));
  if (!item.loaded) {
    card.append(action("Load exact revision", () => post({ type: "auditSelect", modelIoId: item.id })));
    return card;
  }
  card.append(plain("audit-meta", `${item.reason ?? "User revision"} · revises ${item.originalId ?? "unknown"}`));
  const body = document.createElement("pre");
  body.className = "audit-payload";
  body.textContent = item.payload ?? "";
  card.append(body);
  return card;
}

/** Build one edit-copy form; JSON must parse before a revision request leaves the webview. */
function revisionForm(item: AuditOutputItemView, post: Post): HTMLElement {
  const details = document.createElement("details");
  details.className = "audit-edit";
  const summary = document.createElement("summary");
  summary.textContent = "Edit copy";
  const payload = document.createElement("textarea");
  payload.rows = 8;
  payload.value = item.payload ?? "";
  payload.setAttribute("aria-label", `Edited copy of ${item.id}`);
  const reason = document.createElement("input");
  reason.type = "text";
  reason.maxLength = 4096;
  reason.placeholder = "Reason for revision";
  const error = plain("audit-edit-error", "");
  const save = action("Record immutable revision", () => {
    try {
      const editedPayload = JSON.parse(payload.value) as unknown;
      if (!reason.value.trim()) throw new Error("A revision reason is required.");
      error.textContent = "";
      post({ type: "auditRevise", originalId: item.id, editedPayload, reason: reason.value });
    } catch (failure) {
      error.textContent = failure instanceof Error ? failure.message : "Edited copy must be valid JSON.";
    }
  });
  save.className = "primary-button";
  details.append(summary, payload, reason, save, error);
  return details;
}

/** Create one local button without interpreting daemon text as markup. */
function action(label: string, handler: () => void): HTMLButtonElement {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = label;
  button.addEventListener("click", handler);
  return button;
}

/** Create inert text-only content. */
function plain(className: string, text: string): HTMLElement {
  const node = document.createElement("div");
  node.className = className;
  node.textContent = text;
  return node;
}
