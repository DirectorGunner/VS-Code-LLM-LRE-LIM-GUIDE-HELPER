/**
 * Session reads with an explicit automatic-vs-user boundary. Poll reads are loopback-only and never
 * spawn a process. User-initiated history reads go to the loopback when a token exists, and answer an
 * explicit unavailable denial when the engine is cold or unreachable, because no kaizen.py command reads
 * session lists, event pages, or model I/O.
 *
 * The persisted capability snapshot is the one kaizen.py read: the `capability-snapshot` stdin
 * subcommand answers the session/capabilities wire shape with zero processes started. Mutations
 * (rating/prune/turn/steer/interrupt/approve/start) are never routed here; they are loopback-only and
 * trigger engine ensure/spawn at the call site.
 */

import { DaemonUnreachable, LoopbackResponse, request } from "./protocol";
import { kaizenStdinCommand } from "./kaizenCli";

/** Injected dependencies keep the module vscode-free and node:test-fakeable. */
export interface SessionReadDeps {
  /** Resolved kaizenRoot (loopback root, kaizen.py location, CLI cwd). */
  kaizenRoot: string;
  /** Resolved interpreter path for the capability snapshot's CLI read. */
  python(): string;
  /** True only when a control.token is present (loopback may be live). */
  hasToken(): boolean;
  /** Optional loopback injection; explicit reads answer unavailable on loss, automatic polls propagate it. */
  loopback?: (op: string, args: Record<string, unknown>, timeoutMs?: number) => Promise<LoopbackResponse>;
  /** Optional stdin-read injection (defaults to kaizenCli.kaizenStdinCommand). */
  stdinRead?: typeof kaizenStdinCommand;
}

const READ_TIMEOUT_MS = 10_000;

/**
 * The answer a user-initiated read gets while the engine is cold or unreachable, because no kaizen.py
 * command reads session lists, event pages, or model I/O.
 */
function engineReadUnavailable(op: string): Record<string, unknown> {
  return {
    status: "DENIED",
    code: "DENIED_ENGINE_READ_UNAVAILABLE",
    message: `${op} is read only through the running Kaizen engine; start the engine and retry.`,
  };
}

/**
 * Read client returning loopback-identical shapes while keeping automatic polling process-free.
 */
export class SessionReadClient {
  constructor(private readonly deps: SessionReadDeps) {}

  /** Automatic session-list poll. Absence or loss of loopback is an ordinary cold-state error. */
  pollList(args: { controller?: "kaizen_controlled" | "externally_controlled"; limit?: number; clientRequestId?: string } = {}): Promise<Record<string, unknown>> {
    const loopbackArgs = {
      ...(args.controller ? { controller: args.controller } : {}),
      ...(typeof args.limit === "number" ? { limit: args.limit } : {}),
      ...(args.clientRequestId ? { client_request_id: args.clientRequestId } : {}),
    };
    return this.poll("session/list", loopbackArgs);
  }

  /**
   * Explicit history-list read: the loopback when a token exists, the unavailable answer when the engine
   * is cold or unreachable. Automatic callers use pollList instead.
   */
  list(args: { controller?: "kaizen_controlled" | "externally_controlled"; limit?: number; clientRequestId?: string } = {}): Promise<Record<string, unknown>> {
    const loopbackArgs = {
      ...(args.controller ? { controller: args.controller } : {}),
      ...(typeof args.limit === "number" ? { limit: args.limit } : {}),
      ...(args.clientRequestId ? { client_request_id: args.clientRequestId } : {}),
    };
    return this.route("session/list", loopbackArgs);
  }

  /** Automatic harness status poll; never falls back to the CLI. */
  pollHarnessStatus(): Promise<Record<string, unknown>> {
    return this.poll("harness/status", {});
  }

  /** Automatic session timeline poll; never falls back to the CLI. */
  pollTimeline(sessionId: string): Promise<Record<string, unknown>> {
    return this.poll("session/timeline", { session_id: sessionId });
  }

  /** One durable event page from the loopback, which may expose live state; same routing as list. */
  eventsOnce(agentRunId: string, since = 0, limit = 500): Promise<Record<string, unknown>> {
    const loopbackArgs = { agent_run_id: agentRunId, since, wait: 0, limit };
    return this.route("session/events", loopbackArgs);
  }

  /**
   * Persisted capability catalog for daemon-less composer hydration. After an extension reinstall or
   * reload the memento cache is gone and no daemon is running, yet capability_snapshots still holds the
   * discovered engines. The caller has already attempted the live session/capabilities path, so this reads
   * the persisted snapshot through the `capability-snapshot` stdin subcommand without repeating it. It
   * answers the SAME wire shape session/capabilities serves. The workspace-root key is casing-normalized on
   * the read side.
   */
  capabilitiesSnapshot(workspaceRoot: string): Promise<Record<string, unknown>> {
    return this.stdinRead("capability-snapshot", { workspace_root: workspaceRoot });
  }

  /** Model-I/O history page for the audit browse path; same routing as list. */
  modelIo(agentRunId: string, afterId?: string, limit = 100): Promise<Record<string, unknown>> {
    const loopbackArgs: Record<string, unknown> = { agent_run_id: agentRunId, limit, ...(afterId ? { after_id: afterId } : {}) };
    return this.route("session/model-io", loopbackArgs);
  }

  /** One indexed model-I/O payload chunk for the audit browse path; same routing as list. */
  modelIoChunk(agentRunId: string, modelIoId: string, index: number): Promise<Record<string, unknown>> {
    const loopbackArgs = { agent_run_id: agentRunId, model_io_id: modelIoId, index };
    return this.route("session/model-io", loopbackArgs);
  }

  /** The loopback when a token exists; the unavailable answer with no token or an unreachable engine. */
  private async route(op: string, loopbackArgs: Record<string, unknown>): Promise<Record<string, unknown>> {
    if (this.deps.hasToken()) {
      try {
        // Every reply, a structured DENIED included, is the engine's answer: no other path serves this read.
        return await this.loopback(op, loopbackArgs);
      } catch (error) {
        if (!(error instanceof DaemonUnreachable)) throw error;
      }
    }
    return engineReadUnavailable(op);
  }

  /** Loopback-only automatic read: no token and transport loss both fail without any kaizen.py read. */
  private poll(op: string, args: Record<string, unknown>): Promise<Record<string, unknown>> {
    if (!this.deps.hasToken()) {
      return Promise.reject(new DaemonUnreachable("automatic session poll requires a live loopback token"));
    }
    return this.loopback(op, args);
  }

  private loopback(op: string, args: Record<string, unknown>): Promise<LoopbackResponse> {
    return (this.deps.loopback ?? ((operation, requestArgs, timeoutMs) => request(this.deps.kaizenRoot, operation, requestArgs, timeoutMs)))(op, args, READ_TIMEOUT_MS);
  }

  private stdinRead(subcommand: string, request: Record<string, unknown>): Promise<Record<string, unknown>> {
    return (this.deps.stdinRead ?? kaizenStdinCommand)(this.deps.kaizenRoot, this.deps.python(), subcommand, request);
  }
}
