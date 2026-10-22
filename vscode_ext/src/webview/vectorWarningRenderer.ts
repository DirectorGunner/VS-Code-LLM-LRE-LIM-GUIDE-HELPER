/** Inert-text rendering for the structured Bell conditions: vector status, schema status, and integrity-report derived-vector codes. */

import type { VectorDataWarningView } from "../webviewProtocol.js";

export function renderVectorDataWarnings(
  container: HTMLElement,
  warnings: readonly VectorDataWarningView[] | undefined,
): void {
  const rows = (warnings ?? []).slice(0, 16).map((warning) => {
    const row = document.createElement("div");
    row.className = "warning";
    row.dataset.state = warning.state;
    row.setAttribute("role", "listitem");
    row.title = `Checked ${warning.checkedAt}`;
    row.textContent = warningText(warning);
    return row;
  });
  container.replaceChildren(...rows);
}

export function warningText(warning: VectorDataWarningView): string {
  const profile = warning.profileId ? ` (${warning.profileId})` : "";
  const subject = warning.subject ? ` (${warning.subject})` : "";
  switch (warning.code) {
    case "vector-capacity-approval-required":
      return `Vector storage approval required: ${capacityText(warning)}.`;
    case "vector-capacity-insufficient":
      return `Vector storage blocked by insufficient free space: ${capacityText(warning)}.`;
    case "vector-build-interrupted":
      return warning.leaseExpiresAt
        ? `Vector build interrupted; its lease expires ${warning.leaseExpiresAt}.`
        : "Vector build interrupted; resume or inspect it before searching.";
    case "vector-profile-failed":
      return `Vector ${warning.scope} profile failed${profile}.`;
    case "vector-coverage-incomplete":
      return `Vector ${warning.scope} coverage incomplete${profile}: ${countText(warning)}.`;
    case "vector-cleanup-pending":
      return `Vector ${warning.scope} rollback cleanup pending${profile}.`;
    case "vector-inventory-stale":
      return "Vector data was built against an older code inventory; rebuild or reconcile it before relying on search.";
    case "vector-maintenance-pending":
      // Deliberately says search keeps working: this condition is a pending sweep, not a fault, and
      // the ruling behind it is that a derived-state lag must never read as an outage.
      return `Vector maintenance has not caught up with the code inventory yet${subject}; search still serves while it converges.`;
    case "vector-funnel-unavailable":
      return "Vector funnel unreachable; semantic search and vector updates are degraded until it restarts.";
    case "vector-status-stale":
      // Says what the row IS rather than raising an alarm: the status read answers from a stored
      // projection because a live read would start or prolong a funnel, so "not current" is the
      // steady state, and the subject carries either `never observed` or the codes it did count.
      return `Vector status is a stored projection rather than a live read${subject}; run manage vector reconcile to refresh it.`;
    case "vector-status-unavailable":
      return "Vector-data status is unavailable; refresh notifications after the vector status read is reachable.";
    case "vector-integrity-degraded":
      return `Vector data failed its own integrity checks${subject}; rebuild the vector plane before relying on search.`;
    case "schema-unexpected-table":
      return `Database holds a table this engine does not declare${subject}; work continues, review it.`;
    case "schema-unexpected-column":
      return `Database holds a column this engine does not declare${subject}; work continues, review it.`;
    case "schema-shape-divergent":
      return `Database object has a shape this engine did not declare${subject}; repair or migrate it before writing.`;
  }
}

function capacityText(warning: VectorDataWarningView): string {
  const values = [
    warning.requiredFreeBytes === undefined ? undefined : `${formatBytes(warning.requiredFreeBytes)} required`,
    warning.availableFreeBytes === undefined ? undefined : `${formatBytes(warning.availableFreeBytes)} available`,
    warning.projectedRemainingBytes === undefined
      ? undefined
      : `${formatBytes(warning.projectedRemainingBytes)} projected remaining`,
  ].filter((value): value is string => value !== undefined);
  return values.join(", ") || "review the current vector status projection";
}

function countText(warning: VectorDataWarningView): string {
  if (warning.committedVectorCount === undefined || warning.expectedVectorCount === undefined) {
    return "committed rows do not match the current inventory";
  }
  return `${warning.committedVectorCount.toLocaleString("en-US")} of ${warning.expectedVectorCount.toLocaleString("en-US")} committed`;
}

function formatBytes(bytes: number): string {
  const absolute = Math.abs(bytes);
  const units = absolute >= 1024 ** 3
    ? [1024 ** 3, "GiB"] as const
    : absolute >= 1024 ** 2
      ? [1024 ** 2, "MiB"] as const
      : absolute >= 1024
        ? [1024, "KiB"] as const
        : [1, "B"] as const;
  const value = bytes / units[0];
  return `${Number.isInteger(value) ? value : value.toFixed(1)} ${units[1]}`;
}
