import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import * as fs from "node:fs";
import * as path from "node:path";
import test from "node:test";
import { pathToFileURL } from "node:url";

const compiledRoot = process.env.KAIZEN_CLAUDE_WORKER_COMPILED_ROOT;
if (!compiledRoot || !path.isAbsolute(compiledRoot)) {
  throw new Error("KAIZEN_CLAUDE_WORKER_COMPILED_ROOT must name the run-owned compiled worker output");
}
const workflowModule = path.join(compiledRoot, "workflow.js");
if (!fs.existsSync(workflowModule) || !fs.statSync(workflowModule).isFile()) {
  throw new Error(`compiled Claude workflow is missing: ${workflowModule}`);
}
const {
  WorkflowRelaunchFailure,
  WorkflowRelaunchLatch,
  workflowRelaunchIntent,
} = await import(pathToFileURL(workflowModule).href);

function canonical(value) {
  if (value === null || typeof value !== "object") return JSON.stringify(value);
  if (Array.isArray(value)) return "[" + value.map(canonical).join(",") + "]";
  return "{" + Object.keys(value).sort().map((key) => JSON.stringify(key) + ":" + canonical(value[key])).join(",") + "}";
}

function digest(value) {
  return createHash("sha256").update(Buffer.from(canonical(value), "utf8")).digest("hex");
}

/** @param {unknown} error */
function failureCode(error) {
  return typeof error === "object" && error !== null && "code" in error ? error.code : undefined;
}

function intent(route = "resume") {
  const source = { script: "export const meta={name:'x',description:'x',phases:[]}" };
  /** @type {Record<string, unknown>} */
  const expected = { ...source };
  /** @type {Record<string, any>} */
  const value = {
    schema: "workflow_relaunch_intent_v1",
    route,
    session_id: "as-test",
    source_workflow_id: "workflow-source",
    source_model_io_id: "mi-source",
    source_input: source,
    source_input_sha256: digest(source),
    predecessor_state: route === "resume" ? "killed" : "completed",
    expected_input: expected,
    expected_input_sha256: "",
  };
  if (route === "resume" || route === "rerun") {
    value.predecessor_run_id = "wf_predecessor-1";
    expected.resumeFromRunId = value.predecessor_run_id;
  }
  value.expected_input_sha256 = digest(expected);
  return value;
}

test("exact callback is one-shot across canUseTool and PreToolUse", () => {
  const latch = new WorkflowRelaunchLatch();
  const value = intent();
  latch.stage("ct-1", value);
  assert.equal(latch.gate("ct-1", "Workflow", "tool-1", value.expected_input, undefined), undefined);
  latch.launched("ct-1", "tool-1", "can_use_tool");
  assert.equal(latch.gate("ct-1", "Workflow", "tool-1", value.expected_input, undefined), undefined);
  latch.launched("ct-1", "tool-1", "pre_tool_use");
  assert.equal(latch.gate("ct-1", "kaizen_read_file", "nested-1", { path: "README.md" }, "agent-1"), undefined);
  assert.equal(latch.finish("ct-1"), undefined);
});

test("a third exact top-level Workflow callback is denied after launch", () => {
  const latch = new WorkflowRelaunchLatch();
  const value = intent();
  latch.stage("ct-1", value);
  assert.equal(latch.gate("ct-1", "Workflow", "tool-1", value.expected_input, undefined), undefined);
  latch.launched("ct-1", "tool-1", "pre_tool_use");
  assert.equal(
    latch.gate("ct-1", "Workflow", "tool-1", value.expected_input, undefined),
    "DENIED_MODEL_IO_REPLAY_MISMATCH",
  );
  assert.equal(latch.finish("ct-1"), "DENIED_MODEL_IO_REPLAY_MISMATCH");
});

test("mismatch, duplicate, recursive, non-Workflow, and scriptPath calls fail closed", () => {
  const value = intent();
  /** @type {Array<[string, string, any, string | undefined, string]>} */
  const invalidCases = [
    ["Workflow", "tool-1", { ...value.expected_input, args: { changed: true } }, undefined, "DENIED_MODEL_IO_REPLAY_MISMATCH"],
    ["Workflow", "tool-1", value.expected_input, "agent-1", "DENIED_MODEL_IO_REPLAY_MISMATCH"],
    ["kaizen_read_file", "tool-1", { path: "README.md" }, undefined, "DENIED_MODEL_IO_REPLAY_MISMATCH"],
  ];
  for (const [name, callId, input, agentId, code] of invalidCases) {
    const latch = new WorkflowRelaunchLatch();
    latch.stage("ct-1", value);
    assert.equal(latch.gate("ct-1", name, callId, input, agentId), code);
    assert.equal(latch.finish("ct-1"), code);
  }
  const duplicate = new WorkflowRelaunchLatch();
  duplicate.stage("ct-1", value);
  assert.equal(duplicate.gate("ct-1", "Workflow", "tool-1", value.expected_input, undefined), undefined);
  duplicate.launched("ct-1", "tool-1", "pre_tool_use");
  assert.equal(
    duplicate.gate("ct-1", "Workflow", "tool-2", value.expected_input, undefined),
    "DENIED_MODEL_IO_REPLAY_MISMATCH",
  );
  assert.equal(duplicate.finish("ct-1"), "DENIED_MODEL_IO_REPLAY_MISMATCH");
  const pathBacked = intent();
  pathBacked.expected_input = {
    scriptPath: "vendor/session/workflow.js",
    resumeFromRunId: pathBacked.predecessor_run_id,
  };
  pathBacked.expected_input_sha256 = digest(pathBacked.expected_input);
  assert.throws(
    () => workflowRelaunchIntent(pathBacked),
    (error) => error instanceof WorkflowRelaunchFailure && failureCode(error) === "DENIED_WORKFLOW_EVENT_INVALID",
  );
});

test("timeout and interrupt clear as unproven while ordinary turns remain unaffected", () => {
  let now = 0;
  const value = intent();
  const timeout = new WorkflowRelaunchLatch(() => now, 10);
  timeout.stage("ct-1", value);
  now = 11;
  assert.equal(
    timeout.gate("ct-1", "Workflow", "tool-1", value.expected_input, undefined),
    "DENIED_WORKFLOW_ROUTE_UNPROVEN",
  );
  assert.equal(timeout.finish("ct-1"), "DENIED_WORKFLOW_ROUTE_UNPROVEN");
  const interrupted = new WorkflowRelaunchLatch();
  interrupted.stage("ct-2", value);
  interrupted.interrupt("ct-2");
  assert.equal(interrupted.finish("ct-2"), "DENIED_WORKFLOW_ROUTE_UNPROVEN");
  const ordinary = new WorkflowRelaunchLatch();
  assert.equal(ordinary.gate("ct-3", "kaizen_read_file", "tool-3", { path: "README.md" }, undefined), undefined);
  assert.equal(ordinary.finish("ct-3"), undefined);
});
