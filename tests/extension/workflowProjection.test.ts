import assert from "node:assert/strict";
import test from "node:test";

import { WorkflowController } from "../../extension/src/workflowController";
import { WorkflowProjection } from "../../extension/src/workflowProjection";
import type { WireEvent } from "../../extension/src/webviewProtocol";

function event(sequence: number, id: string, marker: string, state?: string, controls?: Record<string, boolean>, details: Record<string, unknown> = {}): WireEvent {
  return { sequence_no: sequence, event_kind: "verification", marker: "point", agent_run_id: "run-1", body: JSON.stringify({ schema: "workflow_projection_v1", workflow_id: id, session_id: "session-1", agent_run_id: "run-1", source: "kaizen", authority: "owned", control_confidence: "owning_query", event_marker: marker, ...(state ? { state } : {}), ...(controls ? { controls } : {}), ...details }) };
}

test("workflow projection deduplicates replay and terminal completion wins a stopping race", () => {
  const projection = new WorkflowProjection();
  projection.mergeList([{ workflow_id: "wf-1", title: "<img onerror=boom>", state: "running", source: "kaizen", authority: "owned", sequence_no: 1, controls: { stop: true }, session_id: "session-1", agent_run_id: "run-1" }], "session-1", "run-1");
  projection.ingest([event(2, "wf-1", "task_progress"), event(3, "wf-1", "task_updated", "completed"), event(3, "wf-1", "task_updated", "failed")], "session-1", "run-1");
  projection.markStopping("wf-1");
  const record = projection.get("wf-1");
  assert.equal(record?.title, "<img onerror=boom>");
  assert.equal(record?.state, "completed");
  assert.equal(record?.sequenceNo, 3);
});

test("external workflow observations are read-only and disconnect marks owned controls lost", () => {
  const projection = new WorkflowProjection();
  projection.mergeList([
    { workflow_id: "owned", state: "running", source: "kaizen", authority: "owned", controls: { stop: true }, agent_run_id: "run-1" },
    { workflow_id: "terminal", state: "completed", source: "kaizen", authority: "owned", control_confidence: "owning_query", controls: { restart: true, rerun: true }, agent_run_id: "run-1" },
    { workflow_id: "other-run", state: "running", source: "kaizen", authority: "owned", control_confidence: "owning_query", controls: { stop: true }, agent_run_id: "run-2" },
    { workflow_id: "external", state: "running", source: "external", authority: "observational", controls: { stop: true } },
  ]);
  projection.markControlLost("run-1");
  assert.equal(projection.get("owned")?.state, "control_lost");
  assert.equal(projection.get("owned")?.controlConfidence, "lost");
  assert.deepEqual(projection.get("owned")?.controls, {});
  assert.equal(projection.get("terminal")?.state, "completed");
  assert.equal(projection.get("terminal")?.controlConfidence, "lost");
  assert.deepEqual(projection.get("terminal")?.controls, {});
  assert.equal(projection.get("other-run")?.state, "running");
  assert.equal(projection.get("other-run")?.controlConfidence, "owning_query");
  assert.deepEqual(projection.get("other-run")?.controls, { stop: true });
  assert.equal(projection.get("external")?.authority, "observational");
  assert.equal(projection.get("external")?.controlConfidence, "none");
  assert.deepEqual(projection.get("external")?.controls, {});
});

test("provider workflow snapshots drop multi-MiB source bodies and retain proven owning-query Stop authority", () => {
  const projection = new WorkflowProjection();
  projection.mergeList([{
    workflow_id: "owned", state: "running", workflow_name: "Hostile <script>", control_confidence: "owning_query",
    source: "kaizen", authority: "owned", controls: { stop: true }, provider_task_id: "task-1", last_tool_name: "Read", source_revision_id: "revision-1", input: { script: "x".repeat(2 * 1024 * 1024) },
  }]);
  assert.deepEqual(projection.get("owned"), {
    id: "owned", title: "Hostile <script>", state: "running", source: "kaizen", authority: "owned", freshness: "current",
    controlConfidence: "owning_query", controls: { stop: true }, sequenceNo: 0, providerTaskId: "task-1", lastTool: "Read", revisionId: "revision-1",
  });
});

test("durable workflow events preserve proven controls until an authoritative list replaces them", () => {
  const projection = new WorkflowProjection();
  projection.mergeList([{ workflow_id: "wf-1", state: "running", source: "kaizen", authority: "owned", sequence_no: 1, controls: { stop: true }, session_id: "session-1", agent_run_id: "run-1" }], "session-1", "run-1");
  projection.ingest([event(2, "wf-1", "task_progress")], "session-1", "run-1");
  assert.deepEqual(projection.get("wf-1")?.controls, { stop: true });
  projection.mergeList([{ workflow_id: "wf-1", state: "running", source: "kaizen", authority: "owned", sequence_no: 2, controls: {}, session_id: "session-1", agent_run_id: "run-1" }], "session-1", "run-1");
  assert.deepEqual(projection.get("wf-1")?.controls, {});
});

