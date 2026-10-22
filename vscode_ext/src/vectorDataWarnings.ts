/** Deterministic, model-free vector status reader for the Agent Kaizen Bell. */

import { kaizenRead } from "./kaizenCli";
import type { VectorDataWarningView } from "./webviewProtocol";

export type VectorDataWarningReader = (workspaceRoot: string) => Promise<VectorDataWarningView[]>;

/**
 * This reader's own closed vocabulary: the operational conditions the vector status read emits.
 *
 * `vector-integrity-degraded` is deliberately ABSENT, because that fact belongs to the partitioned integrity
 * report and travels on `vectorPlane.ts`, so the vector status read stays responsible only for what it reads.
 * `vector-inventory-stale` IS here because the vector status read really emits it
 * (`code_vectors/status.py`), and every code this reader rejects costs the whole batch: the throw in
 * `normalizeWarning` is caught for the entire response, replacing every genuine warning with one
 * `vector-status-unavailable` row.
 *
 * `vector-status-stale` is the status read's report about its own evidence: since the read
 * answers from the control projection rather than the corpus funnel, because a status read may
 * neither start a stopped funnel nor prolong a running one, a corpus nobody has observed and the
 * conditions an earlier observation counted, both reach the Bell on that one code. It is distinct
 * from `vector-status-unavailable`, which this reader mints for itself when the read does not
 * answer at all and which the engine therefore never sends.
 */
const CODES = new Set<VectorDataWarningView["code"]>([
  "vector-capacity-approval-required",
  "vector-capacity-insufficient",
  "vector-build-interrupted",
  "vector-profile-failed",
  "vector-coverage-incomplete",
  "vector-cleanup-pending",
  "vector-inventory-stale",
  "vector-maintenance-pending",
  "vector-funnel-unavailable",
  "vector-status-stale",
]);
const STATES = new Set<VectorDataWarningView["state"]>(["warning", "blocked"]);
const SCOPES = new Set<VectorDataWarningView["scope"]>(["repository", "file", "line"]);

/** Build one bounded reader over the short-lived vector status read; it never loads either model. */
export function createVectorDataWarningReader(
  repoRoot: string,
  python: () => string,
): VectorDataWarningReader {
  return async () => {
    try {
      const response = await kaizenRead(repoRoot, python(), ["manage", "vector", "search"], 30_000);
      return normalizeVectorDataWarnings(response);
    } catch {
      return [unavailableWarning()];
    }
  };
}

/** Validate and rename the snake-case vector status projection before it reaches renderer state. */
export function normalizeVectorDataWarnings(response: Record<string, unknown>): VectorDataWarningView[] {
  if (response.status !== "OK" || !Array.isArray(response.vector_data_warnings)) {
    return [unavailableWarning()];
  }
  try {
    return response.vector_data_warnings.slice(0, 16).map(normalizeWarning);
  } catch {
    return [unavailableWarning()];
  }
}

function normalizeWarning(value: unknown): VectorDataWarningView {
  if (!record(value)) throw new Error("invalid warning");
  const code = value.code;
  const state = value.state;
  const scope = value.scope;
  const checkedAt = value.checked_at;
  if (
    typeof code !== "string" || !CODES.has(code as VectorDataWarningView["code"])
    || typeof state !== "string" || !STATES.has(state as VectorDataWarningView["state"])
    || typeof scope !== "string" || !SCOPES.has(scope as VectorDataWarningView["scope"])
    || typeof checkedAt !== "string" || !checkedAt
  ) {
    throw new Error("invalid warning identity");
  }
  const result: VectorDataWarningView = {
    code: code as VectorDataWarningView["code"],
    state: state as VectorDataWarningView["state"],
    scope: scope as VectorDataWarningView["scope"],
    checkedAt,
  };
  optionalString(value, "profile_id", result, "profileId");
  optionalString(value, "lease_expires_at", result, "leaseExpiresAt");
  // The vector status read names the subject of a condition it emits, such as the revision pair behind a
  // maintenance lag. Dropping it here would render the row without the fact that makes it useful.
  optionalString(value, "subject", result, "subject");
  optionalNumber(value, "expected_vector_count", result, "expectedVectorCount", false);
  optionalNumber(value, "committed_vector_count", result, "committedVectorCount", false);
  optionalNumber(value, "required_free_bytes", result, "requiredFreeBytes", false);
  optionalNumber(value, "available_free_bytes", result, "availableFreeBytes", false);
  optionalNumber(value, "projected_remaining_bytes", result, "projectedRemainingBytes", true);
  return result;
}

function optionalString(
  source: Record<string, unknown>,
  sourceKey: string,
  target: VectorDataWarningView,
  targetKey: "profileId" | "leaseExpiresAt" | "subject",
): void {
  const value = source[sourceKey];
  if (value === undefined || value === null) return;
  if (typeof value !== "string") throw new Error(`invalid ${sourceKey}`);
  target[targetKey] = value;
}

function optionalNumber(
  source: Record<string, unknown>,
  sourceKey: string,
  target: VectorDataWarningView,
  targetKey:
    | "expectedVectorCount"
    | "committedVectorCount"
    | "requiredFreeBytes"
    | "availableFreeBytes"
    | "projectedRemainingBytes",
  signed: boolean,
): void {
  const value = source[sourceKey];
  if (value === undefined || value === null) return;
  if (typeof value !== "number" || !Number.isSafeInteger(value) || (!signed && value < 0)) {
    throw new Error(`invalid ${sourceKey}`);
  }
  target[targetKey] = value;
}

function unavailableWarning(): VectorDataWarningView {
  return {
    code: "vector-status-unavailable",
    state: "warning",
    scope: "repository",
    checkedAt: new Date().toISOString(),
  };
}

function record(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}
