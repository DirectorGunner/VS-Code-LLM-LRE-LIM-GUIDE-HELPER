/** Pinned-SDK Workflow input/output and bounded metadata normalization with no fabricated control semantics. */

import { createHash } from "node:crypto";

export type JsonObject = Record<string, unknown>;

export interface NormalizedWorkflowEvent extends JsonObject {
  kind: "launching" | "workflow_output" | "task_started" | "task_progress" | "task_updated" | "task_notification";
}

/** Fail-closed Workflow shape error carrying only a stable field. */
export class WorkflowFailure extends Error {
  /** Create a stable field-only Workflow denial without retaining untrusted content. */
  constructor(readonly field: string) {
    super(`DENIED_WORKFLOW_EVENT_INVALID: ${field}`);
  }
}

interface WorkflowProofTrace {
  toolUseId: string;
  taskId: string;
  stopMapped: boolean;
  terminalSeen: boolean;
  nestedMediated: boolean;
}

/** Correlate every live-proof fact to one Workflow occurrence; mixed traces can never compose a proof. */
export class WorkflowProofTracker {
  private readonly byTask = new Map<string, WorkflowProofTrace>();
  private readonly active = new Set<string>();

  /** Bind one task to one tool use idempotently and reject conflicting task replay. */
  bind(toolUseId: string, taskId: string): void {
    const current = this.byTask.get(taskId);
    if (current && current.toolUseId !== toolUseId) throw new WorkflowFailure("workflow.task_id");
    if (!current) this.byTask.set(taskId, { toolUseId, taskId, stopMapped: false, terminalSeen: false, nestedMediated: false });
  }

  /** Mark a bound trace active only from its matching local-workflow start event. */
  start(taskId: string, toolUseId: unknown, taskType: unknown): void {
    const trace = this.byTask.get(taskId);
    if (trace && toolUseId === trace.toolUseId && taskType === "local_workflow") this.active.add(taskId);
  }

  /** Record Stop mapping only on the trace already bound to the supplied task. */
  stop(taskId: string): void { const trace = this.byTask.get(taskId); if (trace) trace.stopMapped = true; }

  /** Record terminal evidence for a bound task and remove it from active mediation state. */
  terminal(taskId: string): void {
    const trace = this.byTask.get(taskId);
    if (trace) trace.terminalSeen = true;
    this.active.delete(taskId);
  }

  /** Attribute bounded nested mediation only when exactly one correlated Workflow is active. */
  nested(agentId: unknown): void {
    if (typeof agentId !== "string" || !agentId || Buffer.byteLength(agentId, "utf8") > 256 || this.active.size !== 1) return;
    const taskId = [...this.active][0];
    const trace = this.byTask.get(taskId);
    if (trace) trace.nestedMediated = true;
  }

  /** Report proof only when Stop, terminal, and nested mediation coexist on one trace. */
  isProven(): boolean {
    return [...this.byTask.values()].some((trace) => trace.stopMapped && trace.terminalSeen && trace.nestedMediated);
  }
}

/** Require one non-null Workflow object and attribute denial to the supplied field. */
function objectValue(value: unknown, field: string): JsonObject {
  if (value === null || typeof value !== "object" || Array.isArray(value)) throw new WorkflowFailure(field);
  return value as JsonObject;
}

/** Require non-empty UTF-8 text within the caller's byte ceiling. */
function stringValue(value: unknown, field: string, maximum = 4096): string {
  if (typeof value !== "string" || value.length < 1 || Buffer.byteLength(value, "utf8") > maximum) {
    throw new WorkflowFailure(field);
  }
  return value;
}

/** Serialize metadata with sorted object keys while omitting undefined members deterministically. */
function canonicalJson(value: unknown): string {
  if (value === null || typeof value !== "object") {
    const encoded = JSON.stringify(value);
    if (typeof encoded !== "string") throw new WorkflowFailure("workflow.metadata");
    return encoded;
  }
  if (Array.isArray(value)) return `[${value.map((item) => canonicalJson(item)).join(",")}]`;
  const object = value as JsonObject;
  const members: string[] = [];
  for (const key of Object.keys(object).sort()) {
    if (object[key] === undefined) continue;
    members.push(`${JSON.stringify(key)}:${canonicalJson(object[key])}`);
  }
  return `{${members.join(",")}}`;
}