test("manual workflow refresh recovers dark capability state from query proof without provider inference", async () => {
  const controller = new WorkflowController();
  controller.configure(false, undefined);
  const requests: Array<Record<string, unknown> | undefined> = [];
  await controller.refresh({
    workflowList: async (args) => {
      requests.push(args);
      return {
        status: "OK",
        session_id: "session-1",
        agent_run_id: "run-1",
        workflow_capabilities: {
          launch: { available: true, authority: "sdk_workflow" },
          status: { available: true, authority: "sdk_workflow" },
          stop: { available: true, authority: "query.stopTask" },
        },
        workflows: [{ workflow_id: "wf-1", state: "running", source: "kaizen", authority: "owned", controls: { stop: true }, session_id: "session-1", agent_run_id: "run-1" }],
      };
    },
  }, "session-1", "run-1");
  assert.deepEqual(requests, [{ session_id: "session-1", refresh: true }]);
  const snapshot = controller.snapshot();
  assert.equal(snapshot.available, true);
  assert.equal(snapshot.routes.launch.available, true);
  assert.equal(snapshot.routes.status.available, true);
  assert.equal(snapshot.routes.stop.available, true);
  assert.equal(snapshot.items[0]?.id, "wf-1");
});

test("workflow records are globally bounded with explicit local omission truth", async () => {
  const controller = new WorkflowController();
  const routes = {
    launch: { available: true, authority: "sdk_workflow" },
    status: { available: true, authority: "sdk_workflow" },
    stop: { available: true, authority: "query.stopTask" },
  };
  const client = { workflowList: async () => ({
    status: "OK",
    session_id: "session-1",
    agent_run_id: "run-1",
    workflow_capabilities: routes,
    workflows_omitted: 2,
    workflows: Array.from({ length: 2_001 }, (_, index) => ({ workflow_id: `wf-${index}`, state: "running", source: "kaizen", authority: "owned", session_id: "session-1", agent_run_id: "run-1" })),
  }) };
  await controller.refresh(client, "session-1", "run-1");
  const snapshot = controller.snapshot();
  assert.equal(snapshot.items.length, 2_000);
  assert.equal(snapshot.truncated, true);
  assert.equal(snapshot.omittedRows, 3);
  assert.equal(snapshot.items.some((record) => record.id === "wf-0"), false);
  await controller.refresh(client, "session-1", "run-1");
  assert.equal(controller.snapshot().omittedRows, 3);
});

test("workflow controller invokes only advertised routes and Stop is idempotent while pending", async () => {
  const controller = new WorkflowController();
  controller.configure(true, { launch: { available: true, authority: "sdk_workflow" }, status: { available: true, authority: "sdk_workflow" }, stop: { available: true, authority: "query.stopTask" } });
  controller.ingest([event(1, "wf-1", "task_started", "running", { stop: true })], "session-1", "run-1");
  let resolveCall: ((value: Record<string, unknown>) => void) | undefined;
  let calls = 0;
  const client = {
    workflowControl: async () => {
      calls += 1;
      return new Promise<Record<string, unknown>>((resolve) => { resolveCall = resolve; });
    },
  };
  const first = controller.control(client, "wf-1", "stop");
  assert.equal(controller.snapshot().items[0]?.state, "stopping");
  const duplicate = await controller.control(client, "wf-1", "stop");
  assert.deepEqual(duplicate, { status: "OK", duplicate: true });
  assert.equal(calls, 1);
  resolveCall?.({ status: "OK" });
  await first;
  await controller.control({ workflowControl: async () => { throw new Error("transport uncertain"); } }, "wf-1", "stop");
  assert.equal(controller.snapshot().items[0]?.state, "control_lost");
  assert.equal((await controller.control(client, "wf-1", "pause")).code, "DENIED_WORKFLOW_ROUTE_UNAVAILABLE");
});

test("definitive workflow Stop denial restores the pre-admission state", async () => {
  const controller = new WorkflowController();
  controller.configure(true, { launch: { available: true, authority: "sdk_workflow" }, status: { available: true, authority: "sdk_workflow" }, stop: { available: true, authority: "query.stopTask" } });
  controller.ingest([event(1, "wf-1", "task_started", "running", { stop: true })], "session-1", "run-1");
  const response = await controller.control({ workflowControl: async () => ({ status: "DENIED", code: "DENIED_STOP" }) }, "wf-1", "stop");
  assert.equal(response.code, "DENIED_STOP");
  assert.equal(controller.snapshot().items[0]?.state, "running");
});

