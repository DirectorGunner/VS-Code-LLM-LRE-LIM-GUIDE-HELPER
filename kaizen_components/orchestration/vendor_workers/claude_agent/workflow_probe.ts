/** Exact private P4A Workflow probe contract and single-trace safety tracker. */

import { createHash } from "node:crypto";

import {
  ProtocolFailure,
  canonicalJson,
  idValue,
  objectValue,
  stringValue,
  type JsonObject,
} from "./protocol.js";

export const WORKFLOW_PROBE_NAME = "kaizen-p4a-readonly-probe";
export const WORKFLOW_PROBE_AGENT_PROMPT = "Use only kaizen_read_file with path README.md, start_line 1, end_line 1, and max_bytes 4096. Repeat that exact read until the host stops this workflow. Do not call any other tool or start another Workflow.";
export const WORKFLOW_PROBE_SCRIPT = `export const meta = {
  name: 'kaizen-p4a-readonly-probe',
  description: 'Run one bounded read-only nested agent until the host stops it',
  phases: [{ title: 'Read' }],
}
phase('Read')
return await agent('${WORKFLOW_PROBE_AGENT_PROMPT}', { label: 'bounded README line-one reader', phase: 'Read' })`;
export const WORKFLOW_PROBE_READ_TOOL = "mcp__kaizen__kaizen_read_file";
export const WORKFLOW_PROBE_READ_INPUT = {
  path: "README.md",
  start_line: 1,
  end_line: 1,
  max_bytes: 4096,
} as const;

export interface WorkflowProbeInput {
  probeId: string;
  input: JsonObject;
  inputSha256: string;
}

export interface WorkflowProbeCorrelation {
  probe_id: string;
  workflow_id: string;
  tool_use_id: string;
  task_id: string;
  input_sha256: string;
}

interface ProbeCandidate {
  probeId: string;
  toolUseId: string;
  inputSha256: string;
  taskId?: string;
  workflowId?: string;
  started: boolean;
  nestedSafe: boolean;
  poisoned: boolean;
  stopMapped: boolean;
  terminalSeen: boolean;
}

/** Return the only Workflow input eligible for the private P4A probe, bound to one validated probe identifier. */
export function canonicalWorkflowProbeInput(probeId: string): JsonObject {
  const cleanProbeId = idValue(probeId, "workflow.probe_id");
  return {
    name: WORKFLOW_PROBE_NAME,
    script: WORKFLOW_PROBE_SCRIPT,
    args: { kaizenProbeId: cleanProbeId },
  };
}

/** Hash the exact canonical probe input with the worker's cross-runtime sorted compact JSON representation. */
export function workflowProbeInputSha256(probeId: string): string {
  return createHash("sha256").update(canonicalJson(canonicalWorkflowProbeInput(probeId)), "utf8").digest("hex");
}

/** Validate one exact probe input and reject missing, altered, or extra fields as ineligible for live proof. */
export function validateCanonicalWorkflowProbeInput(value: unknown): WorkflowProbeInput {
  try {
    const input = objectValue(value, "workflow.input");
    if (Object.keys(input).length !== 3 || !Object.hasOwn(input, "name")
        || !Object.hasOwn(input, "script") || !Object.hasOwn(input, "args")) {
      throw new ProtocolFailure("DENIED_WORKFLOW_LIVE_PROBE_REQUIRED", "workflow.input");
    }
    const args = objectValue(input.args, "workflow.input.args");
    if (Object.keys(args).length !== 1 || !Object.hasOwn(args, "kaizenProbeId")) {
      throw new ProtocolFailure("DENIED_WORKFLOW_LIVE_PROBE_REQUIRED", "workflow.input.args");
    }
    const probeId = idValue(args.kaizenProbeId, "workflow.probe_id");
    const canonical = canonicalWorkflowProbeInput(probeId);
    if (canonicalJson(input) !== canonicalJson(canonical)) {
      throw new ProtocolFailure("DENIED_WORKFLOW_LIVE_PROBE_REQUIRED", "workflow.input");
    }
    return { probeId, input: canonical, inputSha256: workflowProbeInputSha256(probeId) };
  } catch (error) {
    if (error instanceof ProtocolFailure && error.code === "DENIED_WORKFLOW_LIVE_PROBE_REQUIRED") throw error;
    throw new ProtocolFailure("DENIED_WORKFLOW_LIVE_PROBE_REQUIRED", "workflow.input");
  }
}

