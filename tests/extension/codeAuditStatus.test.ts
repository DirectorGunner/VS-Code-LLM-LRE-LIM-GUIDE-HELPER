/** Focused Q11 status, findings, and visible-terminal contracts. */

import assert from "node:assert/strict";
import test from "node:test";
import path from "node:path";

import {
  normalizeCodeAuditFindings,
  normalizeCodeAuditStatus,
} from "../../extension/src/codeAuditStatus";
import { codeAuditTerminalOptions } from "../../extension/src/codeAuditTerminal";

test("Q11 status exposes active progress but groups only last-complete counts by stable type", () => {
  const status = normalizeCodeAuditStatus({
    status: "OK",
    operation: "Q11",
    active_run: {
      run_id: "run-active",
      state: "running",
      files_total: 20,
      files_checked: 7,
      started_at: "2026-07-29T00:00:00Z",
      heartbeat_at: "2026-07-29T00:01:00Z",
      stale: false,
    },
    last_complete: {
      run_id: "run-complete",
      completed_at: "2026-07-28T00:00:00Z",
      finding_count: 5,
    },
    finding_counts: {
      "module-independence": 3,
      "code-line-count": 2,
    },
  }, "2026-07-29T00:02:00Z");
  assert.deepEqual(status.rows, [
    { findingType: "code-line-count", label: "Code line count", count: 2 },
    { findingType: "module-independence", label: "Module independence", count: 3 },
  ]);
  assert.equal(status.activeRun?.filesChecked, 7);
  assert.equal(status.lastComplete?.runId, "run-complete");
  assert.equal(status.checkedAt, "2026-07-29T00:02:00Z");
});

test("Q11 status rejects unknown check types and malformed counts", () => {
  for (const finding_counts of [{ unknown: 1 }, { "code-line-count": -1 }]) {
    assert.throws(() => normalizeCodeAuditStatus({
      status: "OK",
      operation: "Q11",
      active_run: null,
      last_complete: null,
      finding_counts,
    }));
  }
});

test("Q11 findings normalize one bounded last-complete page without source text", () => {
  const page = normalizeCodeAuditFindings({
    status: "OK",
    operation: "Q11",
    last_complete: { run_id: "run-1", completed_at: "2026-07-29T00:00:00Z" },
    findings: [{
      finding_id: "finding-1",
      finding_type: "line-character-count",
      arc_id: "ARC-043",
      severity: "MUST",
      path: "src/main.py",
      line: 12,
      observed: 801,
      limit: 800,
      message: "line exceeds the maximum",
      timestamp: "2026-07-29T00:00:00Z",
    }],
    limit: 100,
    offset: 0,
    total: 1,
  });
  assert.equal(page.findings[0]?.label, "Line character count");
  assert.equal(page.findings[0]?.line, 12);
  assert.equal(page.lastComplete?.runId, "run-1");
  assert.equal("source" in (page.findings[0] ?? {}), false);
});

test("the Run Audit terminal executes the exact venv process and remains user-stoppable", () => {
  const options = codeAuditTerminalOptions(
    "D:\\dev\\Python\\venvs\\kaizen\\Scripts\\python.exe",
    "D:\\dev\\agent-kaizen",
    "D:\\dev\\agent-kaizen",
  );
  assert.equal(options.shellPath, "D:\\dev\\Python\\venvs\\kaizen\\Scripts\\python.exe");
  assert.deepEqual(options.shellArgs, [
    path.join("D:\\dev\\agent-kaizen", "kaizen.py"),
    "Q11",
    "--action",
    "audit",
    "--workspace-root",
    "D:\\dev\\agent-kaizen",
    "--json",
  ]);
  assert.match(options.message, /visible terminal/i);
  assert.match(options.message, /Ctrl\+C/);
});