test("external discovery bootstraps its exact dark proof route and refreshes capability without pre-brightening", async () => {
  const controller = new WorkflowController();
  controller.configure(true, {
    launch: { available: true, authority: "sdk_workflow" },
    status: { available: true, authority: "sdk_workflow" },
    stop: { available: true, authority: "query.stopTask" },
    pause: { available: false, code: "DENIED_WORKFLOW_CONTROL_UNSUPPORTED", authority: "none" },
    external_discovery: { available: false, code: "DENIED_WORKFLOW_ROUTE_UNPROVEN", authority: "read_only_observation" },
  });
  const roots: unknown[] = [];
  let refreshes = 0;
  const external = { workflow_id: "external-1", state: "running", source: "external", authority: "observational", session_id: "session-1", agent_run_id: "run-1" };
  const client = {
    workflowDiscover: async (args?: Record<string, unknown>) => {
      roots.push(args?.root);
      return { status: "OK", workflows: [external] };
    },
    workflowList: async () => {
      refreshes += 1;
      return {
        status: "OK", session_id: "session-1", agent_run_id: "run-1", workflows: [external],
        workflow_capabilities: {
          launch: { available: true, authority: "sdk_workflow" }, status: { available: true, authority: "sdk_workflow" }, stop: { available: true, authority: "query.stopTask" },
          pause: { available: false, code: "DENIED_WORKFLOW_CONTROL_UNSUPPORTED", authority: "none" },
          external_discovery: { available: true, authority: "read_only_observation" },
        },
      };
    },
  };
  assert.equal((await controller.discover(client, "")).code, "DENIED_EXTERNAL_SCAN_ROOT");
  assert.deepEqual(roots, []);
  const response = await controller.discover(client, " D:\\explicit-transcripts ", "session-1", "run-1");
  assert.equal(response.status, "OK");
  assert.deepEqual(roots, ["D:\\explicit-transcripts"]);
  assert.equal(refreshes, 1);
  assert.equal(controller.snapshot().routes.external_discovery.available, true);
  assert.equal(controller.snapshot().routes.pause.available, false);
  assert.equal(controller.snapshot().items[0]?.id, "external-1");
  assert.equal(controller.snapshot().items[0]?.authority, "observational");
  assert.deepEqual(controller.snapshot().items[0]?.controls, {});
});

test("workflow Save and Edit stay distinct while sharing the strict immutable revision transport", async () => {
  const controller = new WorkflowController();
  controller.configure(true, {
    launch: { available: true, authority: "sdk_workflow" }, status: { available: true, authority: "sdk_workflow" }, stop: { available: true, authority: "query.stopTask" },
    save: { available: false, code: "DENIED_WORKFLOW_ROUTE_UNPROVEN", authority: "kaizen_revision" },
    edit: { available: false, code: "DENIED_WORKFLOW_ROUTE_UNPROVEN", authority: "kaizen_revision" },
  });
  controller.ingest([event(1, "wf-1", "task_started", "running")], "session-1", "run-1");
  const revisions: unknown[] = [];
  let refreshes = 0;
  const client = {
    workflowRevise: async (...args: unknown[]) => { revisions.push(args); return { status: "OK", route_proof: { status: "OK" } }; },
    workflowList: async () => {
      refreshes += 1;
      return {
        status: "OK", session_id: "session-1", agent_run_id: "run-1",
        workflows: [{ workflow_id: "wf-1", state: "running", source: "kaizen", authority: "owned", control_confidence: "owning_query", source_revision_id: "revision-1", session_id: "session-1", agent_run_id: "run-1" }],
        workflow_capabilities: {
          launch: { available: true, authority: "sdk_workflow" }, status: { available: true, authority: "sdk_workflow" }, stop: { available: true, authority: "query.stopTask" },
          save: { available: true, authority: "kaizen_revision" }, edit: { available: true, authority: "kaizen_revision" },
        },
      };
    },
  };
  assert.equal((await controller.revise(client, "save", "wf-1", "", "Reviewed")).code, "DENIED_WORKFLOW_SOURCE_TOO_LARGE");
  assert.equal((await controller.revise(client, "edit", "wf-1", "steps: []", "  ")).code, "DENIED_WORKFLOW_REVISION_REASON_REQUIRED");
  assert.deepEqual(revisions, []);
  assert.equal((await controller.revise(client, "save", "wf-1", "steps: []", "Saved")).status, "OK");
  assert.equal((await controller.revise(client, "edit", "wf-1", "steps: [edited]", "Edited")).status, "OK");
  assert.deepEqual(revisions, [["wf-1", "steps: []", "Saved", "save", undefined], ["wf-1", "steps: [edited]", "Edited", "edit", "revision-1"]]);
  assert.equal(refreshes, 1);
  assert.equal(controller.snapshot().routes.edit.available, true);
  assert.equal(controller.snapshot().routes.save.available, true);
  controller.controlLost("run-1");
  assert.equal((await controller.revise(client, "edit", "wf-1", "steps: []", "Reviewed")).code, "DENIED_WORKFLOW_CONTROL_LOST");
});

