/** Workflow and Audit Output command coordination extracted from conversation lifecycle ownership. */

import { AuditOutputController, RevisionClient } from "./auditOutputController";
import { ActiveConversation, errorText, hasUnpairedSurrogate, responseBanner } from "./conversationControllerSupport";
import { WorkflowClient, WorkflowController } from "./workflowController";
import type { ApprovalCard } from "./eventReducer";

type WorkflowAction = "stop" | "pause" | "resume" | "restart" | "rerun";
type WorkflowRevisionAction = "save" | "edit";

interface CommandClient extends WorkflowClient, RevisionClient {
  auditMode?(enabled: boolean): Promise<Record<string, unknown>>;
}

interface CommandHost {
  active(): ActiveConversation | null;
  client(): CommandClient;
  banner(): { message: string; code?: string } | undefined;
  setBanner(value: { message: string; code?: string } | undefined): void;
  denyLocal(message: string, code: string): void;
  approval(agentRunId: string, correlationId: string): ApprovalCard | undefined;
  resolveApproval(correlationId: string, decision: "approve" | "deny", agentRunId: string, sourceRevisionId?: string): Promise<void>;
  navigateAudit(): void;
  refreshModelIo(): Promise<void>;
  broadcast(): void;
}

/** Coordinates user-issued Workflow and Audit Output commands while domain controllers retain their own state machines. */
export class ConversationWorkflowCommands {
  constructor(
    private readonly workflow: WorkflowController,
    private readonly audit: AuditOutputController,
    private readonly host: CommandHost,
  ) {}

  /** Refresh workflow rows without changing ordinary-chat availability or inferring control authority. */
  async refreshWorkflows(): Promise<void> {
    const active = this.host.active();
    await this.workflow.refresh(this.host.client(), active?.sessionId, active?.agentRunId);
    this.host.broadcast();
  }

  /** Apply one proven workflow control and surface structured denial without simulating state. */
  async runWorkflowControl(workflowId: string, action: WorkflowAction): Promise<void> {
    const active = this.host.active();
    const selected = this.workflow.snapshot().items.find((item) => item.id === workflowId);
    if (selected?.sessionId && active?.sessionId && selected.sessionId !== active.sessionId) return this.host.denyLocal("Workflow control belongs to another session", "DENIED_WORKFLOW_SESSION_MISMATCH");
    if (selected?.agentRunId && active?.agentRunId && selected.agentRunId !== active.agentRunId) return this.host.denyLocal("Workflow control belongs to another run", "DENIED_WORKFLOW_RUN_MISMATCH");
    const response = await this.workflow.control(this.host.client(), workflowId, action);
    if (response.status !== "OK") this.host.setBanner(responseBanner(response, `Workflow ${action} denied`));
    this.host.broadcast();
  }

  /** Save the first immutable workflow revision through the independently advertised Save route. */
  async runWorkflowSave(workflowId: string, source: string, reason: string): Promise<void> {
    await this.runWorkflowRevision("save", workflowId, source, reason);
  }

  /** Edit a saved workflow through the independently advertised Edit route without mutating prior source. */
  async runWorkflowEdit(workflowId: string, source: string, reason: string): Promise<void> {
    await this.runWorkflowRevision("edit", workflowId, source, reason);
  }

  /** Commit one immutable workflow revision after exact UTF-8 and reason bounds, keeping the original occurrence unchanged. */
  private async runWorkflowRevision(action: WorkflowRevisionAction, workflowId: string, source: string, reason: string): Promise<void> {
    if (!source || hasUnpairedSurrogate(source) || source.includes("\0") || Buffer.byteLength(source, "utf8") > 4 * 1024 * 1024) return this.host.denyLocal("Workflow source must be valid UTF-8 no larger than 4 MiB", "DENIED_WORKFLOW_SOURCE_TOO_LARGE");
    if (!reason.trim()) return this.host.denyLocal(`Workflow ${action} reason is required`, "DENIED_WORKFLOW_REVISION_REASON_REQUIRED");
    if (hasUnpairedSurrogate(reason) || reason.includes("\0") || Buffer.byteLength(reason, "utf8") > 4_096) return this.host.denyLocal(`Workflow ${action} reason must be valid UTF-8 no larger than 4096 bytes`, "DENIED_REVISION_REASON");
    const response = await this.workflow.revise(this.host.client(), action, workflowId, source, reason);
    if (response.status !== "OK") this.host.setBanner(responseBanner(response, `Workflow ${action} denied`));
    else await this.refreshWorkflows();
    this.host.broadcast();
  }