/** Return the SHA-256 and byte length of canonicalized metadata without exposing its content. */
function digest(value: unknown): { sha256: string; bytes: number } {
  const payload = Buffer.from(canonicalJson(value), "utf8");
  return { sha256: createHash("sha256").update(payload).digest("hex"), bytes: payload.length };
}

/** Project one text field as namespaced digest and byte-count metadata. */
function textDigest(field: string, value: string): JsonObject {
  const payload = Buffer.from(value, "utf8");
  return {
    [`${field}_sha256`]: createHash("sha256").update(payload).digest("hex"),
    [`${field}_bytes`]: payload.length,
  };
}

/** Project canonical usage data as bounded digest metadata only. */
function usageDigest(value: unknown): JsonObject {
  const metadata = digest(value);
  return { usage_sha256: metadata.sha256, usage_bytes: metadata.bytes };
}

/** Return the exact bounded built-in Workflow input or deny unknown/path-backed fields before host authorization. */
export function workflowInput(value: unknown): JsonObject {
  const input = objectValue(value, "workflow.input");
  const allowed = new Set(["script", "name", "description", "title", "args", "scriptPath", "resumeFromRunId"]);
  if (Object.keys(input).some((key) => !allowed.has(key))) throw new WorkflowFailure("workflow.input");
  if (input.script !== undefined && (typeof input.script !== "string" || Buffer.byteLength(input.script, "utf8") > 4 * 1024 * 1024)) {
    throw new WorkflowFailure("workflow.input.script");
  }
  for (const field of ["name", "title", "resumeFromRunId"] as const) {
    if (input[field] !== undefined) stringValue(input[field], `workflow.input.${field}`, 256);
  }
  if (input.resumeFromRunId !== undefined && !/^wf_[a-z0-9-]{6,}$/.test(String(input.resumeFromRunId))) {
    throw new WorkflowFailure("workflow.input.resumeFromRunId");
  }
  for (const field of ["description", "scriptPath"] as const) {
    if (input[field] !== undefined) stringValue(input[field], `workflow.input.${field}`, 4096);
  }
  if (input.args !== undefined) objectValue(input.args, "workflow.input.args");
  if (input.script === undefined && input.name === undefined && input.scriptPath === undefined) {
    throw new WorkflowFailure("workflow.input.source");
  }
  return { ...input };
}

export interface WorkflowRelaunchIntent extends JsonObject {
  schema: "workflow_relaunch_intent_v1";
  route: "resume" | "restart" | "rerun";
  session_id: string;
  source_workflow_id: string;
  source_model_io_id: string;
  source_revision_id?: string;
  source_input: JsonObject;
  source_input_sha256: string;
  predecessor_state: "failed_to_start" | "completed" | "failed" | "killed";
  predecessor_run_id?: string;
  expected_input: JsonObject;
  expected_input_sha256: string;
}

/** Stable relaunch-latch refusal carrying no provider or script content. */
export class WorkflowRelaunchFailure extends Error {
  /** Preserve one allowlisted denial code and bounded field. */
  constructor(readonly code: string, readonly field: string) {
    super(code + ": " + field);
  }
}

