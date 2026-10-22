/** Host-authoritative same-tab workflow list/detail renderer with inert hostile-content handling. */

import type { ConversationSnapshot, WebviewToHost, WorkflowRecordView } from "../webviewProtocol.js";

export interface WorkflowElements {
  screen: HTMLElement;
  list: HTMLElement;
  status: HTMLElement;
  detail: HTMLElement;
  detailTitle: HTMLElement;
  detailMeta: HTMLElement;
  detailDescription: HTMLElement;
  controls: HTMLElement;
  refresh: HTMLButtonElement;
  discover: HTMLButtonElement;
  discoverRoot: HTMLInputElement;
  editSource: HTMLTextAreaElement;
  editReason: HTMLInputElement;
  revise: HTMLButtonElement;
}

type Post = (message: WebviewToHost) => void;
type WorkflowRoute = "stop" | "pause" | "resume" | "restart" | "rerun";
type RevisionAction = "save" | "edit";
type RouteDiagnostic = { available: boolean; code?: string; reason?: string; authority: string };

const WORKFLOW_ROUTES = [
  "launch", "status", "stop", "pause", "resume", "restart", "save", "rerun", "edit", "external_discovery", "private_transcript_scan",
] as const;

const RELAUNCH_BOOTSTRAP_CODES: Partial<Record<WorkflowRoute, string>> = {
  resume: "DENIED_WORKFLOW_RESUME_MODEL_MEDIATION_REQUIRED",
  restart: "DENIED_WORKFLOW_RESTART_MODEL_MEDIATION_REQUIRED",
  rerun: "DENIED_WORKFLOW_RERUN_MODEL_MEDIATION_REQUIRED",
};

/** Attach workflow actions once; later renders only reconcile host-authoritative state. */
export function bindWorkflowView(elements: WorkflowElements, post: Post): void {
  elements.refresh.addEventListener("click", () => post({ type: "workflowRefresh" }));
  elements.discoverRoot.addEventListener("input", () => updateDiscoveryButton(elements));
  elements.discover.addEventListener("click", () => {
    const root = elements.discoverRoot.value.trim();
    if (root) post({ type: "workflowDiscover", root });
  });
  elements.editSource.addEventListener("input", () => updateRevisionButton(elements));
  elements.editReason.addEventListener("input", () => updateRevisionButton(elements));
  elements.revise.addEventListener("click", () => {
    const id = elements.detail.dataset.workflowId;
    const action = elements.revise.dataset.revisionAction;
    if (!id || !elements.editSource.value || !elements.editReason.value.trim()) return;
    if (action === "save") post({ type: "workflowSave", workflowId: id, source: elements.editSource.value, reason: elements.editReason.value });
    else if (action === "edit") post({ type: "workflowEdit", workflowId: id, source: elements.editSource.value, reason: elements.editReason.value });
  });
}

/** Render list, selected detail, route denials, and authority labels without interpreting provider markup. */
export function renderWorkflowView(snapshot: ConversationSnapshot, elements: WorkflowElements, post: Post): void {
  const value = snapshot.workflows;
  const retention = `${value.stale ? ` Cached rows are stale${value.staleReason ? `: ${value.staleReason}` : "."}` : ""}${value.truncated ? ` Additional workflow rows were omitted${value.omittedRows ? ` (${value.omittedRows})` : ""}.` : ""}`;
  const summary = value.available
    ? `${value.items.length} workflow${value.items.length === 1 ? "" : "s"}${value.refreshing ? "; refreshing" : ""}.${retention}`
    : `${value.reason ?? "Workflows are unavailable."}${value.code ? ` [${value.code}]` : ""}${retention}`;
  elements.status.textContent = `${summary} Routes: ${routeDiagnostics(value.routes)}`;
  elements.list.replaceChildren(...(value.items.length ? value.items.map((record) => workflowRow(record, post)) : [plain("workflow-empty", "No workflow occurrences.")]));
  const selected = value.selected;
  const previousWorkflowId = elements.detail.dataset.workflowId;
  elements.detail.hidden = !selected;
  elements.detail.dataset.workflowId = selected?.id ?? "";
  elements.detailTitle.textContent = selected?.title ?? "Workflow detail";
  elements.detailMeta.textContent = selected ? metadata(selected) : "";
  elements.detailDescription.textContent = selected?.description ?? "No description supplied.";
  elements.controls.replaceChildren(...(selected ? controlButtons(snapshot, selected, post) : []));
  const discovery = value.routes.external_discovery;
  const discoveryInvocable = !value.stale && (discovery?.available === true || canBootstrap(discovery, "read_only_observation"));
  elements.discover.dataset.routeAvailable = String(discoveryInvocable);
  elements.discoverRoot.disabled = !discoveryInvocable;
  elements.discover.title = discovery?.reason ?? "Select an explicit read-only transcript root.";
  elements.discoverRoot.title = elements.discover.title;
  updateDiscoveryButton(elements);
  const revisionAction: RevisionAction = selected?.revisionId ? "edit" : "save";
  const revisionRoute = value.routes[revisionAction];
  const revisionRouteInvocable = revisionRoute?.available === true || canBootstrap(revisionRoute, "kaizen_revision");
  const revisionAvailable = !!selected && !value.stale && selected.source !== "external" && selected.authority === "owned"
    && selected.state !== "control_lost" && selected.controlConfidence === "owning_query" && revisionRouteInvocable
    && (!(["completed", "failed", "killed", "failed_to_start"] as string[]).includes(selected.state) || !!selected.providerRunId);
  elements.revise.dataset.revisionAction = selected ? revisionAction : "";
  elements.revise.textContent = revisionAction === "edit" ? "Edit immutable revision" : "Save immutable revision";
  elements.revise.dataset.routeAvailable = String(revisionAvailable);
  elements.editSource.disabled = !revisionAvailable;
  elements.editReason.disabled = !revisionAvailable;
  if (selected && previousWorkflowId !== selected.id) {
    elements.editSource.value = "";
    elements.editReason.value = "";
  }
  updateRevisionButton(elements);
}

