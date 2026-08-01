/** Workflow and audit-output projections and commands. */

export type WorkflowState = "launching" | "running" | "paused" | "stopping" | "completed" | "failed" | "killed" | "failed_to_start" | "control_lost" | "unknown";

export interface WorkflowRecordView {
  id: string;
  title: string;
  description?: string;
  state: WorkflowState;
  source: "kaizen" | "external";
  authority: string;
  freshness: string;
  controlConfidence?: string;
  controls: Record<string, boolean>;
  sequenceNo: number;
  sessionId?: string;
  agentRunId?: string;
  providerTaskId?: string;
  providerRunId?: string;
  lastTool?: string;
  durationMs?: number;
  revisionId?: string;
}

export interface WorkflowSnapshot {
  available: boolean;
  code?: string;
  reason?: string;
  refreshing: boolean;
  stale?: boolean;
  staleReason?: string;
  truncated?: boolean;
  omittedRows?: number;
  routes: Record<string, { available: boolean; code?: string; reason?: string; authority: string }>;
  items: WorkflowRecordView[];
  selected?: WorkflowRecordView;
}

export interface WvWorkflowRefresh { type: "workflowRefresh"; }
export interface WvWorkflowSelect { type: "workflowSelect"; workflowId: string; }
export interface WvWorkflowControl { type: "workflowControl"; workflowId: string; action: "stop" | "pause" | "resume" | "restart" | "rerun"; }
export interface WvWorkflowSave { type: "workflowSave"; workflowId: string; source: string; reason: string; }
export interface WvWorkflowEdit { type: "workflowEdit"; workflowId: string; source: string; reason: string; }
export interface WvWorkflowDiscover { type: "workflowDiscover"; root: string; }

export interface AuditRevisionView {
  id: string;
  reason: string;
  payload?: string;
  payloadSha256: string;
  payloadBytes: number;
  loaded: boolean;
}

export interface AuditOutputItemView {
  id: string;
  createdAt: string;
  boundaryKind: string;
  direction: "outbound" | "inbound" | "internal";
  origin: "provider-original" | "kaizen-original";
  payload?: string;
  payloadSha256: string;
  payloadBytes: number;
  loaded: boolean;
  revisions: AuditRevisionView[];
}

export interface AuditRevisionMetadataView {
  id: string;
  createdAt: string;
  payloadSha256: string;
  payloadBytes: number;
  loaded: boolean;
  originalId?: string;
  reason?: string;
  payload?: string;
}

export interface AuditOutputSnapshot {
  available: boolean;
  enabled: boolean;
  reason?: string;
  items: AuditOutputItemView[];
  revisionItems: AuditRevisionMetadataView[];
  pendingGates: Array<{ correlationId: string; agentRunId: string; summary: string; originalId?: string; payloadLoaded?: boolean; selectedRevisionId?: string; unavailableReason?: string }>;
}

export interface WvAuditToggle { type: "auditToggle"; enabled: boolean; }
export interface WvAuditSelect { type: "auditSelect"; modelIoId: string; }
export interface WvAuditRevise { type: "auditRevise"; originalId: string; editedPayload: unknown; reason: string; correlationId?: string; }
export interface WvAuditDecision { type: "auditDecision"; correlationId: string; agentRunId: string; originalId: string; decision: "approve" | "deny"; }