/** Return one exact immutable relaunch intent shared with the Python workflow contract. */
export function workflowRelaunchIntent(value: unknown): WorkflowRelaunchIntent {
  const intent = objectValue(value, "workflow.relaunch");
  const route = intent.route;
  if (route !== "resume" && route !== "restart" && route !== "rerun") {
    throw new WorkflowRelaunchFailure("DENIED_WORKFLOW_EVENT_INVALID", "workflow.relaunch.route");
  }
  const required = new Set([
    "schema", "route", "session_id", "source_workflow_id", "source_model_io_id", "source_input",
    "source_input_sha256", "predecessor_state", "expected_input", "expected_input_sha256",
  ]);
  if (route === "resume" || route === "rerun") required.add("predecessor_run_id");
  const allowed = new Set([...required, "source_revision_id"]);
  const keys = Object.keys(intent);
  if (keys.some((key) => !allowed.has(key)) || [...required].some((key) => !Object.hasOwn(intent, key))) {
    throw new WorkflowRelaunchFailure("DENIED_WORKFLOW_EVENT_INVALID", "workflow.relaunch");
  }
  if (intent.schema !== "workflow_relaunch_intent_v1") {
    throw new WorkflowRelaunchFailure("DENIED_WORKFLOW_EVENT_INVALID", "workflow.relaunch.schema");
  }
  for (const field of ["session_id", "source_workflow_id", "source_model_io_id"] as const) {
    const item = stringValue(intent[field], "workflow.relaunch." + field, 256);
    if (!/^[A-Za-z0-9._:-]+$/.test(item)) {
      throw new WorkflowRelaunchFailure("DENIED_WORKFLOW_EVENT_INVALID", "workflow.relaunch." + field);
    }
  }
  if (intent.source_revision_id !== undefined) {
    const revision = stringValue(intent.source_revision_id, "workflow.relaunch.source_revision_id", 256);
    if (!/^[A-Za-z0-9._:-]+$/.test(revision)) {
      throw new WorkflowRelaunchFailure("DENIED_WORKFLOW_EVENT_INVALID", "workflow.relaunch.source_revision_id");
    }
  }
  const predecessorState = intent.predecessor_state;
  if (!new Set(["failed_to_start", "completed", "failed", "killed"]).has(String(predecessorState))
      || (route === "resume" && predecessorState !== "killed")) {
    throw new WorkflowRelaunchFailure("DENIED_WORKFLOW_EVENT_INVALID", "workflow.relaunch.predecessor_state");
  }
  const predecessorRunId = intent.predecessor_run_id;
  if (route === "resume" || route === "rerun") {
    if (typeof predecessorRunId !== "string" || !/^wf_[a-z0-9-]{6,256}$/.test(predecessorRunId)) {
      throw new WorkflowRelaunchFailure("DENIED_WORKFLOW_EVENT_INVALID", "workflow.relaunch.predecessor_run_id");
    }
  } else if (predecessorRunId !== undefined) {
    throw new WorkflowRelaunchFailure("DENIED_WORKFLOW_EVENT_INVALID", "workflow.relaunch.predecessor_run_id");
  }
  let sourceInput: JsonObject;
  let expectedInput: JsonObject;
  try {
    sourceInput = workflowInput(intent.source_input);
    expectedInput = workflowInput(intent.expected_input);
  } catch (error) {
    const field = error instanceof WorkflowFailure ? error.field : "workflow.input";
    throw new WorkflowRelaunchFailure("DENIED_WORKFLOW_EVENT_INVALID", field);
  }
  if (Object.hasOwn(sourceInput, "scriptPath") || Object.hasOwn(expectedInput, "scriptPath")) {
    throw new WorkflowRelaunchFailure("DENIED_WORKFLOW_EVENT_INVALID", "workflow.input.scriptPath");
  }
  const sourceSha256 = digest(sourceInput).sha256;
  const expectedSha256 = digest(expectedInput).sha256;
  if (intent.source_input_sha256 !== sourceSha256 || intent.expected_input_sha256 !== expectedSha256) {
    throw new WorkflowRelaunchFailure("DENIED_MODEL_IO_REPLAY_MISMATCH", "workflow.relaunch.input_sha256");
  }
  const replay = { ...sourceInput };
  delete replay.resumeFromRunId;
  if (route === "resume" || route === "rerun") replay.resumeFromRunId = predecessorRunId;
  if (canonicalJson(replay) !== canonicalJson(expectedInput)) {
    throw new WorkflowRelaunchFailure("DENIED_MODEL_IO_REPLAY_MISMATCH", "workflow.relaunch.expected_input");
  }
  return {
    ...intent,
    schema: "workflow_relaunch_intent_v1",
    route,
    session_id: String(intent.session_id),
    source_workflow_id: String(intent.source_workflow_id),
    source_model_io_id: String(intent.source_model_io_id),
    source_input: sourceInput,
    source_input_sha256: sourceSha256,
    predecessor_state: predecessorState as WorkflowRelaunchIntent["predecessor_state"],
    expected_input: expectedInput,
    expected_input_sha256: expectedSha256,
  } as WorkflowRelaunchIntent;
}