/** Compare two complete probe correlations without accepting missing or additional identity state. */
function sameCorrelation(left: WorkflowProbeCorrelation, right: WorkflowProbeCorrelation): boolean {
  return left.probe_id === right.probe_id
    && left.workflow_id === right.workflow_id
    && left.tool_use_id === right.tool_use_id
    && left.task_id === right.task_id
    && left.input_sha256 === right.input_sha256;
}

/** Require the exact bounded nested README line-one read callback, including absence of extra fields. */
function isCanonicalRead(toolName: string, input: JsonObject): boolean {
  return toolName === WORKFLOW_PROBE_READ_TOOL
    && canonicalJson(input) === canonicalJson(WORKFLOW_PROBE_READ_INPUT);
}

/** Track one live read-only Workflow trace; cross-trace facts and unsafe nested attempts can never compose a proof. */
export class WorkflowProbeTracker {
  private candidate: ProbeCandidate | undefined;

  /** Admit the first exact canonical Workflow launch as the sole candidate; ordinary launches remain outside probe state. */
  launch(toolUseId: string, input: unknown): boolean {
    let validated: WorkflowProbeInput;
    try {
      validated = validateCanonicalWorkflowProbeInput(input);
    } catch {
      if (this.candidate) this.candidate.poisoned = true;
      return false;
    }
    const cleanToolUseId = idValue(toolUseId, "workflow.tool_use_id");
    if (this.candidate) {
      if (this.candidate.toolUseId === cleanToolUseId
          && this.candidate.probeId === validated.probeId
          && this.candidate.inputSha256 === validated.inputSha256) return true;
      this.candidate.poisoned = true;
      return false;
    }
    this.candidate = {
      probeId: validated.probeId,
      toolUseId: cleanToolUseId,
      inputSha256: validated.inputSha256,
      started: false,
      nestedSafe: false,
      poisoned: false,
      stopMapped: false,
      terminalSeen: false,
    };
    return true;
  }

  /** Bind the committed Workflow output task ID to the exact candidate tool use, rejecting conflicting replay. */
  bind(toolUseId: string, taskId: string): void {
    const candidate = this.candidate;
    if (!candidate || toolUseId !== candidate.toolUseId) return;
    if (candidate.taskId && candidate.taskId !== taskId) {
      throw new ProtocolFailure("DENIED_MODEL_IO_REPLAY_MISMATCH", "workflow.task_id");
    }
    candidate.taskId = idValue(taskId, "workflow.task_id");
  }

  /** Mark the candidate active only from its committed local-workflow task_started frame. */
  start(taskId: string, toolUseId: unknown, taskType: unknown): void {
    const candidate = this.candidate;
    if (!candidate || taskId !== candidate.taskId) return;
    if (toolUseId !== candidate.toolUseId || taskType !== "local_workflow") {
      candidate.poisoned = true;
      return;
    }
    candidate.started = true;
  }

  /** Observe one nested permission result; exact allowed README reads prove mediation while every unsafe shape poisons the trace. */
  nested(agentId: unknown, toolName: string, input: JsonObject, allowed: boolean): void {
    const candidate = this.candidate;
    if (!candidate) return;
    if (!candidate.started || typeof agentId !== "string" || !agentId
        || Buffer.byteLength(agentId, "utf8") > 256) {
      candidate.poisoned = true;
      return;
    }
    if (!isCanonicalRead(toolName, input)) {
      candidate.poisoned = true;
      return;
    }
    if (allowed) candidate.nestedSafe = true;
  }

