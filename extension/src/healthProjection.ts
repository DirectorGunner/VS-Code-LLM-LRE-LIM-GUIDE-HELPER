/**
 * One workspace-scoped health projection (CLAUDE F-06, CODEX E-01/E-02).
 *
 * Q11 and Q12 status are short-lived `kaizen.py` reads — one `execFile` each (kaizenCli.ts) — and every
 * open chat used to own a private copy of both readers, driven from its own `setEnvironment`. Because the
 * activation coordinator republished the environment on every successful loopback request and on every
 * five-second poll, N open chats cost 2*N subprocesses per tick for state that is identical in all of them.
 *
 * This module owns that read exactly once for the window: consumers attach, receive the current projection
 * immediately, and are broadcast to when it changes. Reads are single-flight, suppressed while the input
 * fingerprint is unchanged, bounded by a failure backoff, driven by a fallback timer only while at least
 * one consumer is attached, and cancelled when the last consumer detaches. Nothing here starts a daemon,
 * a funnel, or a model: it is the same no-start CLI read the panels already performed (edge 12).
 */

import { unavailableCodeAuditStatus, type CodeAuditStatusReader } from "./codeAuditStatus";
import type { SchemaWarningReader } from "./schemaWarnings";
import type { VectorDataWarningReader } from "./vectorDataWarnings";
import { readVectorPlane, vectorPlaneWarnings } from "./vectorPlane";
import type { CodeAuditStatusView, VectorDataWarningView } from "./webviewProtocol";

/** The Q12 reader's own bounded projection width, mirrored so a rogue reader cannot widen the surface. */
const MAX_VECTOR_WARNINGS = 16;
const DEFAULT_FALLBACK_INTERVAL_MS = 60_000;
/** Bounded failure ladder; the last entry repeats, so a persistently failing read never hammers. */
const DEFAULT_BACKOFF_MS: readonly number[] = [10_000, 30_000, 60_000];

export interface WorkspaceHealthView {
  readonly vectorDataWarnings: readonly VectorDataWarningView[];
  readonly codeAuditStatus?: CodeAuditStatusView;
}

/** Structurally compatible with the panel manager's DisposablePort without depending on it. */
export interface HealthDetach {
  dispose(): void;
}

export interface WorkspaceHealthPort {
  /** Register a consumer and deliver the current projection immediately; disposing the result detaches it. */
  attach(listener: (view: WorkspaceHealthView) => void): HealthDetach;
  /** Record the current input fingerprint. An unchanged fingerprint performs no read and no broadcast. */
  observe(fingerprint: string): void;
  /** Publish a status a panel already read, so the shared surface updates without a second subprocess. */
  ingestCodeAuditStatus(status: CodeAuditStatusView): void;
  /**
   * Publish the daemon status the poll loop already fetched, so the derived-vector plane reaches the
   * Bell without a read of its own. `null` for an unreachable daemon, which is evidence of nothing.
   */
  ingestVectorPlane(status: unknown): void;
}

export interface WorkspaceHealthOptions {
  workspaceRoot?: string;
  readVectorDataWarnings?: VectorDataWarningReader;
  /** ARC-067 schema-difference conditions, from K2 rather than from the Q12 vector action. */
  readSchemaWarnings?: SchemaWarningReader;
  readCodeAuditStatus?: CodeAuditStatusReader;
  /** Re-read cadence while at least one consumer is attached; the projection is otherwise event-driven. */
  fallbackIntervalMs?: number;
  backoffMs?: readonly number[];
  now?: () => number;
  setTimer?: (run: () => void, delayMs: number) => unknown;
  clearTimer?: (handle: unknown) => void;
}

/** Environment shape both fingerprints read; kept structural so callers pass a ControllerEnvironment directly. */
export interface FingerprintedEnvironment {
  root?: { available?: boolean; source?: string; kaizenRoot?: string; workspaceRoot?: string; reason?: string };
  /** `changedAt` is declared so callers type-check, and is deliberately absent from both fingerprints. */
  connection?: { state?: string; detail?: string; changedAt?: number };
  engineStoppable?: boolean;
  localRuntimeActivity?: { platform?: string; state?: string; changedAt?: number };
  /** Values are the composer's run-state union, which still carries a legacy boolean form. */
  localRuntimeStates?: Readonly<Record<string, unknown>>;
}

/**
 * The inputs that justify re-reading Q11/Q12 (CODEX E-01's "connection/runtime fingerprint").
 * Timestamps and transport detail strings are deliberately excluded: they move on every poll tick without
 * changing anything the audit or vector planes could report.
 */
export function healthInputFingerprint(environment: FingerprintedEnvironment): string {
  return JSON.stringify([
    environment.root?.available === true,
    environment.root?.workspaceRoot ?? null,
    environment.connection?.state ?? "unknown",
    runtimeStatePairs(environment.localRuntimeStates),
  ]);
}

/**
 * Everything a republished environment can change on screen (CODEX E-02's "publish only on semantic
 * change"). Timestamps are excluded so an identical republish compares equal; the transport detail is
 * included because it is rendered.
 */
