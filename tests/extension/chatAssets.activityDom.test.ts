/** Chat-asset contract tests: process cards, provider activity, and approval DOM; run-tests.mjs pins cwd to extension/ before resolving production assets. */
import assert from "node:assert/strict";
import { test } from "node:test";
import * as vm from "node:vm";

import { read, sandboxableMain } from "./chatAssetsHelpers";

test("process-card DOM reports only attested truncation truth", () => {
  /** Minimal DOM element surface used by vm-sandboxed renderToolCard assertions. */
  class FakeElement {
    readonly children: FakeElement[] = [];
    readonly dataset: Record<string, string> = {};
    className = "";
    textContent = "";
    value = "";
    hidden = false;
    disabled = false;
    open = false;
    scrollHeight = 0;
    scrollTop = 0;
    clientHeight = 0;

    append(...nodes: FakeElement[]): void { this.children.push(...nodes); }
    replaceChildren(...nodes: FakeElement[]): void { this.children.splice(0, this.children.length, ...nodes); }
    addEventListener(): void {}
    setAttribute(): void {}
    removeAttribute(): void {}
    remove(): void {}
    focus(): void {}
    querySelector(): null { return null; }
    closest(): null { return null; }
  }

  const elements = new Map<string, FakeElement>();
  const document = {
    activeElement: null,
    createElement: () => new FakeElement(),
    getElementById: (id: string) => {
      let element = elements.get(id);
      if (!element) {
        element = new FakeElement();
        elements.set(id, element);
      }
      return element;
    },
  };
  const compiledMain = read("out", "webview", "main.js");
  const source = sandboxableMain(compiledMain)
    .concat("\nglobalThis.renderToolCardForTest = renderToolCard;\n");
  const sandbox: Record<string, unknown> = {
    acquireVsCodeApi: () => ({ postMessage: () => undefined, setState: () => undefined }),
    clearTimeout,
    document,
    queueMicrotask,
    setTimeout,
    window: { addEventListener: () => undefined, clearTimeout, queueMicrotask, setInterval: () => 0, setTimeout },
    navigator: { clipboard: { writeText: () => Promise.resolve() } },
  };
  vm.runInNewContext(source, sandbox, { filename: "out/webview/main.js" });
  const renderToolCard = sandbox.renderToolCardForTest as (node: FakeElement, card: unknown) => void;

  const truncationLabel = (status: string, truncated?: boolean): string => {
    const node = new FakeElement();
    renderToolCard(node, {
      tool: "kaizen_run_process",
      status,
      summary: "process",
      process: {
        executable: "tool.exe",
        argv: [],
        cwd: ".",
        timeoutMs: 1000,
        decision: "pending",
        effectsUnknown: true,
        ...(truncated === undefined ? {} : { truncated }),
      },
    });
    const grid = node.children.find((child) => child.className === "process-grid");
    assert.ok(grid, "process grid was not rendered");
    const labelIndex = grid.children.findIndex((child) => child.textContent === "Truncated");
    assert.ok(labelIndex >= 0, "Truncated row was not rendered");
    return grid.children.find((child, index) => index > labelIndex && child.className === "process-value")?.textContent ?? "";
  };

  const badgeLabel = (status: string, code?: string): string => {
    const node = new FakeElement();
    renderToolCard(node, { tool: "kaizen_run_process", status, summary: "process", ...(code ? { code } : {}) });
    const head = node.children.find((child) => child.className === "card-head");
    return head?.children.find((child) => child.className === "card-badge")?.textContent ?? "";
  };

  assert.equal(truncationLabel("running"), "pending");
  assert.equal(truncationLabel("error"), "unknown");
  assert.equal(truncationLabel("ok", true), "yes");
  assert.equal(truncationLabel("ok", false), "no");
  assert.equal(badgeLabel("blocked", "DENIED_TOOL_INPUT_INVALID"), "invalid tool request");
  assert.equal(badgeLabel("blocked", "MODE_CEILING:exec"), "blocked by Plan mode");
  assert.equal(badgeLabel("blocked", "DENIED_PATH"), "denied");
  assert.equal(badgeLabel("error", "DENIED_TOOL_INPUT_INVALID"), "error");
});