  /** Validate and bind one exact private probe-stop request to the active safe candidate without marking Stop complete. */
  validateStop(value: unknown): WorkflowProbeCorrelation {
    const control = objectValue(value, "control_request");
    const expected = new Set(["op", "probe_id", "workflow_id", "tool_use_id", "task_id", "input_sha256"]);
    if (Object.keys(control).length !== expected.size || Object.keys(control).some((key) => !expected.has(key))
        || control.op !== "workflow.probe_stop") {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "control_request");
    }
    const correlation: WorkflowProbeCorrelation = {
      probe_id: idValue(control.probe_id, "probe_id"),
      workflow_id: idValue(control.workflow_id, "workflow_id"),
      tool_use_id: idValue(control.tool_use_id, "tool_use_id"),
      task_id: idValue(control.task_id, "task_id"),
      input_sha256: stringValue(control.input_sha256, "input_sha256", 64),
    };
    if (!/^[0-9a-f]{64}$/.test(correlation.input_sha256)) {
      throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "input_sha256");
    }
    const candidate = this.candidate;
    if (candidate?.workflowId && candidate.workflowId !== correlation.workflow_id) {
      throw new ProtocolFailure("DENIED_MODEL_IO_REPLAY_MISMATCH", "workflow_id");
    }
    const existing = this.correlation();
    if (existing && !sameCorrelation(existing, correlation)) {
      throw new ProtocolFailure("DENIED_MODEL_IO_REPLAY_MISMATCH", "workflow.probe_stop");
    }
    if (!candidate || candidate.poisoned || !candidate.started || !candidate.nestedSafe || !candidate.taskId
        || candidate.probeId !== correlation.probe_id || candidate.toolUseId !== correlation.tool_use_id
        || candidate.taskId !== correlation.task_id || candidate.inputSha256 !== correlation.input_sha256) {
      throw new ProtocolFailure("DENIED_WORKFLOW_LIVE_PROBE_REQUIRED", "workflow.probe_stop");
    }
    candidate.workflowId = correlation.workflow_id;
    return correlation;
  }

  /** Mark Query.stopTask mapping only after the exact correlated control result has committed and received its host ACK. */
  stop(correlation: WorkflowProbeCorrelation): void {
    const current = this.correlation();
    if (!current || !sameCorrelation(current, correlation)) {
      throw new ProtocolFailure("DENIED_MODEL_IO_REPLAY_MISMATCH", "workflow.probe_stop");
    }
    this.candidate!.stopMapped = true;
  }

  /** Mark terminal evidence only from a committed terminal task frame carrying the candidate task ID. */
  terminal(taskId: string): void {
    if (this.candidate?.taskId === taskId) this.candidate.terminalSeen = true;
  }

  /** Return the exact correlated proof identity only after launch, mapping, nested safety, Stop, and terminal evidence all hold. */
  proof(probeId: string): WorkflowProbeCorrelation {
    const candidate = this.candidate;
    const correlation = this.correlation();
    if (!candidate || !correlation || candidate.probeId !== idValue(probeId, "workflow.probe_id")
        || candidate.poisoned || !candidate.started || !candidate.nestedSafe
        || !candidate.stopMapped || !candidate.terminalSeen) {
      throw new ProtocolFailure("DENIED_WORKFLOW_LIVE_PROBE_REQUIRED", "workflow.probe");
    }
    return correlation;
  }

  /** Project the complete bound identity when available without exposing mutable tracker state. */
  private correlation(): WorkflowProbeCorrelation | undefined {
    const candidate = this.candidate;
    if (!candidate?.workflowId || !candidate.taskId) return undefined;
    return {
      probe_id: candidate.probeId,
      workflow_id: candidate.workflowId,
      tool_use_id: candidate.toolUseId,
      task_id: candidate.taskId,
      input_sha256: candidate.inputSha256,
    };
  }
}