interface WorkflowRelaunchLatchState {
  turnId: string;
  expectedInput: JsonObject;
  expectedSha256: string;
  expiresAt: number;
  toolUseId?: string;
  launched: boolean;
  failureCode?: string;
}

/** Constrain one ordinary streaming turn to one exact top-level Workflow launch without private SDK calls. */
export class WorkflowRelaunchLatch {
  private state: WorkflowRelaunchLatchState | undefined;

  /** Inject a deterministic clock only for bounded offline tests. */
  constructor(private readonly now = (): number => Date.now(), private readonly timeoutMs = 120_000) {}

  /** Install one validated latch before the corresponding user message enters Query.streamInput. */
  stage(turnId: string, value: unknown): WorkflowRelaunchIntent {
    if (this.state) throw new WorkflowRelaunchFailure("DENIED_MODEL_IO_REPLAY_MISMATCH", "workflow.relaunch.latch");
    const intent = workflowRelaunchIntent(value);
    this.state = {
      turnId,
      expectedInput: intent.expected_input,
      expectedSha256: intent.expected_input_sha256,
      expiresAt: this.now() + this.timeoutMs,
      launched: false,
    };
    return intent;
  }

  /** Return a denial only when the active latch forbids this callback; ordinary turns return undefined. */
  gate(turnId: string, toolName: string, toolUseId: string, input: JsonObject, agentId: unknown): string | undefined {
    const state = this.state;
    if (!state) return undefined;
    if (state.turnId !== turnId) return this.deny("DENIED_MODEL_IO_REPLAY_MISMATCH");
    if (this.now() > state.expiresAt) return this.deny("DENIED_WORKFLOW_ROUTE_UNPROVEN");
    if (state.failureCode) return state.failureCode;
    const nested = typeof agentId === "string" && agentId.length > 0;
    if (toolName !== "Workflow") {
      if (state.launched && nested) return undefined;
      return this.deny("DENIED_MODEL_IO_REPLAY_MISMATCH");
    }
    if (agentId !== undefined) return this.deny("DENIED_MODEL_IO_REPLAY_MISMATCH");
    if (state.launched) return this.deny("DENIED_MODEL_IO_REPLAY_MISMATCH");
    let clean: JsonObject;
    try {
      clean = workflowInput(input);
    } catch {
      return this.deny("DENIED_WORKFLOW_EVENT_INVALID");
    }
    if (Object.hasOwn(clean, "scriptPath")) return this.deny("DENIED_WORKFLOW_EVENT_INVALID");
    if (digest(clean).sha256 !== state.expectedSha256 || canonicalJson(clean) !== canonicalJson(state.expectedInput)) {
      return this.deny("DENIED_MODEL_IO_REPLAY_MISMATCH");
    }
    if (state.toolUseId !== undefined && state.toolUseId !== toolUseId) {
      return this.deny("DENIED_MODEL_IO_REPLAY_MISMATCH");
    }
    state.toolUseId = toolUseId;
    return undefined;
  }

  /** Consume the latch only at the final pre-execution Workflow hook for its exact tool-use ID. */
  launched(turnId: string, toolUseId: string, phase: string): void {
    const state = this.state;
    if (!state || state.turnId !== turnId || state.toolUseId !== toolUseId) return;
    if (phase === "pre_tool_use") state.launched = true;
  }

  /** Mark an interrupted relaunch unproven while retaining the latch until its terminal turn result. */
  interrupt(turnId: string): void {
    if (this.state?.turnId === turnId) this.deny("DENIED_WORKFLOW_ROUTE_UNPROVEN");
  }

  /** Clear one terminal turn and return its authoritative latch failure, if any. */
  finish(turnId: string): string | undefined {
    const state = this.state;
    if (!state) return undefined;
    const code = state.turnId !== turnId
      ? "DENIED_MODEL_IO_REPLAY_MISMATCH"
      : state.failureCode ?? (state.launched ? undefined : "DENIED_WORKFLOW_ROUTE_UNPROVEN");
    this.state = undefined;
    return code;
  }