test("only exact model-mediated Resume Restart and Rerun bootstrap tuples dispatch", async () => {
  const codes = {
    resume: "DENIED_WORKFLOW_RESUME_MODEL_MEDIATION_REQUIRED",
    restart: "DENIED_WORKFLOW_RESTART_MODEL_MEDIATION_REQUIRED",
    rerun: "DENIED_WORKFLOW_RERUN_MODEL_MEDIATION_REQUIRED",
  } as const;
  for (const action of Object.keys(codes) as Array<keyof typeof codes>) {
    const controller = new WorkflowController();
    controller.configure(true, {
      launch: { available: true, authority: "sdk_workflow" }, status: { available: true, authority: "sdk_workflow" }, stop: { available: true, authority: "query.stopTask" },
      [action]: { available: false, code: codes[action], reason: `<img onerror=${action}>`, authority: "model_mediated_workflow" },
    });
    const predecessorState = action === "resume" ? "killed" : "completed";
    controller.ingest([event(1, "wf-1", "task_updated", predecessorState, undefined, action === "restart" ? {} : { provider_run_id: "wf_predecessor-run" })], "session-1", "run-1");
    const calls: unknown[] = [];
    const response = await controller.control({
      workflowControl: async (...args: unknown[]) => { calls.push(args); return { status: "OK" }; },
      workflowList: async () => ({
        status: "OK", session_id: "session-1", agent_run_id: "run-1",
        workflow_capabilities: {
          launch: { available: true, authority: "sdk_workflow" }, status: { available: true, authority: "sdk_workflow" }, stop: { available: true, authority: "query.stopTask" },
          [action]: { available: true, authority: "model_mediated_workflow" },
        },
        workflows: [{ workflow_id: "wf-1", state: "running", source: "kaizen", authority: "owned", control_confidence: "owning_query", controls: { [action]: true }, session_id: "session-1", agent_run_id: "run-1" }],
      }),
    }, "wf-1", action);
    assert.equal(response.status, "OK");
    assert.deepEqual(calls, [["wf-1", action, {}]]);
    assert.equal(controller.snapshot().routes[action].available, true);
  }

  for (const capability of [
    { available: false, code: "DENIED_WORKFLOW_PAUSE_UNSUPPORTED", authority: "none" },
    { available: false, code: codes.resume, authority: "none" },
    { available: false, code: "DENIED_WORKFLOW_ROUTE_UNPROVEN", authority: "model_mediated_workflow" },
  ]) {
    const action = capability.code === "DENIED_WORKFLOW_PAUSE_UNSUPPORTED" ? "pause" : "resume";
    const controller = new WorkflowController();
    controller.configure(true, { launch: { available: true, authority: "sdk_workflow" }, [action]: capability });
    controller.ingest([event(1, "wf-1", "task_started", "running", { [action]: true })], "session-1", "run-1");
    let called = false;
    const response = await controller.control({ workflowControl: async () => { called = true; return { status: "OK" }; } }, "wf-1", action);
    assert.equal(response.code, capability.code);
    assert.equal(called, false);
  }
});

test("model-mediated relaunch bootstrap rejects inapplicable predecessor states before transport", async () => {
  for (const [action, code] of [["resume", "DENIED_WORKFLOW_RESUME_REQUIRES_STOPPED_RUN"], ["restart", "DENIED_WORKFLOW_RELAUNCH_REQUIRES_TERMINAL"], ["rerun", "DENIED_WORKFLOW_RELAUNCH_REQUIRES_TERMINAL"]] as const) {
    const controller = new WorkflowController();
    controller.configure(true, {
      launch: { available: true, authority: "sdk_workflow" }, status: { available: true, authority: "sdk_workflow" }, stop: { available: true, authority: "query.stopTask" },
      [action]: { available: false, code: `DENIED_WORKFLOW_${action.toUpperCase()}_MODEL_MEDIATION_REQUIRED`, authority: "model_mediated_workflow" },
    });
    controller.ingest([event(1, "wf-1", "task_started", "running")], "session-1", "run-1");
    let called = false;
    const response = await controller.control({ workflowControl: async () => { called = true; return { status: "OK" }; } }, "wf-1", action);
    assert.equal(response.code, code);
    assert.equal(called, false);
  }
});

