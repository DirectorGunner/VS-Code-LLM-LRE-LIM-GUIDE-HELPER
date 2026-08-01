/** Interactive renderer for the singleton Code Audit editor panel. */

import type {
  CodeAuditFindingType,
  CodeAuditFindingsPageView,
  CodeAuditStatusView,
} from "../webviewProtocol.js";
import { uiText } from "./uiText.js";

interface CodeAuditPanelSnapshot {
  type: "snapshot";
  status: CodeAuditStatusView;
  page: CodeAuditFindingsPageView;
  filters: { findingType?: CodeAuditFindingType; severity?: "MUST" | "SHOULD" };
  findingTypes: Array<{ value: CodeAuditFindingType; label: string }>;
  stateMessage: string;
  emptyMessage: string;
}

interface CodeAuditPanelError {
  type: "error";
  message: string;
}

type HostMessage = CodeAuditPanelSnapshot | CodeAuditPanelError;

declare const acquireVsCodeApi: () => {
  postMessage(message: Record<string, unknown>): void;
};

const vscode = acquireVsCodeApi();
const state = document.getElementById("auditState") as HTMLElement;
const error = document.getElementById("auditError") as HTMLElement;
const findings = document.getElementById("findings") as HTMLElement;
const empty = document.getElementById("emptyFindings") as HTMLElement;
const typeFilter = document.getElementById("findingType") as HTMLSelectElement;
const severityFilter = document.getElementById("severity") as HTMLSelectElement;
const search = document.getElementById("search") as HTMLInputElement;
const previous = document.getElementById("previousPage") as HTMLButtonElement;
const next = document.getElementById("nextPage") as HTMLButtonElement;
const pageStatus = document.getElementById("pageStatus") as HTMLElement;
let current: CodeAuditPanelSnapshot | undefined;

document.getElementById("refreshAudit")?.addEventListener("click", () => post("refresh"));
document.getElementById("runAudit")?.addEventListener("click", () => post("runAudit"));
previous.addEventListener("click", () => post("page", { direction: "previous" }));
next.addEventListener("click", () => post("page", { direction: "next" }));
typeFilter.addEventListener("change", sendFilters);
severityFilter.addEventListener("change", sendFilters);
search.addEventListener("input", renderFindings);

window.addEventListener("message", (event: MessageEvent<HostMessage>) => {
  if (event.data.type === "error") {
    showError(event.data.message);
    return;
  }
  current = event.data;
  error.hidden = true;
  state.textContent = current.stateMessage;
  populateFilters(current);
  renderFindings();
});

post("ready");

function post(type: string, extra: Record<string, unknown> = {}): void {
  vscode.postMessage({ type, ...extra });
}

function sendFilters(): void {
  post("filters", {
    findingType: typeFilter.value || undefined,
    severity: severityFilter.value || undefined,
  });
}

function populateFilters(snapshot: CodeAuditPanelSnapshot): void {
  typeFilter.replaceChildren(
    option("", uiText.codeAudit.allTypes),
    ...snapshot.findingTypes.map((item) => option(item.value, item.label)),
  );
  severityFilter.replaceChildren(
    option("", uiText.codeAudit.allSeverities),
    option("MUST", uiText.codeAudit.severityLabels.MUST),
    option("SHOULD", uiText.codeAudit.severityLabels.SHOULD),
  );
  typeFilter.value = snapshot.filters.findingType ?? "";
  severityFilter.value = snapshot.filters.severity ?? "";
}

function option(value: string, label: string): HTMLOptionElement {
  const element = document.createElement("option");
  element.value = value;
  element.textContent = label;
  return element;
}

function renderFindings(): void {
  if (!current) return;
  const query = search.value.trim().toLocaleLowerCase("en-US");
  const visible = current.page.findings.filter((finding) => !query || [
    finding.label,
    finding.findingType,
    finding.arcId,
    finding.severity,
    finding.path,
    finding.line,
    finding.message,
    finding.observed,
    finding.limit,
  ].map(metadataText).join(" ").toLocaleLowerCase("en-US").includes(query));
  findings.replaceChildren(...visible.map((finding) => {
    const card = document.createElement("article");
    card.className = "finding";
    card.dataset.severity = finding.severity;
    card.setAttribute("role", "listitem");

    const heading = document.createElement("div");
    heading.className = "finding-heading";
    const label = document.createElement("span");
    label.textContent = finding.label;
    const severity = document.createElement("span");
    severity.textContent = `${finding.severity} · ${finding.arcId}`;
    heading.replaceChildren(label, severity);

    const location = document.createElement("button");
    location.type = "button";
    location.className = "finding-location";
    location.textContent = `${finding.path}${finding.line ? `:${finding.line}` : ""}`;
    location.setAttribute("aria-label", uiText.codeAudit.openSource(location.textContent));
    location.addEventListener("click", () => post("openSource", {
      path: finding.path,
      line: finding.line,
    }));

    const message = document.createElement("div");
    message.textContent = finding.message;
    const meta = document.createElement("div");
    meta.className = "finding-meta";
    meta.textContent = metricText(finding.observed, finding.limit);
    card.replaceChildren(heading, location, message, meta);
    return card;
  }));
  empty.textContent = visible.length ? "" : current.emptyMessage;
  const start = current.page.total === 0 ? 0 : current.page.offset + 1;
  const end = Math.min(current.page.total, current.page.offset + current.page.findings.length);
  pageStatus.textContent = uiText.codeAudit.pageStatus(start, end, current.page.total);
  previous.disabled = current.page.offset === 0;
  next.disabled = current.page.offset + current.page.limit >= current.page.total;
}

function metricText(observed: unknown, limit: unknown): string {
  const values = [
    observed === undefined || observed === null
      ? undefined
      : uiText.codeAudit.observed(metadataText(observed)),
    limit === undefined || limit === null
      ? undefined
      : uiText.codeAudit.limit(metadataText(limit)),
  ].filter((value): value is string => value !== undefined);
  return values.join(" · ");
}

function metadataText(value: unknown): string {
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  if (value === undefined || value === null) return "";
  try {
    return JSON.stringify(value);
  } catch {
    return "";
  }
}

function showError(message: string): void {
  error.textContent = message;
  error.hidden = false;
}
