/** Model-free Q11 status and last-complete findings readers. */

import { kaizenRead } from "./kaizenCli";
import { UI_TEXT } from "./uiText";
import type {
  CodeAuditFindingType,
  CodeAuditFindingView,
  CodeAuditFindingsPageView,
  CodeAuditStatusView,
} from "./webviewProtocol";

export type CodeAuditStatusReader = (workspaceRoot: string) => Promise<CodeAuditStatusView>;

export const CODE_AUDIT_FINDING_TYPES: readonly CodeAuditFindingType[] = [
  "code-line-count",
  "comment-docstring-line-count",
  "line-character-count",
  "whole-file-token-count",
  "file-name-length",
  "directory-name-length",
  "repository-path-length",
  "repository-path-depth",
  "positional-name",
  "module-independence",
  "filename-purpose",
  "directory-purpose",
  "reviewer-unconfigured",
  "reviewer-unavailable",
];

const FINDING_TYPE_SET = new Set<CodeAuditFindingType>(CODE_AUDIT_FINDING_TYPES);

/** Build one bounded status reader; Q11 status starts no audit, reviewer, model, or vector process. */
export function createCodeAuditStatusReader(
  repoRoot: string,
  python: () => string,
): CodeAuditStatusReader {
  return async (workspaceRoot) => normalizeCodeAuditStatus(await kaizenRead(
    repoRoot,
    python(),
    ["Q11", "--action", "status", "--workspace-root", workspaceRoot],
    30_000,
  ));
}

/** Validate Q11 status and project only last-complete counts into stable localized rows. */
export function normalizeCodeAuditStatus(
  response: Record<string, unknown>,
  checkedAt = new Date().toISOString(),
): CodeAuditStatusView {
  if (response.status !== "OK" || response.operation !== "Q11" || !record(response.finding_counts)) {
    throw new Error("invalid Q11 status response");
  }
  const findingCounts = response.finding_counts;
  for (const [findingType, count] of Object.entries(findingCounts)) {
    if (!isFindingType(findingType) || !whole(count)) throw new Error("invalid Q11 finding count");
  }
  return {
    available: true,
    rows: CODE_AUDIT_FINDING_TYPES.flatMap((findingType) => {
      const count = findingCounts[findingType];
      return typeof count === "number" && count > 0
        ? [{ findingType, label: UI_TEXT.codeAudit.findingTypes[findingType], count }]
        : [];
    }),
    ...(response.active_run === null ? {} : { activeRun: activeRun(response.active_run) }),
    ...(response.last_complete === null ? {} : { lastComplete: lastComplete(response.last_complete) }),
    checkedAt,
  };
}

export function unavailableCodeAuditStatus(checkedAt = new Date().toISOString()): CodeAuditStatusView {
  return { available: false, rows: [], checkedAt };
}

export interface CodeAuditFindingQuery {
  findingType?: CodeAuditFindingType;
  severity?: "MUST" | "SHOULD";
  path?: string;
  limit: number;
  offset: number;
}

/** Read one bounded page from Q11's last-complete pointer. */
export async function readCodeAuditFindings(
  repoRoot: string,
  python: string,
  workspaceRoot: string,
  query: CodeAuditFindingQuery,
): Promise<CodeAuditFindingsPageView> {
  const args = [
    "Q11",
    "--action",
    "findings",
    "--workspace-root",
    workspaceRoot,
    "--limit",
    String(query.limit),
    "--offset",
    String(query.offset),
  ];
  if (query.findingType) args.push("--finding-type", query.findingType);
  if (query.severity) args.push("--severity", query.severity);
  if (query.path) args.push("--path", query.path);
  return normalizeCodeAuditFindings(await kaizenRead(repoRoot, python, args, 30_000));
}

export function normalizeCodeAuditFindings(response: Record<string, unknown>): CodeAuditFindingsPageView {
  if (
    response.status !== "OK"
    || response.operation !== "Q11"
    || !Array.isArray(response.findings)
    || !whole(response.limit)
    || !whole(response.offset)
    || !whole(response.total)
  ) {
    throw new Error("invalid Q11 findings response");
  }
  return {
    findings: response.findings.map(finding),
    limit: response.limit,
    offset: response.offset,
    total: response.total,
    ...(response.last_complete === null ? {} : { lastComplete: lastComplete(response.last_complete) }),
  };
}

function finding(value: unknown): CodeAuditFindingView {
  if (!record(value)) throw new Error("invalid Q11 finding");
  const findingType = value.finding_type;
  const severity = value.severity;
  const line = value.line;
  if (
    typeof value.finding_id !== "string"
    || !isFindingType(findingType)
    || typeof value.arc_id !== "string"
    || (severity !== "MUST" && severity !== "SHOULD")
    || typeof value.path !== "string"
    || (line !== null && (!whole(line) || line < 1))
    || typeof value.message !== "string"
    || typeof value.timestamp !== "string"
  ) {
    throw new Error("invalid Q11 finding row");
  }
  return {
    findingId: value.finding_id,
    findingType,
    label: UI_TEXT.codeAudit.findingTypes[findingType],
    arcId: value.arc_id,
    severity,
    path: value.path,
    ...(typeof line === "number" ? { line } : {}),
    observed: value.observed,
    limit: value.limit,
    message: value.message,
    timestamp: value.timestamp,
  };
}

function activeRun(value: unknown): NonNullable<CodeAuditStatusView["activeRun"]> {
  if (
    !record(value)
    || typeof value.run_id !== "string"
    || typeof value.state !== "string"
    || !whole(value.files_total)
    || !whole(value.files_checked)
    || typeof value.started_at !== "string"
    || typeof value.heartbeat_at !== "string"
    || typeof value.stale !== "boolean"
  ) {
    throw new Error("invalid Q11 active run");
  }
  return {
    runId: value.run_id,
    state: value.state,
    filesTotal: value.files_total,
    filesChecked: value.files_checked,
    startedAt: value.started_at,
    heartbeatAt: value.heartbeat_at,
    stale: value.stale,
  };
}

function lastComplete(value: unknown): NonNullable<CodeAuditStatusView["lastComplete"]> {
  if (!record(value) || typeof value.run_id !== "string" || typeof value.completed_at !== "string") {
    throw new Error("invalid Q11 last-complete identity");
  }
  if (value.finding_count !== undefined && !whole(value.finding_count)) {
    throw new Error("invalid Q11 last-complete count");
  }
  return {
    runId: value.run_id,
    completedAt: value.completed_at,
    ...(typeof value.finding_count === "number" ? { findingCount: value.finding_count } : {}),
  };
}

function isFindingType(value: unknown): value is CodeAuditFindingType {
  return typeof value === "string" && FINDING_TYPE_SET.has(value as CodeAuditFindingType);
}

function whole(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
}

function record(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}
