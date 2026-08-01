/**
 * The derived-vector plane, read from the daemon status payload (ARC-063/ARC-066, task 3.8).
 *
 * The authority for "is derived vector data trustworthy" is the partitioned integrity report, whose
 * `derived_vectors` domain block the engine publishes on its status payload — the startup-safe scan
 * boot ran, or a later operator `integrity/recheck` that replaced it. This module is the extension's
 * one reader of that block, shared by the Fleet & Engines row (ARC-055) and the Bell (UIX-063), so
 * both surfaces render the same fact from the same source rather than each deriving its own.
 *
 * It is deliberately NOT read from `Q12 --action status`: that action opens the corpus shard, and the
 * shard's first request spawns a funnel, so making a per-poll read responsible for derived-plane truth
 * would start or prolong a funnel on every tick — exactly what ARC-063 forbids. A third authority
 * therefore gets a third reader, on the same terms as `schemaWarnings.ts`: its own closed vocabulary,
 * producing the same rendered view type as the other two, merged into the one array the Bell renders.
 *
 * Nothing here infers a verdict. A missing block, an unreachable daemon, and a malformed payload all
 * report `not_evaluated` with a null readiness, because ARC-063 bars reporting an inferred clean OR
 * degraded state about data that was not read — and after the no-start rulings, unread is the steady
 * state (D-05).
 */

import type { VectorDataWarningView } from "./webviewProtocol";

/** The engine's closed state vocabulary (`integrity_report.DERIVED_VECTOR_STATES`). */
export const DERIVED_VECTOR_STATES = [
  "ready", "degraded", "absent", "quarantined", "rebuild_required", "not_evaluated",
] as const;

export type DerivedVectorState = (typeof DERIVED_VECTOR_STATES)[number];

export interface VectorPlaneFailure {
  readonly invariant: string;
  readonly violations: number;
}

export interface VectorPlaneView {
  readonly state: DerivedVectorState;
  readonly evaluated: boolean;
  /** `null` when nothing was read: a boolean here would be the inferred verdict ARC-063 bars. */
  readonly ready: boolean | null;
  readonly retryable: boolean;
  readonly violations: number;
  readonly failures: readonly VectorPlaneFailure[];
  /** When the plane itself was evaluated; absent while it has not been. */
  readonly evaluatedAt?: string;
  /** When the evaluation that carried this block was taken, and in which scan mode. */
  readonly checkedAt?: string;
  readonly mode?: string;
}

/** What every path with no evidence reports. Retryable, because a scan in a reaching mode would answer. */
export const UNEVALUATED_VECTOR_PLANE: VectorPlaneView = {
  state: "not_evaluated", evaluated: false, ready: null, retryable: true, violations: 0, failures: [],
};

/** Project the `derived_vectors` block off a daemon status payload; anything unreadable is unevaluated. */
export function readVectorPlane(status: unknown): VectorPlaneView {
  const payload = record(status);
  const integrity = payload ? record(payload.integrity) : undefined;
  const domains = integrity ? record(integrity.domains) : undefined;
  const block = domains ? record(domains.derived_vectors) : undefined;
  if (!block) return UNEVALUATED_VECTOR_PLANE;
  const state = DERIVED_VECTOR_STATES.find((candidate) => candidate === block.state);
  const evaluated = block.evaluated === true;
  // An undeclared state word is a payload this reader does not understand, which is not the same as
  // evidence about the shard; it degrades to unevaluated rather than being rendered verbatim.
  if (!state) return UNEVALUATED_VECTOR_PLANE;
  return {
    state,
    evaluated,
    ready: typeof block.ready === "boolean" ? block.ready : null,
    retryable: block.retryable === true,
    violations: safeCount(block.violations),
    failures: failures(block.failures),
    ...(text(block.evaluated_at) ? { evaluatedAt: text(block.evaluated_at)! } : {}),
    ...(text(integrity?.checked_at) ? { checkedAt: text(integrity?.checked_at)! } : {}),
    ...(text(integrity?.mode) ? { mode: text(integrity?.mode)! } : {}),
  };
}

/**
 * Zero or one Bell row for the plane, keyed on UIX-064's own words: "Only a visible non-ready problem
 * MUST increment the badge."
 *
 * `ready === false` is that predicate exactly — the plane was evaluated and is not ready. An unread
 * plane carries `ready: null` and a clean or absent one carries `true`, so neither produces a row.
 * That is what keeps the badge dark in the steady state, which after the no-start rulings is a funnel
 * that has idled out and a derived plane nobody has scanned (D-05). Availability travels separately
 * and truthfully on the Q12 `vector-funnel-unavailable` warning.
 */
export function vectorPlaneWarnings(plane: VectorPlaneView): VectorDataWarningView[] {
  if (plane.ready !== false) return [];
  const checkedAt = plane.evaluatedAt ?? plane.checkedAt;
  if (!checkedAt) return [];
  const worst = plane.failures[0];
  return [{
    code: "vector-integrity-degraded",
    // The rows violate their own invariants, so a search drawn from them is untrustworthy until the
    // plane is rebuilt — the severity the engine already gives a stale inventory, not a soft warning.
    state: "blocked",
    scope: "repository",
    ...(worst ? { subject: worst.invariant } : {}),
    checkedAt,
  }];
}

/** One line for the Fleet row: what the plane is, and — when it was read — when that was decided. */
export function vectorPlaneSummary(plane: VectorPlaneView): string {
  switch (plane.state) {
    case "not_evaluated":
      return "not evaluated — no scan has read the vector plane";
    case "absent":
      return "no vector data built yet";
    case "ready":
      return `${plane.violations === 0 ? "checks passed" : "checked"} at ${plane.evaluatedAt ?? "an unrecorded time"}`;
    case "degraded":
      return `degraded — ${plane.violations} violation${plane.violations === 1 ? "" : "s"} at ${plane.evaluatedAt ?? "an unrecorded time"}`;
    case "quarantined":
      return `quarantined at ${plane.evaluatedAt ?? "an unrecorded time"}`;
    case "rebuild_required":
      return `rebuild required, decided at ${plane.evaluatedAt ?? "an unrecorded time"}`;
  }
}

function failures(value: unknown): VectorPlaneFailure[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((entry) => {
    if (!record(entry)) return [];
    const invariant = text(entry.invariant);
    return invariant ? [{ invariant, violations: safeCount(entry.violations) }] : [];
  });
}

function safeCount(value: unknown): number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0 ? value : 0;
}

function text(value: unknown): string | undefined {
  return typeof value === "string" && value ? value : undefined;
}

function record(value: unknown): Record<string, unknown> | undefined {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown>
    : undefined;
}
