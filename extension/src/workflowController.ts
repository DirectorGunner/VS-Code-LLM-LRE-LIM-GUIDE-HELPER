/** Capability-gated workflow list, control, revision, and discovery coordination. */

import { normalizeWorkflowCapabilities, WorkflowCapabilityResult, WorkflowRoute } from "./sessionClient";
import { WorkflowProjection } from "./workflowProjection";
import type { WireEvent, WorkflowSnapshot } from "./webviewProtocol";

export interface WorkflowClient {
  workflowList?(args?: Record<string, unknown>): Promise<Record<string, unknown>>;
  workflowControl?(workflowId: string, action: string, args?: Record<string, unknown>): Promise<Record<string, unknown>>;
  workflowRevise?(workflowId: string, source: string, reason: string, revisionRoute: RevisionAction, expectedSourceRevisionId?: string): Promise<Record<string, unknown>>;
  workflowDiscover?(args?: Record<string, unknown>): Promise<Record<string, unknown>>;
}

type RevisionAction = "save" | "edit";

const RELAUNCH_BOOTSTRAP_CODES: Partial<Record<WorkflowRoute, string>> = {
  resume: "DENIED_WORKFLOW_RESUME_MODEL_MEDIATION_REQUIRED",
  restart: "DENIED_WORKFLOW_RESTART_MODEL_MEDIATION_REQUIRED",
  rerun: "DENIED_WORKFLOW_RERUN_MODEL_MEDIATION_REQUIRED",
};

/** Coordinate route capability and request idempotence while projection owns durable state. */
export class WorkflowController {
  private readonly projection = new WorkflowProjection();
  private enabled = false;
  private routes = normalizeWorkflowCapabilities(undefined);
  private code: string | undefined;
  private reason = "Workflows are unavailable from this daemon/runtime.";
  private refreshing = false;
  private stale = false;
  private truncated = false;
  private omittedRows = 0;
  private readonly pending = new Set<string>();

  /** Apply the selected engine's independent workflow feature and per-route results. */
  configure(enabled: boolean, routes: unknown): void {
    this.enabled = enabled;
    this.routes = normalizeWorkflowCapabilities(routes);
    const launch = this.routes.launch;
    this.code = launch.code;
    this.reason = enabled ? launch.reason ?? "Workflow launch is unavailable." : launch.reason ?? "Workflows are unavailable from this daemon/runtime.";
  }

  /** Return defensive list/detail/control state with a precise unavailable reason. */
  snapshot(selectedWorkflowId?: string): WorkflowSnapshot {
    const items = this.projection.snapshot();
    const localOmitted = this.projection.omittedCount();
    const routes = structuredClone(this.routes);
    return {
      available: this.enabled && this.routes.launch.available,
      ...(this.code ? { code: this.code } : {}),
      ...(!this.enabled || !this.routes.launch.available ? { reason: this.reason } : {}),
      refreshing: this.refreshing,
      ...(this.stale ? { stale: true, staleReason: this.reason } : {}),
      ...(this.truncated || localOmitted ? { truncated: true, omittedRows: this.omittedRows + localOmitted } : {}),
      routes,
      items,
      ...(selectedWorkflowId ? { selected: this.projection.get(selectedWorkflowId) } : {}),
    };
  }

  /** Fold workflow frames only after the session event pump releases committed wire events. */
  ingest(events: readonly WireEvent[], sessionId?: string, runId?: string): void { this.projection.ingest(events, sessionId, runId); }

  /** Manually refresh accumulated live proof and durable rows without invoking provider inference. */
  async refresh(client: WorkflowClient, sessionId?: string, runId?: string): Promise<void> {
    if (!client.workflowList || this.refreshing) return;
    this.refreshing = true;
    try {
      const response = await client.workflowList({ ...(sessionId ? { session_id: sessionId } : {}), refresh: true });
      if (response.status !== "OK") {
        this.projection.markControlLost(runId);
        return this.unavailable(response, "Workflow list is unavailable.");
      }
      if ((runId && response.agent_run_id !== runId) || (sessionId && response.session_id !== sessionId)) {
        this.projection.markControlLost(runId);
        return this.unavailable({ code: "DENIED_WORKFLOW_SCOPE_MISMATCH" }, "Workflow list identity did not match the active conversation.");
      }
      this.routes = normalizeWorkflowCapabilities(response.workflow_capabilities);
      this.enabled = ["launch", "status", "stop"].every((route) => this.routes[route as WorkflowRoute].available);
      const firstUnavailable = ["launch", "status", "stop"].map((route) => this.routes[route as WorkflowRoute]).find((route) => !route.available);
      this.code = firstUnavailable?.code;
      this.reason = firstUnavailable?.reason ?? (this.enabled ? "Workflow routes are proven for the active query." : "Workflow launch, status, and Stop require accumulated live proof.");
      this.projection.mergeList(response.workflows, sessionId, runId);
      this.stale = false;
      this.omittedRows = nonNegativeInteger(response.workflows_omitted);
      this.truncated = response.has_more === true || response.truncated === true || this.omittedRows > 0;
    } catch (error) {
      this.code = "DAEMON_UNREACHABLE";
      this.reason = `Workflow list unavailable: ${error instanceof Error ? error.message : String(error)}`;
      this.stale = true;
      this.projection.markControlLost(runId);
    } finally {
      this.refreshing = false;
    }
  }