  /** Refresh read-only external workflow observations without granting control authority. */
  async runWorkflowDiscovery(root: string): Promise<void> {
    const active = this.host.active();
    const response = await this.workflow.discover(this.host.client(), root, active?.sessionId, active?.agentRunId);
    if (response.status !== "OK") this.host.setBanner(responseBanner(response, "Workflow discovery denied"));
    this.host.broadcast();
  }

  /** Commit an Audit Output edit as a new immutable revision and refresh authoritative history. */
  async runAuditRevision(originalId: string, editedPayload: unknown, reason: string, correlationId?: string): Promise<void> {
    const response = await this.audit.revise(this.host.client(), originalId, editedPayload, reason, correlationId);
    if (response.status !== "OK") this.host.setBanner(responseBanner(response, "Audit Output revision denied"));
    else await this.host.refreshModelIo();
    this.host.broadcast();
  }

  /** Persist explicit Audit Output mode through the owning daemon run before changing local UI state. */
  async runAuditMode(enabled: boolean): Promise<void> {
    const active = this.host.active();
    const client = this.host.client();
    if (!active || active.readOnly || !client.auditMode) return this.host.denyLocal("Audit Output requires an active supported driven conversation", "DENIED_AUDIT_OUTPUT_UNAVAILABLE");
    try {
      const response = await client.auditMode(enabled);
      if (response.status !== "OK" || response.audit_output !== enabled || !this.audit.setEnabled(active.sessionId, enabled)) {
        this.host.setBanner(responseBanner(response, "Audit Output mode change denied"));
      } else if (this.host.banner()?.code?.startsWith("DENIED_AUDIT_")) {
        this.host.setBanner(undefined);
      }
    } catch (error) {
      this.host.setBanner({ message: `Audit Output mode unavailable: ${errorText(error)}`, code: "DAEMON_UNREACHABLE" });
    }
    this.host.broadcast();
  }

  /** Resolve a gated approval only from its Audit screen and exact committed original reference. */
  async runAuditDecision(correlationId: string, agentRunId: string, originalId: string, decision: "approve" | "deny"): Promise<void> {
    const active = this.host.active();
    if (!active || !this.audit.isEnabled(active.sessionId)) return this.host.denyLocal("Audit Output mode is not enabled", "DENIED_AUDIT_OUTPUT_REVIEW_REQUIRED");
    const approval = this.host.approval(agentRunId, correlationId);
    if (!approval || approval.status !== "pending") return this.host.denyLocal("The Audit Output approval is stale", "DENIED_APPROVAL_NOT_OPEN");
    if (decision === "deny") return this.host.resolveApproval(correlationId, "deny", agentRunId);
    if (!approval.audit || approval.audit.originalModelIoId !== originalId || !this.audit.originalAvailable(originalId)) return this.host.denyLocal("The committed Audit Output original is unavailable or mismatched", "DENIED_AUDIT_OUTPUT_ORIGINAL_INVALID");
    await this.host.resolveApproval(correlationId, "approve", agentRunId, this.audit.selectedRevisionFor(originalId));
  }

  /** Move ordinary approval clicks to the authoritative Audit Output screen while the gate is enabled. */
  routeApprovalToAudit(): void {
    this.host.navigateAudit();
    this.host.setBanner({ message: "Review the committed original in Audit Output before approving or rejecting this action", code: "DENIED_AUDIT_OUTPUT_REVIEW_REQUIRED" });
    this.host.broadcast();
  }
}
