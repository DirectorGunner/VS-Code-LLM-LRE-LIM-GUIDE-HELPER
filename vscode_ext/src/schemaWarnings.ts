/**
 * Deterministic, model-free schema-difference reader for the Agent Kaizen Bell.
 *
 * The Bell is one surface fed by several authorities, and each rendered condition must
 * come from the authority that owns the fact. Schema truth belongs to the schema read and to the partitioned
 * integrity report, never to the vector status read, which owns the vector plane. So this is a second
 * reader over a second source, sharing the rendered view type and nothing else: its allowlist holds
 * only `schema-*` codes, and `vectorDataWarnings.ts` still holds only `vector-*` ones. Neither reader
 * can accept the other's vocabulary, which is what keeps the two authorities from blurring.
 *
 * The schema read is read-only and starts nothing (no daemon, no funnel, no model), exactly like the
 * vector status read the projection already performs.
 */

import { kaizenRead } from "./kaizenCli";
import type { VectorDataWarningView } from "./webviewProtocol";

export type SchemaWarningReader = (workspaceRoot: string) => Promise<VectorDataWarningView[]>;

/** This reader's own closed vocabulary. Disjoint from the vector status reader's by construction. */
const CODES = new Set<VectorDataWarningView["code"]>([
  "schema-unexpected-table",
  "schema-unexpected-column",
  "schema-shape-divergent",
]);
const STATES = new Set<VectorDataWarningView["state"]>(["warning", "blocked"]);
const SCOPES = new Set<VectorDataWarningView["scope"]>(["repository", "file", "line"]);
const MAX_ROWS = 16;

/** Build one bounded reader over the short-lived read-only schema status. */
export function createSchemaWarningReader(
  repoRoot: string,
  python: () => string,
): SchemaWarningReader {
  return async () => {
    const response = await kaizenRead(repoRoot, python(), ["verify", "database", "check"], 30_000);
    return normalizeSchemaWarnings(response);
  };
}

/**
 * Validate and rename the snake-case schema section before it reaches renderer state.
 *
 * An unreadable or unevaluated section yields NO rows rather than a placeholder one: the schema plane
 * has no in-band "status unavailable" code, and inventing a clean state for a catalogue nobody read
 * is the forbidden claim. The projection's failure ladder carries the read failure instead.
 */
export function normalizeSchemaWarnings(response: Record<string, unknown>): VectorDataWarningView[] {
  if (response.status !== "OK") return [];
  const section = response.schema_difference;
  if (!record(section) || section.evaluated !== true || !Array.isArray(section.conditions)) return [];
  try {
    return section.conditions.slice(0, MAX_ROWS).map(normalizeCondition);
  } catch {
    return [];
  }
}

function normalizeCondition(value: unknown): VectorDataWarningView {
  if (!record(value)) throw new Error("invalid schema condition");
  const code = value.code;
  const state = value.state;
  const scope = value.scope;
  const checkedAt = value.checked_at;
  const subject = value.subject;
  if (
    typeof code !== "string" || !CODES.has(code as VectorDataWarningView["code"])
    || typeof state !== "string" || !STATES.has(state as VectorDataWarningView["state"])
    || typeof scope !== "string" || !SCOPES.has(scope as VectorDataWarningView["scope"])
    || typeof checkedAt !== "string" || !checkedAt
  ) {
    throw new Error("invalid schema condition identity");
  }
  const result: VectorDataWarningView = {
    code: code as VectorDataWarningView["code"],
    state: state as VectorDataWarningView["state"],
    scope: scope as VectorDataWarningView["scope"],
    checkedAt,
  };
  if (subject !== undefined && subject !== null) {
    if (typeof subject !== "string") throw new Error("invalid subject");
    result.subject = subject;
  }
  return result;
}

function record(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}