  /** Invoke an advertised route once, enforce owning run identity, and never fabricate terminal state. */
  async control(client: WorkflowClient, workflowId: string, action: WorkflowRoute, args: Record<string, unknown> = {}): Promise<Record<string, unknown>> {
    const route = this.routes[action];
    const bootstrap = canRelaunchBootstrap(action, route);
    if (!this.enabled || (!route.available && !bootstrap) || !client.workflowControl) return denied(route, "DENIED_WORKFLOW_ROUTE_UNAVAILABLE");
    const record = workflowId ? this.projection.get(workflowId) : undefined;
    if (workflowId && !record) return { status: "DENIED", code: "DENIED_WORKFLOW_NOT_FOUND" };
    if (workflowId && (record?.source === "external" || record?.authority !== "owned")) return { status: "DENIED", code: "DENIED_WORKFLOW_OBSERVATIONAL_ONLY" };
    if (record?.controlConfidence !== "owning_query") return { status: "DENIED", code: record?.controlConfidence === "lost" ? "DENIED_WORKFLOW_CONTROL_LOST" : "DENIED_WORKFLOW_CONTROL_UNPROVEN" };
    if (record && bootstrap && !canRelaunchState(action, record.state, record.providerRunId)) return { status: "DENIED", code: action === "resume" && record.state !== "killed" ? "DENIED_WORKFLOW_RESUME_REQUIRES_STOPPED_RUN" : action !== "resume" && !["completed", "failed", "killed", "failed_to_start"].includes(record.state) ? "DENIED_WORKFLOW_RELAUNCH_REQUIRES_TERMINAL" : "DENIED_WORKFLOW_CONTROL_UNPROVEN" };
    if (workflowId && !bootstrap && ["stop", "pause", "resume", "restart", "rerun"].includes(action) && record?.controls[action] !== true) return { status: "DENIED", code: "DENIED_WORKFLOW_CONTROL_UNPROVEN" };
    const key = `${workflowId || "launch"}:${action}`;
    if (this.pending.has(key)) return { status: "OK", duplicate: true };
    this.pending.add(key);
    try {
      const pendingResponse = client.workflowControl(workflowId, action, args);
      if (action === "stop" && workflowId) this.projection.markStopping(workflowId);
      const response = await pendingResponse;
      if (response.status !== "OK") {
        if (action === "stop" && record) this.projection.restore(record);
        this.unavailable(response, `${action} is unavailable for this workflow.`);
      } else if (bootstrap) {
        await this.refresh(client, record?.sessionId, record?.agentRunId);
      }
      return response;
    } catch (error) {
      this.projection.markControlLost(record?.agentRunId);
      return { status: "ERROR", code: "DAEMON_UNREACHABLE", message: error instanceof Error ? error.message : String(error) };
    } finally {
      this.pending.delete(key);
    }
  }

  /** Save or edit source through the immutable revision route before any relaunch. */
  async revise(client: WorkflowClient, action: RevisionAction, workflowId: string, source: string, reason: string): Promise<Record<string, unknown>> {
    const record = workflowId ? this.projection.get(workflowId) : undefined;
    if (!record) return { status: "DENIED", code: "DENIED_WORKFLOW_NOT_FOUND" };
    if (record.source === "external" || record.authority !== "owned") return { status: "DENIED", code: "DENIED_WORKFLOW_OBSERVATIONAL_ONLY" };
    if (record.state === "control_lost" || record.controlConfidence !== "owning_query") return { status: "DENIED", code: record.controlConfidence === "lost" ? "DENIED_WORKFLOW_CONTROL_LOST" : "DENIED_WORKFLOW_CONTROL_UNPROVEN" };
    if (!validUtf8Text(source, 4 * 1024 * 1024)) return { status: "DENIED", code: "DENIED_WORKFLOW_SOURCE_TOO_LARGE" };
    if (!reason.trim()) return { status: "DENIED", code: "DENIED_WORKFLOW_REVISION_REASON_REQUIRED" };
    if (!validUtf8Text(reason, 4_096)) return { status: "DENIED", code: "DENIED_REVISION_REASON" };
    const route = this.routes[action];
    const bootstrap = canBootstrap(route, "kaizen_revision");
    if (!this.enabled || (!route.available && !bootstrap) || !client.workflowRevise) return denied(route, "DENIED_WORKFLOW_ROUTE_UNAVAILABLE");
    if (action === "save" && record.revisionId) return { status: "DENIED", code: "DENIED_WORKFLOW_REVISION_STALE" };
    if (action === "edit" && !record.revisionId) return { status: "DENIED", code: "DENIED_WORKFLOW_REVISION_LINEAGE" };
    const response = await client.workflowRevise(workflowId, source, reason, action, record.revisionId);
    const routeProof = response.route_proof;
    if (bootstrap && response.status === "OK" && typeof routeProof === "object" && routeProof !== null && (routeProof as Record<string, unknown>).status === "OK") {
      await this.refresh(client);
    }
    return response;
  }

