/**
 * Session reads with an explicit automatic-vs-user boundary. Poll reads are loopback-only and never
 * spawn a process. User-initiated history browsing may make one bounded CLI read when the loopback is
 * cold or unreachable; those CLI operations remain read-only and return loopback-identical shapes.
 *
 * C7 alias "session-list" mirrors loopback session/list args/shape (thread_rating, rating_updated_at,
 * runs, resumable, fidelity fields). C8 alias "session-model-io" mirrors loopback session/model-io
 * metadata and chunk forms. Mutations (rating/prune/turn/steer/interrupt/approve/start) are never
 * routed here; they are loopback-only and trigger engine ensure/spawn at the call site.
 */

import { DaemonUnreachable, LoopbackResponse, request } from "./protocol";
import { kaizenRead } from "./kaizenCli";

/** Injected dependencies keep the module vscode-free and node:test-fakeable. */
export interface SessionReadDeps {
  /** Resolved kaizenRoot (loopback root, kaizen.py location, CLI cwd). */
  kaizenRoot: string;
  /** Resolved interpreter path for the CLI-read fallback. */
  python(): string;
  /** True only when a control.token is present (loopback may be live). */
  hasToken(): boolean;
  /** Optional loopback request injection; explicit reads may fall back, automatic polls propagate loss. */
  loopback?: (op: string, args: Record<string, unknown>, timeoutMs?: number) => Promise<LoopbackResponse>;
  /** Optional CLI-read injection (defaults to kaizenCli.kaizenRead). */
  cliRead?: (args: string[]) => Promise<Record<string, unknown>>;
}

const READ_TIMEOUT_MS = 10_000;

/**
 * The exact legacy write-gate denial codes, closed and enumerated from engine source. An engine build
 * predating the read-gate removal answered `session/model-io` and `session/provider-io` with its *write*
 * gate instead of reading, so a client meeting that build must retry through the byte-identical CLI read
 * rather than report a gate error over history the CLI still serves.
 *
 * Exact, never a `DENIED_MODEL_IO_*` / `DENIED_PROVIDER_IO_*` prefix: at least eighteen codes share those
 * prefixes and every one of them is a genuine per-request read fault (NOT_FOUND, READ_CURSOR, READ_LIMIT,
 * READ_SCOPE, chunk indexing, payload integrity). A prefix rule would spend a subprocess on each one only
 * to reproduce the identical denial, and would present a differently-shaped error wherever the CLI
 * arguments cannot reproduce the loopback request.
 *
 * This list is now the FALLBACK rule, not the rule: an engine that publishes `fallback_eligible` decides
 * (see `fallsBackToCliRead`), and this list answers only for builds that predate the field. It cannot be
 * deleted while version skew is possible, which is the whole reason the CLI retry exists.
 */
const LEGACY_WRITE_GATE_CODES: ReadonlySet<string> = new Set([
  "DENIED_PROVIDER_IO_PERSISTENCE",
  "DENIED_MODEL_IO_PERSISTENCE",
  "DENIED_MODEL_IO_INTEGRITY",
]);

/**
 * True when a structured DENIED reply should be retried through the pure CLI read.
 *
 * The engine's own label wins where it exists. `fallback_eligible` is computed engine-side from the same
 * three-way classification the C8 read performs (`session_read_model/session_queries.py:145-150`): a gate
 * denial reports the PLANE and a read of already-committed history may still be served by a path that does
 * not consult that gate, while a per-request read fault is reproduced identically by every path and must
 * resolve here. Keying on the label is what keeps a write-gate code introduced after this client shipped
 * from silently losing its fallback — the defect the exact list is structurally open to.
 *
 * Only a real boolean is trusted. Anything else is treated as an engine that does not publish the field,
 * so a malformed value falls through to the closed code list rather than being coerced to eligible.
 */
function fallsBackToCliRead(reply: LoopbackResponse): boolean {
  if (reply.status !== "DENIED") return false;
  if (typeof reply.fallback_eligible === "boolean") return reply.fallback_eligible;
  return typeof reply.code === "string" && LEGACY_WRITE_GATE_CODES.has(reply.code);
}

/**
 * Read client returning loopback-identical shapes while keeping automatic polling process-free.
 */
export class SessionReadClient {
  constructor(private readonly deps: SessionReadDeps) {}

  /** Automatic session-list poll. Absence or loss of loopback is an ordinary cold-state error. */
  pollList(args: { controller?: "driven" | "observed"; limit?: number; clientRequestId?: string } = {}): Promise<Record<string, unknown>> {
    const loopbackArgs = {
      ...(args.controller ? { controller: args.controller } : {}),
      ...(typeof args.limit === "number" ? { limit: args.limit } : {}),
      ...(args.clientRequestId ? { client_request_id: args.clientRequestId } : {}),
    };
    return this.poll("session/list", loopbackArgs);
  }