test("provider activity DOM expands every visible revision without claiming hidden reasoning", () => {
  class FakeElement {
    readonly children: FakeElement[] = [];
    readonly dataset: Record<string, string> = {};
    readonly attributes: Record<string, string> = {};
    className = "";
    textContent = "";
    value = "";
    hidden = false;
    disabled = false;
    open = false;
    scrollHeight = 0;
    scrollTop = 0;
    clientHeight = 0;

    append(...nodes: FakeElement[]): void { this.children.push(...nodes); }
    replaceChildren(...nodes: FakeElement[]): void { this.children.splice(0, this.children.length, ...nodes); }
    addEventListener(): void {}
    setAttribute(name: string, value: string): void { this.attributes[name] = value; }
    removeAttribute(): void {}
    remove(): void {}
    focus(): void {}
    querySelector(): null { return null; }
    closest(): null { return null; }
  }
  const elements = new Map<string, FakeElement>();
  const document = {
    activeElement: null,
    createElement: () => new FakeElement(),
    getElementById: (id: string) => {
      const element = elements.get(id) ?? new FakeElement();
      elements.set(id, element);
      return element;
    },
  };
  const compiledMain = read("out", "webview", "main.js");
  const source = sandboxableMain(compiledMain).concat("\nglobalThis.renderProviderActivityCardForTest = renderProviderActivityCard;\n");
  const sandbox: Record<string, unknown> = {
    acquireVsCodeApi: () => ({ postMessage: () => undefined, setState: () => undefined }),
    clearTimeout,
    document,
    queueMicrotask,
    setTimeout,
    window: { addEventListener: () => undefined, clearTimeout, queueMicrotask, setInterval: () => 0, setTimeout },
    navigator: { clipboard: { writeText: () => Promise.resolve() } },
  };
  vm.runInNewContext(source, sandbox, { filename: "out/webview/main.js" });
  const renderProviderActivityCard = sandbox.renderProviderActivityCardForTest as (node: FakeElement, activity: unknown) => void;
  const node = new FakeElement();
  renderProviderActivityCard(node, {
    timelineKey: "run:1",
    agentRunId: "run",
    sequenceNo: 1,
    groupId: "turn",
    providerId: "codex",
    transportId: "codex-vscode",
    partial: true,
    revisions: [
      { key: "run:0", sequenceNo: 0, providerIoId: "pio-0", captureKind: "user_prompt", visibility: "displayed_to_user", providerId: "codex", transportId: "codex-vscode", text: "Check this", partial: false },
      { key: "run:1", sequenceNo: 1, providerIoId: "pio-1", captureKind: "visible_reasoning_summary", visibility: "displayed_to_user", providerId: "codex", transportId: "codex-vscode", text: "Checking files", sourceTimestamp: "2026-07-22T18:24:01Z", partial: false },
      { key: "run:2", sequenceNo: 2, providerIoId: "pio-2", captureKind: "action_result", visibility: "displayed_to_user", providerId: "codex", transportId: "codex-vscode", text: "Read complete", partial: false },
      { key: "run:2a", sequenceNo: 3, providerIoId: "pio-2a", captureKind: "assistant_message", visibility: "displayed_to_user", providerId: "codex", transportId: "codex-vscode", text: "Draft answer", partial: false },
      { key: "run:2b", sequenceNo: 4, providerIoId: "pio-2b", captureKind: "assistant_final", visibility: "displayed_to_user", providerId: "codex", transportId: "codex-vscode", text: "Final answer", partial: false },
      { key: "run:3", sequenceNo: 5, providerIoId: "pio-3", captureKind: "gap", visibility: "capture_gap", providerId: "codex", transportId: "codex-vscode", text: "Provider-visible content may be missing", partial: true },
    ],
  });
  assert.equal(node.className, "timeline-item provider-activity-card");
  assert.equal(node.dataset.partial, "true");
  const details = node.children[0];
  const summary = details?.children[0];
  const revisions = details?.children[1];
  assert.match(summary?.textContent ?? "", /6 events.*Capture gap — provider-visible content may be missing.*Partial capture/);
  assert.match(summary?.attributes["aria-label"] ?? "", /provider-visible lifecycle event/i);
  assert.equal(revisions?.children.length, 6);
  assert.deepEqual(revisions?.children.map((item) => item.children[0]?.children[0]?.textContent), [
    "User prompt",
    "Provider-displayed reasoning summary",
    "Action result",
    "Assistant message",
    "Assistant final response",
    "Capture gap — provider-visible content may be missing",
  ]);
  assert.doesNotMatch(node.children.map((child) => child.textContent).join(" "), /hidden reasoning|chain-of-thought/i);
});