  /** Drop all private latch state during worker teardown. */
  clear(): void {
    this.state = undefined;
  }

  /** Preserve the first latch failure so later model behavior cannot repair a violated route. */
  private deny(code: string): string {
    if (this.state && this.state.failureCode === undefined) this.state.failureCode = code;
    return this.state?.failureCode ?? code;
  }
}

/** Build metadata-only launch projection after the exact callback input is committed and allowed. */
export function workflowLaunching(toolUseId: string, input: unknown): NormalizedWorkflowEvent {
  const clean = workflowInput(input);
  const metadata = digest(clean);
  const sourceKind = clean.script !== undefined ? "inline_script"
    : clean.scriptPath !== undefined ? "script_path" : clean.resumeFromRunId !== undefined ? "resume" : "named";
  return {
    kind: "launching",
    tool_use_id: stringValue(toolUseId, "workflow.tool_use_id", 128),
    input_sha256: metadata.sha256,
    input_bytes: metadata.bytes,
    source_kind: sourceKind,
    ...(typeof clean.name === "string" ? { workflow_name: clean.name } : {}),
    ...(typeof clean.title === "string" ? { title: clean.title } : {}),
  };
}

/** Recover an object Workflow result from direct content or its first text block; malformed text remains unprojected. */
function resultPayload(content: unknown): JsonObject | undefined {
  if (content !== null && typeof content === "object" && !Array.isArray(content)) return content as JsonObject;
  let text: string | undefined;
  if (typeof content === "string") text = content;
  else if (Array.isArray(content)) {
    const block = content.find((item) => item !== null && typeof item === "object" && (item as JsonObject).type === "text");
    if (block && typeof (block as JsonObject).text === "string") text = (block as JsonObject).text as string;
  }
  if (!text) return undefined;
  try {
    return objectValue(JSON.parse(text), "workflow.output");
  } catch {
    return undefined;
  }
}

/** Extract WorkflowOutput tool results for known Workflow tool-use IDs from one complete SDK user message. */
export function workflowOutputs(message: unknown, knownToolUseIds: ReadonlySet<string>): NormalizedWorkflowEvent[] {
  const root = objectValue(message, "sdk_message");
  if (root.type !== "user") return [];
  const envelope = objectValue(root.message, "sdk_message.message");
  if (!Array.isArray(envelope.content)) return [];
  const results: NormalizedWorkflowEvent[] = [];
  for (const rawBlock of envelope.content) {
    if (rawBlock === null || typeof rawBlock !== "object" || Array.isArray(rawBlock)) continue;
    const block = rawBlock as JsonObject;
    if (block.type !== "tool_result" || typeof block.tool_use_id !== "string" || !knownToolUseIds.has(block.tool_use_id)) continue;
    const output = resultPayload(block.content);
    if (!output) {
      results.push({ kind: "workflow_output", tool_use_id: stringValue(block.tool_use_id, "workflow.tool_use_id", 128), error_code: "DENIED_WORKFLOW_OUTPUT_INVALID" });
      continue;
    }
    const error = typeof output.error === "string" && output.error ? output.error : undefined;
    if (error) {
      results.push({
        kind: "workflow_output",
        tool_use_id: stringValue(block.tool_use_id, "workflow.tool_use_id", 128),
        error_code: "DENIED_WORKFLOW_PROVIDER_ERROR",
        ...textDigest("error", error),
      });
      continue;
    }
    if ((output.status !== "async_launched" && output.status !== "remote_launched")
        || typeof output.taskId !== "string" || !output.taskId) {
      results.push({ kind: "workflow_output", tool_use_id: stringValue(block.tool_use_id, "workflow.tool_use_id", 128), error_code: "DENIED_WORKFLOW_OUTPUT_INVALID" });
      continue;
    }
    const taskId = stringValue(output.taskId, "workflow.output.taskId", 128);
    results.push({
      kind: "workflow_output",
      tool_use_id: stringValue(block.tool_use_id, "workflow.tool_use_id", 128),
      task_id: taskId,
      ...(typeof output.runId === "string" ? { run_id: stringValue(output.runId, "workflow.output.runId", 256) } : {}),
      ...(typeof output.summary === "string" ? textDigest("summary", output.summary) : {}),
      ...(typeof output.workflowName === "string"
        ? { workflow_name: stringValue(output.workflowName, "workflow.output.workflowName", 256) } : {}),
      status: output.status,
    });
  }
  return results;
}