  /**
   * Explicit history-list read. Loopback-first when a token exists; on transport outage fall back to
   * the C7 CLI read; with no token, read C7 directly. Automatic callers use pollList instead.
   */
  list(args: { controller?: "driven" | "observed"; limit?: number; clientRequestId?: string } = {}): Promise<Record<string, unknown>> {
    const cliArgs = ["session-list"];
    if (args.controller) cliArgs.push("--controller", args.controller);
    if (typeof args.limit === "number") cliArgs.push("--limit", String(args.limit));
    if (args.clientRequestId) cliArgs.push("--client-request-id", args.clientRequestId);
    const loopbackArgs = {
      ...(args.controller ? { controller: args.controller } : {}),
      ...(typeof args.limit === "number" ? { limit: args.limit } : {}),
      ...(args.clientRequestId ? { client_request_id: args.clientRequestId } : {}),
    };
    return this.route("session/list", loopbackArgs, cliArgs);
  }

  /** Automatic R0-shaped digest poll; never falls back to the CLI. */
  pollDigest(): Promise<Record<string, unknown>> {
    return this.poll("session/digest", {});
  }

  /** Automatic C5-shaped timeline poll; never falls back to the CLI. */
  pollTimeline(sessionId: string): Promise<Record<string, unknown>> {
    return this.poll("session/timeline", { session_id: sessionId });
  }

  /** One durable event page; loopback may expose live state, while C10 deliberately excludes wait/deltas. */
  eventsOnce(agentRunId: string, since = 0, limit = 500): Promise<Record<string, unknown>> {
    const loopbackArgs = { agent_run_id: agentRunId, since, wait: 0, limit };
    const cliArgs = ["session-events-read", "--agent-run-id", agentRunId, "--since", String(since), "--limit", String(limit)];
    return this.route("session/events", loopbackArgs, cliArgs);
  }

  /**
   * Persisted capability catalog for daemon-less composer hydration (ARC-039 / C9). After an extension
   * reinstall or reload the memento cache is gone and no daemon is running, yet capability_snapshots still
   * holds the discovered engines. The caller has already attempted the live session/capabilities path, so
   * this reads C9 directly without repeating that failed request. Returns the SAME wire shape
   * session/capabilities serves. The workspace-root key is casing-normalized on the read side.
   */
  capabilitiesSnapshot(workspaceRoot: string): Promise<Record<string, unknown>> {
    const cliArgs = ["capability-snapshot", "--workspace-root", workspaceRoot];
    return this.cliRead(cliArgs);
  }

  /** Model-I/O history page for the audit browse path; same routing and byte-identical shape as list. */
  modelIo(agentRunId: string, afterId?: string, limit = 100): Promise<Record<string, unknown>> {
    const loopbackArgs: Record<string, unknown> = { agent_run_id: agentRunId, limit, ...(afterId ? { after_id: afterId } : {}) };
    const cliArgs = ["session-model-io", "--agent-run-id", agentRunId, "--limit", String(limit)];
    if (afterId) cliArgs.push("--after-id", afterId);
    return this.route("session/model-io", loopbackArgs, cliArgs);
  }

  /** One indexed model-I/O payload chunk for the audit browse path; loopback-first then C8. */
  modelIoChunk(agentRunId: string, modelIoId: string, index: number): Promise<Record<string, unknown>> {
    const loopbackArgs = { agent_run_id: agentRunId, model_io_id: modelIoId, index };
    const cliArgs = ["session-model-io", "--agent-run-id", agentRunId, "--model-io-id", modelIoId, "--index", String(index)];
    return this.route("session/model-io", loopbackArgs, cliArgs);
  }

  /** Loopback-first-if-token, CLI-fallback-on-unreachable, CLI-direct-if-no-token (contract routing). */
  private async route(op: string, loopbackArgs: Record<string, unknown>, cliArgs: string[]): Promise<Record<string, unknown>> {
    if (this.deps.hasToken()) {
      try {
        const reply = await this.loopback(op, loopbackArgs);
        // A transport outage and a gate denial both fall back to the pure CLI read; every other
        // structured DENIED reply is a real answer to this read and resolves unchanged. The gate test is
        // on the denial envelope alone, never on the operation: version skew is the only reason the rule
        // exists, and the client cannot enumerate which reads an older build chose to gate.
        if (!fallsBackToCliRead(reply)) return reply;
      } catch (error) {
        if (!(error instanceof DaemonUnreachable)) throw error;
      }
    }
    return this.cliRead(cliArgs);
  }

  /** Loopback-only automatic read: no token and transport loss both fail without invoking cliRead. */
  private poll(op: string, args: Record<string, unknown>): Promise<Record<string, unknown>> {
    if (!this.deps.hasToken()) {
      return Promise.reject(new DaemonUnreachable("automatic session poll requires a live loopback token"));
    }
    return this.loopback(op, args);
  }

  private loopback(op: string, args: Record<string, unknown>): Promise<LoopbackResponse> {
    return (this.deps.loopback ?? ((operation, requestArgs, timeoutMs) => request(this.deps.kaizenRoot, operation, requestArgs, timeoutMs)))(op, args, READ_TIMEOUT_MS);
  }

  private cliRead(args: string[]): Promise<Record<string, unknown>> {
    return (this.deps.cliRead ?? ((cliArgs) => kaizenRead(this.deps.kaizenRoot, this.deps.python(), cliArgs)))(args);
  }
}