test("free-text approval DOM posts exact textarea answers only after local validity succeeds", () => {
  class FakeElement {
    readonly children: FakeElement[] = [];
    readonly dataset: Record<string, string> = {};
    readonly listeners = new Map<string, () => void>();
    className = "";
    textContent = "";
    value = "";
    hidden = false;
    disabled = false;
    open = false;
    scrollHeight = 0;
    scrollTop = 0;
    clientHeight = 0;
    validityMessage = "";
    validityReports = 0;

    append(...nodes: FakeElement[]): void { this.children.push(...nodes); }
    replaceChildren(...nodes: FakeElement[]): void { this.children.splice(0, this.children.length, ...nodes); }
    addEventListener(type: string, listener: () => void): void { this.listeners.set(type, listener); }
    click(): void { this.listeners.get("click")?.(); }
    setCustomValidity(message: string): void { this.validityMessage = message; }
    reportValidity(): boolean { this.validityReports += 1; return !this.validityMessage; }
    setAttribute(): void {}
    removeAttribute(): void {}
    remove(): void {}
    focus(): void {}
    querySelector(): null { return null; }
    closest(): null { return null; }
  }

  const elements = new Map<string, FakeElement>();
  const document = {
    activeElement: null,
    createElement: () => new FakeElement(),
    getElementById: (id: string) => {
      let element = elements.get(id);
      if (!element) {
        element = new FakeElement();
        elements.set(id, element);
      }
      return element;
    },
  };
  const posted: unknown[] = [];
  const compiledMain = read("out", "webview", "main.js");
  const source = sandboxableMain(compiledMain)
    .concat("\nglobalThis.renderApprovalCardForTest = renderApprovalCard;\n");
  const sandbox: Record<string, unknown> = {
    acquireVsCodeApi: () => ({ postMessage: (message: unknown) => posted.push(message), setState: () => undefined }),
    clearTimeout,
    document,
    queueMicrotask,
    setTimeout,
    window: { addEventListener: () => undefined, clearTimeout, queueMicrotask, setInterval: () => 0, setTimeout },
    navigator: { clipboard: { writeText: () => Promise.resolve() } },
  };
  vm.runInNewContext(source, sandbox, { filename: "out/webview/main.js" });
  posted.length = 0;
  const renderApprovalCard = sandbox.renderApprovalCardForTest as (node: FakeElement, approval: unknown) => void;
  const descendants = (node: FakeElement): FakeElement[] => [node, ...node.children.flatMap(descendants)];
  const approval = {
    timelineKey: "run:1",
    agentRunId: "run",
    sequenceNo: 1,
    correlationId: "input-1",
    summary: "Answer required",
    status: "pending",
    displayOnly: false,
    pending: false,
    questions: [{ id: "reason", header: "Decision", question: "Why continue?", options: [] }],
  };
  const node = new FakeElement();
  renderApprovalCard(node, approval);
  const answer = descendants(node).find((element) => element.className === "approval-answer");
  const approve = descendants(node).find((element) => element.className === "approve-button");
  assert.ok(answer);
  assert.ok(approve);

  answer.value = "   ";
  approve.click();
  assert.equal(posted.length, 0);
  assert.equal(answer.validityReports, 1);
  assert.match(answer.validityMessage, /explicit answer/i);

  answer.value = "  exact answer  ";
  approve.click();
  assert.deepEqual(JSON.parse(JSON.stringify(posted)), [{
    type: "approve",
    correlationId: "input-1",
    agentRunId: "run",
    answers: { reason: "  exact answer  " },
  }]);
});
