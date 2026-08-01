/** Daemon transport state, bounded readiness polling, and shutdown-proof normalization. */

export type DaemonConnectionState = "stopped" | "starting" | "connected" | "unavailable";

/**
 * Human label for a transport state (D21). `stopped` truthfully reports the daemon as off without
 * treating that normal on-demand rest state as an error. `spawning` is surfaced only as a detail of
 * `starting`; the enum values are unchanged. `unavailable` remains the sole error-flavored state.
 */
export function daemonConnectionLabel(snapshot: DaemonConnectionSnapshot): string {
  switch (snapshot.state) {
    case "stopped":
      return "daemon off";
    case "starting":
      return snapshot.detail?.toLowerCase().includes("spawn") ? "engine spawning" : "engine starting";
    case "connected":
      return "connected";
    case "unavailable":
    default:
      return "unavailable";
  }
}

/** True only for genuinely error-flavored transport states; `stopped`/`starting` are non-error idle. */
export function isDaemonConnectionError(state: DaemonConnectionState): boolean {
  return state === "unavailable";
}

export interface DaemonConnectionSnapshot {
  state: DaemonConnectionState;
  detail?: string;
  changedAt: number;
}

export type ConnectionLog = (message: string) => void;

/** Hold one explicit transport state and emit only actual transitions. */
export class DaemonConnectionTracker {
  private value: DaemonConnectionSnapshot;

  constructor(initial: DaemonConnectionState, private readonly log: ConnectionLog = () => undefined, private readonly now: () => number = () => Date.now()) {
    this.value = { state: initial, changedAt: this.now() };
  }

  /** Return a defensive transport-state snapshot. */
  snapshot(): DaemonConnectionSnapshot { return { ...this.value }; }

  /** Transition transport state without implying provider readiness. */
  transition(state: DaemonConnectionState, detail?: string): DaemonConnectionSnapshot {
    const cleanDetail = detail?.replace(/[\r\n\t]+/g, " ").trim().slice(0, 512) || undefined;
    if (this.value.state === state && this.value.detail === cleanDetail) return this.snapshot();
    this.value = { state, ...(cleanDetail ? { detail: cleanDetail } : {}), changedAt: this.now() };
    this.log(`daemon connection ${state}${cleanDetail ? `: ${cleanDetail}` : ""}`);
    return this.snapshot();
  }
}

export interface ReadinessOptions {
  attempts?: number;
  intervalMs?: number;
  signal?: AbortSignal;
  delay?: (milliseconds: number, signal?: AbortSignal) => Promise<void>;
}

/** Poll a transport probe for a bounded number of attempts; any decoded reply proves connection. */
export async function waitForDaemonReady(
  probe: () => Promise<unknown>,
  options: ReadinessOptions = {},
): Promise<boolean> {
  const attempts = integerInRange(options.attempts, 1, 120, 20);
  const intervalMs = integerInRange(options.intervalMs, 0, 10_000, 500);
  const delay = options.delay ?? abortableDelay;
  for (let attempt = 0; attempt < attempts; attempt += 1) {
    if (options.signal?.aborted) return false;
    try {
      await probe();
      return true;
    } catch {
      if (attempt + 1 < attempts) {
        try { await delay(intervalMs, options.signal); } catch { return false; }
      }
    }
  }
  return false;
}

export interface DaemonShutdownProof {
  accepted: boolean;
  childrenClean: boolean;
  recoveryRequired: boolean;
  code?: string;
}

/** Normalize a shutdown reply without treating request acceptance as descendant cleanup proof. */
export function shutdownProof(value: unknown): DaemonShutdownProof {
  const row = value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {};
  const accepted = row.status === "OK";
  const childrenClean = row.children_clean === true && ["owned_children", "approvals", "leases", "prepared", "accepted", "pending_acks"].every((field) => row[field] === 0);
  const code = typeof row.code === "string" && row.code.trim() ? row.code.trim().slice(0, 128) : undefined;
  return { accepted, childrenClean, recoveryRequired: !accepted || !childrenClean, ...(code ? { code } : {}) };
}

/** Wait with AbortSignal support and no background timer after cancellation. */
function abortableDelay(milliseconds: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(new Error("aborted"));
    const timer = setTimeout(done, milliseconds);
    const cancel = () => {
      clearTimeout(timer);
      signal?.removeEventListener("abort", cancel);
      reject(new Error("aborted"));
    };
    function done(): void {
      signal?.removeEventListener("abort", cancel);
      resolve();
    }
    signal?.addEventListener("abort", cancel, { once: true });
  });
}

/** Accept a bounded safe integer or use the contract default. */
function integerInRange(value: number | undefined, minimum: number, maximum: number, fallback: number): number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= minimum && value <= maximum ? value : fallback;
}