/** Normalize pinned SDK task_started/task_progress/task_updated/task_notification messages without reading output_file. */
export function normalizeTaskEvent(message: unknown): NormalizedWorkflowEvent | undefined {
  const root = objectValue(message, "sdk_message");
  if (root.type !== "system" || typeof root.subtype !== "string") return undefined;
  const taskId = typeof root.task_id === "string" && root.task_id
    ? stringValue(root.task_id, "task.task_id", 128) : undefined;
  if (!taskId) return undefined;
  if (root.subtype === "task_started") {
    return {
      kind: "task_started",
      task_id: taskId,
      ...(typeof root.tool_use_id === "string"
        ? { tool_use_id: stringValue(root.tool_use_id, "task.tool_use_id", 128) } : {}),
      ...(typeof root.description === "string" ? textDigest("description", root.description) : {}),
      ...(typeof root.workflow_name === "string"
        ? { workflow_name: stringValue(root.workflow_name, "task.workflow_name", 256) } : {}),
      ...(typeof root.task_type === "string" ? { task_type: stringValue(root.task_type, "task.task_type", 128) } : {}),
    };
  }
  if (root.subtype === "task_progress") {
    return {
      kind: "task_progress",
      task_id: taskId,
      ...(typeof root.description === "string" ? textDigest("description", root.description) : {}),
      ...(root.usage !== null && typeof root.usage === "object" ? usageDigest(root.usage) : {}),
      ...(typeof root.last_tool_name === "string"
        ? { last_tool_name: stringValue(root.last_tool_name, "task.last_tool_name", 256) } : {}),
      ...(typeof root.summary === "string" ? textDigest("summary", root.summary) : {}),
    };
  }
  if (root.subtype === "task_updated") {
    const rawPatch = objectValue(root.patch, "task_updated.patch");
    const allowed = new Set(["status", "description", "end_time", "total_paused_ms", "error", "is_backgrounded"]);
    if (Object.keys(rawPatch).some((key) => !allowed.has(key))) throw new WorkflowFailure("task_updated.patch");
    const patch: JsonObject = {};
    if (rawPatch.status !== undefined) patch.status = stringValue(rawPatch.status, "task_updated.status", 64);
    if (rawPatch.description !== undefined) {
      if (typeof rawPatch.description !== "string") throw new WorkflowFailure("task_updated.description");
      Object.assign(patch, textDigest("description", rawPatch.description));
    }
    if (rawPatch.end_time !== undefined) patch.end_time = stringValue(rawPatch.end_time, "task_updated.end_time", 128);
    if (rawPatch.error !== undefined) {
      if (typeof rawPatch.error !== "string") throw new WorkflowFailure("task_updated.error");
      Object.assign(patch, textDigest("error", rawPatch.error));
    }
    if (rawPatch.total_paused_ms !== undefined) {
      if (!Number.isSafeInteger(rawPatch.total_paused_ms) || (rawPatch.total_paused_ms as number) < 0) throw new WorkflowFailure("task_updated.total_paused_ms");
      patch.total_paused_ms = rawPatch.total_paused_ms;
    }
    if (rawPatch.is_backgrounded !== undefined) {
      if (typeof rawPatch.is_backgrounded !== "boolean") throw new WorkflowFailure("task_updated.is_backgrounded");
      patch.is_backgrounded = rawPatch.is_backgrounded;
    }
    return { kind: "task_updated", task_id: taskId, patch };
  }
  if (root.subtype === "task_notification") {
    if (!new Set(["completed", "failed", "stopped"]).has(String(root.status))) throw new WorkflowFailure("task_notification.status");
    return {
      kind: "task_notification",
      task_id: taskId,
      status: root.status,
      ...(typeof root.summary === "string" ? textDigest("summary", root.summary) : {}),
      ...(root.usage !== null && typeof root.usage === "object" ? usageDigest(root.usage) : {}),
    };
  }
  return undefined;
}