test("terminal Resume and Rerun bootstrap require provider run identity before transport", async () => {
  for (const [action, state, code] of [["resume", "killed", "DENIED_WORKFLOW_RESUME_MODEL_MEDIATION_REQUIRED"], ["rerun", "completed", "DENIED_WORKFLOW_RERUN_MODEL_MEDIATION_REQUIRED"]] as const) {
    const controller = new WorkflowController();
    controller.configure(true, {
      launch: { available: true, authority: "sdk_workflow" }, status: { available: true, authority: "sdk_workflow" }, stop: { available: true, authority: "query.stopTask" },
      [action]: { available: false, code, authority: "model_mediated_workflow" },
    });
    controller.ingest([event(1, "wf-1", "task_updated", state)], "session-1", "run-1");
    let calls = 0;
    const response = await controller.control({ workflowControl: async () => { calls += 1; return { status: "OK" }; } }, "wf-1", action);
    assert.equal(response.code, "DENIED_WORKFLOW_CONTROL_UNPROVEN");
    assert.equal(calls, 0);
  }
});

test("unproven control confidence blocks workflow control and revision before transport", async () => {
  for (const controlConfidence of [undefined, "none", "garbage"] as const) {
    const controller = new WorkflowController();
    controller.configure(true, {
      launch: { available: true, authority: "sdk_workflow" }, status: { available: true, authority: "sdk_workflow" }, stop: { available: true, authority: "query.stopTask" },
      save: { available: true, authority: "kaizen_revision" },
    });
    controller.ingest([event(1, "wf-1", "task_started", "running", { stop: true }, { control_confidence: controlConfidence })], "session-1", "run-1");
    let controls = 0;
    let revisions = 0;
    const client = {
      workflowControl: async () => { controls += 1; return { status: "OK" }; },
      workflowRevise: async () => { revisions += 1; return { status: "OK" }; },
    };
    assert.equal((await controller.control(client, "wf-1", "stop")).code, "DENIED_WORKFLOW_CONTROL_UNPROVEN");
    assert.equal((await controller.revise(client, "save", "wf-1", "steps: []", "Reviewed")).code, "DENIED_WORKFLOW_CONTROL_UNPROVEN");
    assert.equal(controls, 0);
    assert.equal(revisions, 0);
  }
});

test("terminal control loss blocks control and revision before transport", async () => {
  const controller = new WorkflowController();
  controller.configure(true, {
    launch: { available: true, authority: "sdk_workflow" }, status: { available: true, authority: "sdk_workflow" }, stop: { available: true, authority: "query.stopTask" },
    restart: { available: true, authority: "model_mediated_workflow" }, save: { available: true, authority: "kaizen_revision" },
  });
  controller.ingest([event(1, "wf-1", "task_updated", "completed", { restart: true })], "session-1", "run-1");
  controller.controlLost("run-1");
  let controls = 0;
  let revisions = 0;
  const client = {
    workflowControl: async () => { controls += 1; return { status: "OK" }; },
    workflowRevise: async () => { revisions += 1; return { status: "OK" }; },
  };
  assert.equal(controller.snapshot().items[0]?.state, "completed");
  assert.equal((await controller.control(client, "wf-1", "restart")).code, "DENIED_WORKFLOW_CONTROL_LOST");
  assert.equal((await controller.revise(client, "save", "wf-1", "steps: []", "Reviewed")).code, "DENIED_WORKFLOW_CONTROL_LOST");
  assert.equal(controls, 0);
  assert.equal(revisions, 0);
});

test("workflow proof bootstrap never bypasses version, policy, or authority denials", async () => {
  for (const capability of [
    { available: false, code: "DENIED_WORKFLOW_VERSION_UNSUPPORTED", authority: "read_only_observation" },
    { available: false, code: "DENIED_WORKFLOW_POLICY", authority: "read_only_observation" },
    { available: false, code: "DENIED_WORKFLOW_ROUTE_UNPROVEN", authority: "none" },
  ]) {
    const controller = new WorkflowController();
    controller.configure(true, { external_discovery: capability });
    let called = false;
    const response = await controller.discover({ workflowDiscover: async () => { called = true; return { status: "OK" }; } }, "D:\\bounded");
    assert.equal(response.code, capability.code);
    assert.equal(called, false);
  }
});
