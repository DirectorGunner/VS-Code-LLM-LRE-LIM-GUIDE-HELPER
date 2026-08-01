/** Chat-asset contract tests: workflow routes and Claude/model profile UI; run-tests.mjs pins cwd to extension/ before resolving production assets. */
import assert from "node:assert/strict";
import { test } from "node:test";
import * as vm from "node:vm";

import { controllerSource, read, webviewSource } from "./chatAssetsHelpers";

test("workflow discovery and distinct Save/Edit messages stay on immutable bounded routes", () => {
  const html = read("media", "webview", "chat.html");
  const view = read("src", "webview", "workflowView.ts");
  assert.match(html, /id="workflowDiscoverRoot"[^>]*aria-label="External workflow transcript root"/);
  assert.match(view, /post\(\{ type: "workflowDiscover", root \}\)/);
  assert.match(view, /post\(\{ type: "workflowSave", workflowId: id, source:/);
  assert.match(view, /post\(\{ type: "workflowEdit", workflowId: id, source:/);
  assert.doesNotMatch(view, /const actions:[^\n]*\[[^\]]*"save"/);
});

test("workflow DOM renders every inert route diagnostic and only exact owned actions are callable", () => {
  class FakeElement {
    readonly children: FakeElement[] = [];
    readonly dataset: Record<string, string> = {};
    readonly listeners = new Map<string, () => void>();
    className = "";
    textContent = "";
    title = "";
    type = "";
    value = "";
    hidden = false;
    disabled = false;
    open = false;

    append(...nodes: FakeElement[]): void { this.children.push(...nodes); }
    replaceChildren(...nodes: FakeElement[]): void { this.children.splice(0, this.children.length, ...nodes); }
    addEventListener(type: string, listener: () => void): void { this.listeners.set(type, listener); }
    dispatch(type: string): void { this.listeners.get(type)?.(); }
    click(): void { if (!this.disabled) this.dispatch("click"); }
  }

  const document = { createElement: () => new FakeElement() };
  const compiled = read("out", "webview", "workflowView.js");
  const source = compiled.replace(/^export /gm, "").concat("\nglobalThis.workflowViewForTest = { bindWorkflowView, renderWorkflowView };\n");
  const sandbox: Record<string, unknown> = { document };
  vm.runInNewContext(source, sandbox, { filename: "out/webview/workflowView.js" });
  const view = sandbox.workflowViewForTest as {
    bindWorkflowView(elements: unknown, post: (message: unknown) => void): void;
    renderWorkflowView(snapshot: unknown, elements: unknown, post: (message: unknown) => void): void;
  };
  const elements = {
    screen: new FakeElement(), list: new FakeElement(), status: new FakeElement(), detail: new FakeElement(), detailTitle: new FakeElement(),
    detailMeta: new FakeElement(), detailDescription: new FakeElement(), controls: new FakeElement(), refresh: new FakeElement(), discover: new FakeElement(),
    discoverRoot: new FakeElement(), editSource: new FakeElement(), editReason: new FakeElement(), revise: new FakeElement(),
  };
  const posts: unknown[] = [];
  view.bindWorkflowView(elements, (message) => posts.push(message));
  const routeNames = ["launch", "status", "stop", "pause", "resume", "restart", "save", "rerun", "edit", "external_discovery", "private_transcript_scan"];
  const routes = Object.fromEntries(routeNames.map((route) => [route, { available: false, authority: "none", code: `DENIED_${route.toUpperCase()}`, reason: `hostile <img onerror=${route}>` }]));
  routes.save = { available: true, authority: "kaizen_revision", code: "", reason: "save proof" };
  routes.edit = { available: true, authority: "kaizen_revision", code: "", reason: "edit proof" };
  routes.resume = { available: false, authority: "model_mediated_workflow", code: "DENIED_WORKFLOW_RESUME_MODEL_MEDIATION_REQUIRED", reason: "prove <script>resume</script>" };
  routes.pause = { available: false, authority: "none", code: "DENIED_WORKFLOW_PAUSE_UNSUPPORTED", reason: "Stop is not pause" };
  const external = {
    id: "external-1", title: "<img onerror=title>", description: "<script>description</script>", state: "running", source: "external", authority: "observational",
    freshness: "historical", controlConfidence: "none", controls: { stop: true }, sequenceNo: 1,
  };
  const snapshot = { workflows: { available: true, refreshing: false, routes, items: [external], selected: external } };
  view.renderWorkflowView(snapshot, elements, (message) => posts.push(message));
  for (const route of routeNames) assert.match(elements.status.textContent, new RegExp(`${route} \\{ available=`));
  assert.match(elements.status.textContent, /authority=model_mediated_workflow; code=DENIED_WORKFLOW_RESUME_MODEL_MEDIATION_REQUIRED; reason=prove <script>resume<\/script>/);
  assert.equal(elements.detailTitle.textContent, "<img onerror=title>");
  assert.equal(elements.detailDescription.textContent, "<script>description</script>");
  assert.match(elements.detailMeta.textContent, /source external.*authority observational.*freshness historical.*confidence none/);
  assert.deepEqual(elements.controls.children.map((child) => child.textContent), ["Read-only observation; control authority is unavailable."]);

  const runningOwned = { ...external, id: "owned-1", title: "owned", description: "owned", source: "kaizen", authority: "owned", freshness: "current", controlConfidence: "owning_query", controls: {} };
  view.renderWorkflowView({ workflows: { ...snapshot.workflows, items: [runningOwned], selected: runningOwned } }, elements, (message) => posts.push(message));
  assert.deepEqual(elements.controls.children.map((child) => child.textContent), []);
  const owned = { ...runningOwned, state: "killed", providerRunId: "wf_owned-run" };
  view.renderWorkflowView({ workflows: { ...snapshot.workflows, items: [owned], selected: owned } }, elements, (message) => posts.push(message));
  assert.deepEqual(elements.controls.children.map((child) => child.textContent), ["Resume"]);
  elements.controls.children[0].click();
  assert.deepEqual(JSON.parse(JSON.stringify(posts.at(-1))), { type: "workflowControl", workflowId: "owned-1", action: "resume" });
  elements.editSource.value = "steps: []";
  elements.editReason.value = "Saved";
  elements.editSource.dispatch("input");
  elements.revise.click();
  assert.deepEqual(JSON.parse(JSON.stringify(posts.at(-1))), { type: "workflowSave", workflowId: "owned-1", source: "steps: []", reason: "Saved" });

  const edited = { ...owned, revisionId: "revision-1" };
  view.renderWorkflowView({ workflows: { ...snapshot.workflows, items: [edited], selected: edited } }, elements, (message) => posts.push(message));
  elements.editSource.value = "steps: [edited]";
  elements.editReason.value = "Edited";
  elements.editSource.dispatch("input");
  elements.revise.click();
  assert.deepEqual(JSON.parse(JSON.stringify(posts.at(-1))), { type: "workflowEdit", workflowId: "owned-1", source: "steps: [edited]", reason: "Edited" });

  routes.rerun = { available: false, authority: "model_mediated_workflow", code: "DENIED_WORKFLOW_RERUN_MODEL_MEDIATION_REQUIRED", reason: "prove rerun" };
  const unavailableControl = "Read-only observation; control authority is unavailable.";
  const assertInert = (record: Record<string, unknown>, expectedControls: string[], label: string): void => {
    const postCount = posts.length;
    view.renderWorkflowView({ workflows: { ...snapshot.workflows, items: [record], selected: record } }, elements, (message) => posts.push(message));
    assert.deepEqual(elements.controls.children.map((child) => child.textContent), expectedControls, `${label} rendered unexpected controls`);
    assert.deepEqual(elements.controls.children.filter((child) => child.type === "button"), [], `${label} exposed a callable control`);
    assert.equal(elements.editSource.disabled, true, `${label} enabled revision source`);
    assert.equal(elements.editReason.disabled, true, `${label} enabled revision reason`);
    assert.equal(elements.revise.disabled, true, `${label} enabled revision submission`);
    elements.editSource.value = "steps: [forbidden]";
    elements.editReason.value = "forbidden";
    elements.editSource.dispatch("input");
    elements.editReason.dispatch("input");
    elements.controls.children.forEach((child) => child.click());
    elements.revise.click();
    assert.equal(posts.length, postCount, `${label} posted an unavailable action`);
  };

  assertInert({ ...runningOwned, id: "owned-resume-missing-run", state: "killed" }, [], "Resume without provider run");
  assertInert({ ...runningOwned, id: "owned-rerun-missing-run", state: "completed" }, [], "Rerun without provider run");
  const missingConfidence = { ...owned, id: "owned-missing-confidence" };
  Reflect.deleteProperty(missingConfidence, "controlConfidence");
  assertInert(missingConfidence, [unavailableControl], "Missing control confidence");
  assertInert({ ...owned, id: "owned-none-confidence", controlConfidence: "none" }, [unavailableControl], "None control confidence");
  assertInert({ ...owned, id: "owned-garbage-confidence", controlConfidence: "garbage" }, [unavailableControl], "Garbage control confidence");
  assertInert({ ...owned, id: "owned-control-lost", state: "control_lost" }, [unavailableControl], "Control-lost terminal row");
});

test("Claude workload and authentication UI is dynamic, bounded, immutable, and credential-free", () => {
  const html = read("media", "webview", "chat.html");
  const main = webviewSource();
  const catalog = read("src", "capabilityCatalog.ts");
  const profileControls = read("src", "webview", "profileControls.ts");
  assert.match(html, /id="maxTurns"[^>]*type="number"/);
  assert.match(main, /const bounds = target\?\.capability\?\.id === "claude" \? target\.capability\.maxTurns : undefined/);
  assert.match(main, /maxTurns\.min = String\(bounds\.min\)/);
  assert.match(main, /maxTurns\.max = String\(bounds\.max\)/);
  assert.match(main, /for \(const select of \[provider, model, effort, permission, auth\]\) select\.disabled = false/);
  assert.match(main, /if \(!current \|\| current\.selectorsLocked\) return/);
  assert.match(catalog, /\(target\?\.models \?\? capability\.models\)\.find\(\(model\) => model\.id === profile\.model\)/);
  assert.match(catalog, /profile\.reasoning_effort !== undefined && !efforts\.includes/);
  assert.match(profileControls, /const effortUsable/);
  assert.match(catalog, /profile\.auth_mode !== "subscription"/);
  assert.match(controllerSource(), /this\.active !== null \|\| this\.pendingPrompt/);
  assert.doesNotMatch(html, /password|token|credential path|api key/i);
});

test("Model UI rejects stale ids and never substitutes the first catalog item", () => {
  const main = webviewSource();
  const profileRenderer = read("src", "webview", "profileRenderer.ts");
  const profileControls = read("src", "webview", "profileControls.ts");
  const controller = controllerSource();
  assert.match(profileControls, /\.find\(\(entry\) => entry\.id === modelId\)/);
  assert.match(profileRenderer, /const models = providerModels\(target\)/);
  assert.match(profileRenderer, /const advertised = models\.some\(\(entry\) => entry\.id === selected\)/);
  assert.match(profileRenderer, /\{ value: "", label: modelPlaceholder\(target\) \}/);
  assert.doesNotMatch(main, /model\.disabled\s*=/);
  // Model options are never disabled (stale ids stay selectable); only the Permission placeholder pair
  // may carry an inert full-sentence option (UIX-010).
  const replaceModelsSource = /function replaceModels[\s\S]*?\n\}/.exec(profileRenderer)?.[0] ?? "";
  assert.ok(replaceModelsSource, "missing replaceModels");
  assert.doesNotMatch(replaceModelsSource, /disabled: true/, "model options are never disabled");
  assert.doesNotMatch(controller, /capability\.models\[0\]/);
  assert.match(controller, /DENIED_MODEL_UNAVAILABLE/);
});