  /** Merge read-only external observations and force observational authority in projection. */
  async discover(client: WorkflowClient, root: string, sessionId?: string, runId?: string): Promise<Record<string, unknown>> {
    const route = this.routes.external_discovery;
    const selectedRoot = typeof root === "string" ? root.trim() : "";
    if (!selectedRoot || selectedRoot.includes("\0") || Buffer.byteLength(selectedRoot, "utf8") > 32 * 1024) return { status: "DENIED", code: "DENIED_EXTERNAL_SCAN_ROOT", message: "Select an explicit bounded transcript root." };
    const bootstrap = canBootstrap(route, "read_only_observation");
    if ((!route.available && !bootstrap) || !client.workflowDiscover) return denied(route, "DENIED_WORKFLOW_ROUTE_UNAVAILABLE");
    const response = await client.workflowDiscover({ root: selectedRoot });
    if (response.status === "OK") {
      this.projection.mergeList(response.workflows, sessionId, runId);
      this.stale = false;
      if (bootstrap) await this.refresh(client, sessionId, runId);
    } else {
      this.unavailable(response, "External workflow discovery is unavailable.");
    }
    return response;
  }

  /** Preserve rows but mark active owned controls lost after query disconnection. */
  controlLost(runId?: string): void { this.projection.markControlLost(runId); }

  /** Record the best structured route denial without changing unrelated capabilities. */
  private unavailable(response: Record<string, unknown>, fallback: string): void {
    this.code = typeof response.code === "string" ? response.code : undefined;
    this.reason = typeof response.message === "string" ? response.message : fallback;
    this.stale = true;
  }
}

/** Return one structured unavailable response from an absent route descriptor. */
function denied(route: WorkflowCapabilityResult, fallback: string): Record<string, unknown> {
  return { status: "DENIED", code: route.code ?? fallback, message: route.reason ?? "Workflow route is unavailable." };
}

/** Permit only the exact bounded proof-producing route while its proof is the sole missing capability fact. */
function canBootstrap(route: WorkflowCapabilityResult, authority: string): boolean {
  return !route.available && route.code === "DENIED_WORKFLOW_ROUTE_UNPROVEN" && route.authority === authority;
}

/** Permit only the three daemon-declared model-mediated relaunch proof routes; Pause can never enter this path. */
function canRelaunchBootstrap(action: WorkflowRoute, route: WorkflowCapabilityResult): boolean {
  const code = RELAUNCH_BOOTSTRAP_CODES[action];
  return code !== undefined && !route.available && route.authority === "model_mediated_workflow" && route.code === code;
}

/** Reject proof-producing relaunch requests whose predecessor state cannot satisfy the route contract. */
function canRelaunchState(action: WorkflowRoute, state: string, providerRunId?: string): boolean {
  return action === "resume" ? state === "killed" && !!providerRunId : action === "restart" ? ["completed", "failed", "killed", "failed_to_start"].includes(state) : action === "rerun" && ["completed", "failed", "killed", "failed_to_start"].includes(state) && !!providerRunId;
}

/** Require non-empty NUL-free text whose UTF-16 and UTF-8 representations are both well formed and bounded. */
function validUtf8Text(value: string, maximumBytes: number): boolean {
  if (!value || value.includes("\0") || Buffer.byteLength(value, "utf8") > maximumBytes) return false;
  for (let index = 0; index < value.length; index += 1) {
    const unit = value.charCodeAt(index);
    if (unit >= 0xd800 && unit <= 0xdbff) {
      const next = value.charCodeAt(index + 1);
      if (next < 0xdc00 || next > 0xdfff) return false;
      index += 1;
    } else if (unit >= 0xdc00 && unit <= 0xdfff) return false;
  }
  return true;
}

/** Normalize optional omission counts without inferring a number from a boolean truncation flag. */
function nonNegativeInteger(value: unknown): number { return typeof value === "number" && Number.isSafeInteger(value) && value >= 0 ? value : 0; }
