/** Generation-scoped durable event pump with bounded retry and delta-before-event reconciliation. */

import type { WireEvent } from "./webviewProtocol";

export interface PumpDelta { seq: number; turn_id: string; text: string; }
export interface PumpResponse extends Record<string, unknown> { status?: unknown; }

export interface SessionEventPumpOptions {
  agentRunId: string;
  isCurrent(): boolean;
  streamingEnabled(): boolean;
  cursor(): number;
  setCursor(value: number): void;
  deltaCursor(): number;
  setDeltaCursor(value: number): void;
  request(args: Record<string, unknown>): Promise<PumpResponse>;
  retryable(error: unknown): boolean;
  responseError(response: PumpResponse): Error;
  onEvents?(events: WireEvent[], cursor: number): void;
  onDeltas?(deltas: PumpDelta[], cursor: number, dropped: boolean): void;
  onTurnState?(state: string, terminal: boolean): void;
  onTerminal?(state: string | undefined): void;
  onError?(error: Error): void;
  waitSeconds?: number;
  backoffStartMs?: number;
  backoffCapMs?: number;
}

/** Poll until generation replacement or terminal proof; retry only classified transport loss. */
export async function runSessionEventPump(options: SessionEventPumpOptions): Promise<void> {
  const waitSeconds = options.waitSeconds ?? 25;
  const backoffStart = options.backoffStartMs ?? 500;
  const backoffCap = options.backoffCapMs ?? 5_000;
  let backoff = backoffStart;
  while (options.isCurrent()) {
    let response: PumpResponse;
    try {
      const args: Record<string, unknown> = { agent_run_id: options.agentRunId, since: options.cursor(), wait: waitSeconds };
      if (options.streamingEnabled()) args.delta_since = options.deltaCursor();
      response = await options.request(args);
      if (!options.isCurrent()) return;
      if (response.status !== "OK") {
        options.onError?.(options.responseError(response));
        return;
      }
      if (response.agent_run_id !== undefined && response.agent_run_id !== options.agentRunId) {
        options.onError?.(new Error("DENIED_SESSION_EVENT_RUN_MISMATCH"));
        return;
      }
      backoff = backoffStart;
    } catch (failure) {
      if (!options.isCurrent()) return;
      const error = failure instanceof Error ? failure : new Error(String(failure));
      options.onError?.(error);
      if (!options.retryable(failure)) return;
      await delay(backoff);
      backoff = Math.min(backoff * 2, backoffCap);
      continue;
    }
    if (!options.isCurrent()) return;

    const priorCursor = options.cursor();
    const rawEvents = Array.isArray(response.events) ? response.events : [];
    if (rawEvents.some((event) => event && typeof event === "object" && typeof (event as Record<string, unknown>).agent_run_id === "string" && (event as Record<string, unknown>).agent_run_id !== options.agentRunId)) {
      options.onError?.(new Error("DENIED_SESSION_EVENT_RUN_MISMATCH"));
      return;
    }
    const events = rawEvents.filter(isWireEvent).filter((event) => event.sequence_no > priorCursor);
    const cursor = events.reduce((value, event) => Math.max(value, event.sequence_no), priorCursor);
    options.setCursor(cursor);
    const deltas = (Array.isArray(response.deltas) ? response.deltas : []).filter(isDelta);
    const deltaCursor = safeCursor(response.delta_cursor);
    const hasDeltaState = options.streamingEnabled() && (Array.isArray(response.deltas) || deltaCursor !== undefined || response.delta_dropped === true);
    if (options.streamingEnabled() && deltaCursor !== undefined) options.setDeltaCursor(Math.max(options.deltaCursor(), deltaCursor));
    if (hasDeltaState) options.onDeltas?.(deltas, options.deltaCursor(), response.delta_dropped === true);
    if (events.length) options.onEvents?.(events, cursor);
    if (typeof response.turn_state === "string") options.onTurnState?.(response.turn_state, response.terminal === true);
    if (response.terminal === true && events.length === 0) {
      options.onTerminal?.(typeof response.terminal_state === "string" ? response.terminal_state : undefined);
      return;
    }
  }
}

/** Validate one durable event occurrence before cursor use. */
function isWireEvent(value: unknown): value is WireEvent {
  return !!value && typeof value === "object" && Number.isSafeInteger((value as Record<string, unknown>).sequence_no)
    && ((value as Record<string, unknown>).sequence_no as number) >= 0 && typeof (value as Record<string, unknown>).event_kind === "string"
    && typeof (value as Record<string, unknown>).marker === "string";
}

/** Validate one ephemeral delta without allowing it to become durable authority. */
function isDelta(value: unknown): value is PumpDelta {
  return !!value && typeof value === "object" && Number.isSafeInteger((value as Record<string, unknown>).seq)
    && ((value as Record<string, unknown>).seq as number) > 0 && typeof (value as Record<string, unknown>).turn_id === "string"
    && typeof (value as Record<string, unknown>).text === "string";
}

/** Return a nonnegative safe cursor. */
function safeCursor(value: unknown): number | undefined {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0 ? value : undefined;
}

/** Yield for one bounded backoff interval. */
function delay(milliseconds: number): Promise<void> { return new Promise((resolve) => setTimeout(resolve, milliseconds)); }
