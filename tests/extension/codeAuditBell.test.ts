/** Focused Q11 Bell grouping, exact-count, and filter-opening behavior. */

import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import vm from "node:vm";

class FakeElement {
  type = "";
  className = "";
  textContent = "";
  title = "";
  readonly dataset: Record<string, string> = {};
  readonly attributes: Record<string, string> = {};
  children: FakeElement[] = [];
  private readonly listeners = new Map<string, () => void>();

  setAttribute(name: string, value: string): void { this.attributes[name] = value; }
  replaceChildren(...children: FakeElement[]): void { this.children = children; }
  addEventListener(type: string, listener: () => void): void { this.listeners.set(type, listener); }
  click(): void { this.listeners.get("click")?.(); }
}

test("each Q11 Bell row shows one localized check label and exact count and opens that filter", () => {
  const compiledPath = path.join(
    process.cwd(),
    "out",
    "webview",
    "codeAuditWarningRenderer.js",
  );
  const compiled = fs.readFileSync(compiledPath, "utf-8")
    .replace(/^export /gm, "")
    + "\nglobalThis.renderCodeAuditWarningsForTest = renderCodeAuditWarnings;\n";
  const sandbox = {
    document: { createElement: () => new FakeElement() },
    globalThis: {} as Record<string, unknown>,
  };
  sandbox.globalThis = sandbox as unknown as Record<string, unknown>;
  vm.runInNewContext(compiled, sandbox, { filename: compiledPath });
  const render = (sandbox as unknown as {
    renderCodeAuditWarningsForTest: (
      container: FakeElement,
      status: unknown,
      post: (message: unknown) => void,
      text: {
        warningAria(label: string, count: number): string;
        warningTitle(label: string): string;
      },
    ) => void;
  }).renderCodeAuditWarningsForTest;
  const container = new FakeElement();
  const messages: unknown[] = [];
  render(container, {
    available: true,
    rows: [{
      findingType: "module-independence",
      label: "Module independence",
      count: 17,
    }],
    checkedAt: "2026-07-29T00:00:00Z",
  }, (message) => messages.push(message), {
    warningAria: (label, count) => `${label}, ${count}. Open Code Audit.`,
    warningTitle: (label) => `Open Code Audit filtered to ${label}`,
  });
  assert.equal(container.children.length, 1);
  const row = container.children[0]!;
  assert.equal(row.children[0]?.textContent, "Module independence");
  assert.equal(row.children[1]?.textContent, "17");
  assert.equal(row.attributes["role"], "listitem");
  assert.equal(row.attributes["aria-label"], "Module independence, 17. Open Code Audit.");
  assert.equal(row.title, "Open Code Audit filtered to Module independence");
  row.click();
  assert.equal(JSON.stringify(messages), JSON.stringify([{
    type: "openCodeAudit",
    findingType: "module-independence",
  }]));
});

test("the Code Audit editor keeps one panel, bounded pages, active-only polling, and exact source lines", () => {
  const source = fs.readFileSync(
    path.join(process.cwd(), "src", "codeAuditPanel.ts"),
    "utf-8",
  );
  assert.match(source, /if \(this\.panel\) \{[\s\S]*this\.panel\.reveal/);
  assert.match(source, /const PAGE_SIZE = 100/);
  assert.match(source, /if \(snapshot\.status\.activeRun\) this\.schedulePoll\(\)/);
  assert.match(source, /else this\.stopPoll\(\)/);
  assert.match(source, /new vscode\.Position\(line - 1, 0\)/);
  assert.match(source, /status\.lastComplete\?\.runId[\s\S]*page\.lastComplete\?\.runId/);
});

test("Code Audit panel and Bell route user-facing accessibility text through localization maps", () => {
  const panelSource = fs.readFileSync(
    path.join(process.cwd(), "src", "webview", "codeAuditPanel.ts"),
    "utf-8",
  );
  const htmlSource = fs.readFileSync(
    path.join(process.cwd(), "src", "codeAuditHtml.ts"),
    "utf-8",
  );
  const bellSource = fs.readFileSync(
    path.join(process.cwd(), "src", "webview", "codeAuditWarningRenderer.ts"),
    "utf-8",
  );
  assert.match(panelSource, /uiText\.codeAudit\.allTypes/);
  assert.match(panelSource, /uiText\.codeAudit\.allSeverities/);
  assert.match(panelSource, /uiText\.codeAudit\.openSource/);
  assert.match(htmlSource, /UI_TEXT\.codeAudit\.filtersLabel/);
  assert.match(bellSource, /text\.warningAria/);
  assert.doesNotMatch(panelSource, /"All finding types"|"All severities"/);
});