/** Create one list row retaining stable Kaizen identity and observational authority. */
function workflowRow(record: WorkflowRecordView, post: Post): HTMLElement {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "workflow-row";
  button.append(plain("workflow-row-title", record.title), plain("workflow-row-meta", metadata(record)), plain("workflow-row-description", record.description ?? "No description supplied."));
  button.addEventListener("click", () => post({ type: "workflowSelect", workflowId: record.id }));
  return button;
}

/** Build only controls independently advertised by the owning route and row authority. */
function controlButtons(snapshot: ConversationSnapshot, record: WorkflowRecordView, post: Post): HTMLElement[] {
  if (record.source === "external" || record.authority !== "owned" || record.state === "control_lost" || record.controlConfidence !== "owning_query") return [plain("workflow-control-note", "Read-only observation; control authority is unavailable.")];
  const actions: WorkflowRoute[] = ["stop", "pause", "resume", "restart", "rerun"];
  return actions.flatMap((action) => {
    const route = snapshot.workflows.routes[action];
    const bootstrap = canRelaunchBootstrap(action, route);
    if (bootstrap && !canRelaunchState(action, record.state, record.providerRunId)) return [];
    if ((!route?.available || record.controls[action] !== true) && !bootstrap) return [];
    const button = document.createElement("button");
    button.type = "button";
    button.className = action === "stop" ? "secondary-button danger" : "secondary-button";
    button.textContent = action[0].toUpperCase() + action.slice(1);
    button.disabled = action === "stop" && record.state === "stopping";
    button.title = bootstrap ? `${route.code}: ${route.reason ?? "Run the exact bounded model-mediated relaunch proof."}` : route.reason ?? "";
    button.addEventListener("click", () => post({ type: "workflowControl", workflowId: record.id, action }));
    return [button];
  });
}

/** Enable external discovery only after the daemon advertises the route and the user enters an explicit root. */
function updateDiscoveryButton(elements: WorkflowElements): void {
  elements.discover.disabled = elements.discover.dataset.routeAvailable !== "true" || !elements.discoverRoot.value.trim();
}

/** Enable immutable revision submission only for owned rows, an advertised edit/save route, and complete user input. */
function updateRevisionButton(elements: WorkflowElements): void {
  elements.revise.disabled = elements.revise.dataset.routeAvailable !== "true" || !elements.editSource.value || !elements.editReason.value.trim();
}

/** Expose only the exact proof-producing route when bounded evidence is its sole missing capability fact. */
function canBootstrap(route: { available: boolean; code?: string; authority: string } | undefined, authority: string): boolean {
  return route?.available === false && route.code === "DENIED_WORKFLOW_ROUTE_UNPROVEN" && route.authority === authority;
}

/** Permit only the exact daemon-declared model-mediated relaunch tuple; Pause is intentionally absent. */
function canRelaunchBootstrap(action: WorkflowRoute, route: RouteDiagnostic | undefined): boolean {
  const code = RELAUNCH_BOOTSTRAP_CODES[action];
  return code !== undefined && route?.available === false && route.authority === "model_mediated_workflow" && route.code === code;
}

/** Show a proof-producing relaunch only when the selected predecessor satisfies its route state contract. */
function canRelaunchState(action: WorkflowRoute, state: string, providerRunId?: string): boolean {
  return action === "resume" ? state === "killed" && !!providerRunId : action === "restart" ? ["completed", "failed", "killed", "failed_to_start"].includes(state) : action === "rerun" && ["completed", "failed", "killed", "failed_to_start"].includes(state) && !!providerRunId;
}

/** Render every workflow route descriptor, including unavailable routes, as inert diagnostics. */
function routeDiagnostics(routes: ConversationSnapshot["workflows"]["routes"]): string {
  return WORKFLOW_ROUTES.map((route) => {
    const diagnostic = routes[route];
    return `${route} { available=${diagnostic?.available === true}; authority=${diagnostic?.authority ?? "unavailable"}; code=${diagnostic?.code ?? "none"}; reason=${diagnostic?.reason ?? "none"} }`;
  }).join(" | ");
}

/** Format stable metadata without embedding HTML. */
function metadata(record: WorkflowRecordView): string {
  return [`state ${record.state}`, `source ${record.source}`, `authority ${record.authority}`, `freshness ${record.freshness}`, `confidence ${record.controlConfidence ?? "unavailable"}`, `id ${record.id}`, record.providerTaskId ? `task ${record.providerTaskId}` : undefined, record.providerRunId ? `run ${record.providerRunId}` : undefined].filter(Boolean).join(" · ");
}

/** Create inert text-only content. */
function plain(className: string, text: string): HTMLElement {
  const node = document.createElement("div");
  node.className = className;
  node.textContent = text;
  return node;
}