export function environmentFingerprint(environment: FingerprintedEnvironment): string {
  return JSON.stringify([
    environment.root ?? null,
    environment.connection?.state ?? "unknown",
    environment.connection?.detail ?? null,
    environment.engineStoppable ?? null,
    environment.localRuntimeActivity
      ? [environment.localRuntimeActivity.platform ?? null, environment.localRuntimeActivity.state ?? null]
      : null,
    runtimeStatePairs(environment.localRuntimeStates),
  ]);
}

function runtimeStatePairs(states: Readonly<Record<string, unknown>> | undefined): string[] {
  return Object.entries(states ?? {})
    .filter(([, state]) => state !== undefined)
    .map(([platform, state]) => `${platform}=${JSON.stringify(state)}`)
    .sort();
}

export class WorkspaceHealthProjection implements WorkspaceHealthPort {
  private readonly listeners = new Set<(view: WorkspaceHealthView) => void>();
  private view: WorkspaceHealthView = { vectorDataWarnings: [] };
  /**
   * The derived-vector plane's contribution, held across reads.
   *
   * It arrives by ingest on the daemon poll rather than on this class's own read cycle, so a Q11/Q12
   * read that lands afterwards must re-merge it instead of dropping it — and an ingest must not wait
   * for the next read to become visible.
   */
  private planeWarnings: readonly VectorDataWarningView[] = [];
  /** The last read's contribution from each of the other two authorities, held for the same reason. */
  private schemaWarnings: readonly VectorDataWarningView[] = [];
  private vectorWarnings: readonly VectorDataWarningView[] = [];
  private fingerprint: string | undefined;
  private inFlight: Promise<void> | undefined;
  /** Bumped on every cancellation so a result that lands afterwards is dropped instead of published. */
  private generation = 0;
  private failures = 0;
  private nextAttemptAt = 0;
  private timer: unknown;
  private disposed = false;
  private readonly fallbackIntervalMs: number;
  private readonly backoffMs: readonly number[];
  private readonly now: () => number;
  private readonly setTimer: (run: () => void, delayMs: number) => unknown;
  private readonly clearTimer: (handle: unknown) => void;

  constructor(private readonly options: WorkspaceHealthOptions = {}) {
    this.fallbackIntervalMs = options.fallbackIntervalMs ?? DEFAULT_FALLBACK_INTERVAL_MS;
    this.backoffMs = options.backoffMs?.length ? options.backoffMs : DEFAULT_BACKOFF_MS;
    this.now = options.now ?? (() => Date.now());
    this.setTimer = options.setTimer ?? ((run, delayMs) => setTimeout(run, delayMs));
    this.clearTimer = options.clearTimer ?? ((handle) => clearTimeout(handle as ReturnType<typeof setTimeout>));
  }

  snapshot(): WorkspaceHealthView {
    return { vectorDataWarnings: this.view.vectorDataWarnings.map((warning) => ({ ...warning })), ...(this.view.codeAuditStatus ? { codeAuditStatus: { ...this.view.codeAuditStatus } } : {}) };
  }

  attach(listener: (view: WorkspaceHealthView) => void): HealthDetach {
    if (this.disposed) return { dispose: () => undefined };
    this.listeners.add(listener);
    // A newly opened panel renders the shared state immediately, with no read of its own.
    listener(this.snapshot());
    if (this.listeners.size === 1) {
      this.schedule();
      this.request();
    }
    return { dispose: () => this.detach(listener) };
  }

  observe(fingerprint: string): void {
    if (this.fingerprint === fingerprint) return;
    this.fingerprint = fingerprint;
    this.request();
  }

  ingestCodeAuditStatus(status: CodeAuditStatusView): void {
    if (this.disposed) return;
    this.publish({ vectorDataWarnings: this.view.vectorDataWarnings, codeAuditStatus: status });
  }

  /**
   * Fold the derived-vector plane from a daemon status payload into the one rendered array.
   *
   * `vectorPlaneWarnings` yields a row only for a plane that was evaluated and is not ready, so an
   * unread, absent, or clean plane clears any previous row and adds none — which is UIX-064 in its
   * own words, and what keeps the badge dark while a funnel is idle (D-05).
   */
  ingestVectorPlane(status: unknown): void {
    if (this.disposed) return;
    const next = vectorPlaneWarnings(readVectorPlane(status));
    if (sameWarnings(this.planeWarnings, next)) return;
    this.planeWarnings = next;
    this.publish({
      vectorDataWarnings: this.composed(),
      ...(this.view.codeAuditStatus ? { codeAuditStatus: this.view.codeAuditStatus } : {}),
    });
  }

  /**
   * The one rendered array, from three authorities in a fixed order.
   *
   * Schema conditions lead because the divergent one blocks every write; the derived-plane integrity
   * condition follows because it is a claim about stored data being wrong; the Q12 operational
   * warnings come last because their worst case degrades a search. The cap is the reader's own width,
   * mirrored so no authority can widen the surface by returning more rows than it was asked for.
   */
  private composed(): VectorDataWarningView[] {
    return [...this.schemaWarnings, ...this.planeWarnings, ...this.vectorWarnings]
      .slice(0, MAX_VECTOR_WARNINGS)
      .map((warning) => ({ ...warning }));
  }

  dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    this.listeners.clear();
    this.cancel();
  }

  private detach(listener: (view: WorkspaceHealthView) => void): void {
    if (!this.listeners.delete(listener)) return;
    // F-06: the fallback timer and any in-flight read exist only for attached consumers.
    if (this.listeners.size === 0) this.cancel();
  }

  /** Drop the fallback timer and abandon any in-flight result without touching the last good projection. */
  private cancel(): void {
    this.generation += 1;
    this.inFlight = undefined;
    if (this.timer !== undefined) {
      this.clearTimer(this.timer);
      this.timer = undefined;
    }
  }

  private schedule(): void {
    if (this.disposed || this.listeners.size === 0 || this.timer !== undefined) return;
    this.timer = this.setTimer(() => {
      this.timer = undefined;
      this.schedule();
      this.request();
    }, this.fallbackIntervalMs);
  }

  private request(): void {
    if (this.disposed || this.listeners.size === 0) return;
    if (this.inFlight) return;
    if (this.now() < this.nextAttemptAt) return;
    const attempt = this.read(this.generation);
    this.inFlight = attempt;
    void attempt.finally(() => {
      if (this.inFlight === attempt) this.inFlight = undefined;
    });
  }

  private async read(generation: number): Promise<void> {
    const workspaceRoot = this.options.workspaceRoot;
    const [vectors, schema, audit] = await Promise.all([
      this.readVectors(workspaceRoot), this.readSchema(workspaceRoot), this.readAudit(workspaceRoot),
    ]);
    if (generation !== this.generation || this.disposed) return;
    if (vectors.ok && schema.ok && audit.ok) {
      this.failures = 0;
      this.nextAttemptAt = 0;
    } else {
      this.failures += 1;
      this.nextAttemptAt = this.now() + this.backoffMs[Math.min(this.failures - 1, this.backoffMs.length - 1)];
    }
    // One array, three authorities; `composed` owns the order and keeps the ingested derived-vector
    // plane in place rather than letting each read drop what the daemon poll last published.
    this.schemaWarnings = schema.value;
    this.vectorWarnings = vectors.value;
    this.publish({ vectorDataWarnings: this.composed(), ...(audit.value ? { codeAuditStatus: audit.value } : {}) });
  }

  /**
   * The Q12 reader reports its own failure in band as `vector-status-unavailable` rather than rejecting,
   * so that code counts as a failed attempt; otherwise the backoff could never engage for this leg.
   */
  private async readVectors(workspaceRoot: string | undefined): Promise<{ ok: boolean; value: VectorDataWarningView[] }> {
    if (!this.options.readVectorDataWarnings || !workspaceRoot) return { ok: true, value: [] };
    try {
      const value = (await this.options.readVectorDataWarnings(workspaceRoot))
        .slice(0, MAX_VECTOR_WARNINGS)
        .map((warning) => ({ ...warning }));
      return { ok: !value.some((warning) => warning.code === "vector-status-unavailable"), value };
    } catch {
      return { ok: false, value: [unavailableVectorWarning()] };
    }
  }

  /**
   * The K2 schema reader rejects rather than degrading in band: the schema plane has no
   * "status unavailable" code of its own, and minting one would put a vector-shaped placeholder on a
   * surface that already carries the real condition set. A rejection is simply a failed attempt.
   */
  private async readSchema(workspaceRoot: string | undefined): Promise<{ ok: boolean; value: VectorDataWarningView[] }> {
    if (!this.options.readSchemaWarnings || !workspaceRoot) return { ok: true, value: [] };
    try {
      const value = (await this.options.readSchemaWarnings(workspaceRoot))
        .slice(0, MAX_VECTOR_WARNINGS)
        .map((warning) => ({ ...warning }));
      return { ok: true, value };
    } catch {
      return { ok: false, value: [] };
    }
  }

  private async readAudit(workspaceRoot: string | undefined): Promise<{ ok: boolean; value: CodeAuditStatusView | undefined }> {
    if (!this.options.readCodeAuditStatus || !workspaceRoot) return { ok: true, value: undefined };
    try {
      return { ok: true, value: await this.options.readCodeAuditStatus(workspaceRoot) };
    } catch {
      return { ok: false, value: unavailableCodeAuditStatus() };
    }
  }

  private publish(view: WorkspaceHealthView): void {
    this.view = view;
    const snapshot = this.snapshot();
    for (const listener of [...this.listeners]) listener(snapshot);
  }
}

function unavailableVectorWarning(): VectorDataWarningView {
  return { code: "vector-status-unavailable", state: "warning", scope: "repository", checkedAt: new Date().toISOString() };
}

/** Compare two contributions by value, so an unchanged daemon poll performs no broadcast (CODEX E-02). */
function sameWarnings(left: readonly VectorDataWarningView[], right: readonly VectorDataWarningView[]): boolean {
  return left.length === right.length
    && left.every((warning, index) => JSON.stringify(warning) === JSON.stringify(right[index]));
}
