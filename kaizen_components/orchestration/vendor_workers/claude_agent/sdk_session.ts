/** Bounded Claude Agent SDK input, query lifecycle, catalog normalization, and message projection. */

import { randomUUID } from "node:crypto";
import { join } from "node:path";

import {
  query,
  type Query,
  type SDKMessage,
  type SDKUserMessage,
} from "@anthropic-ai/claude-agent-sdk";

import {
  IDENTIFIER,
  ProtocolFailure,
  objectValue,
  stringValue,
  type JsonObject,
} from "./protocol.js";

export type Effort = string;

export interface ModelEntry {
  id: string;
  label: string;
  description: string;
  reasoning_efforts: Effort[];
  supports_adaptive_thinking: boolean;
  supports_fast_mode: boolean;
}

export interface NormalizedSdkMessage {
  message: SDKMessage & JsonObject;
  sourceId: string;
  sdkType: string;
  sdkSubtype?: string;
}

export const MAX_EFFORT_LENGTH = 64;
export const MAX_EFFORTS_PER_MODEL = 32;

type QueryOptions = NonNullable<Parameters<typeof query>[0]["options"]>;
type GovernedQueryOptions = Omit<QueryOptions, "effort" | "includePartialMessages" | "persistSession" | "stderr">
  & { effort?: Effort };

/** Single-consumer SDK input queue; pushes after closure fail closed and closure resolves every waiter. */
export class AsyncInput implements AsyncIterable<SDKUserMessage>, AsyncIterator<SDKUserMessage> {
  private readonly items: SDKUserMessage[] = [];
  private readonly waiters: Array<(value: IteratorResult<SDKUserMessage>) => void> = [];
  private closed = false;

  /** Deliver one user message to the oldest waiter or enqueue it; rejects input after session closure. */
  push(message: SDKUserMessage): void {
    if (this.closed) throw new ProtocolFailure("WORKER_DIED", "input_closed");
    const waiter = this.waiters.shift();
    if (waiter) waiter({ value: message, done: false });
    else this.items.push(message);
  }

  /** Close the queue idempotently and resolve all outstanding readers with the terminal iterator value. */
  close(): void {
    this.closed = true;
    while (this.waiters.length) this.waiters.shift()?.({ value: undefined, done: true });
  }

  /** Return the next queued SDK user message, wait for one, or report closed state. */
  async next(): Promise<IteratorResult<SDKUserMessage>> {
    const item = this.items.shift();
    if (item) return { value: item, done: false };
    if (this.closed) return { value: undefined, done: true };
    return await new Promise<IteratorResult<SDKUserMessage>>((resolveNext) => this.waiters.push(resolveNext));
  }

  /** Expose this queue as its single asynchronous iterator without allocating a second consumer state. */
  [Symbol.asyncIterator](): AsyncIterator<SDKUserMessage> {
    return this;
  }
}

let stderrSuppressed = false;

/** Replace arbitrary provider stderr prose with one process-lifetime static diagnostic line. */
export function suppressProviderStderr(): void {
  if (stderrSuppressed) return;
  stderrSuppressed = true;
  process.stderr.write("[claude-agent-sdk stderr suppressed]\n");
}

/** Build the credential-stripped SDK environment and pin all writable/cache paths beneath governed roots. */
export function sdkEnvironment(roots: { runtime: string; cache: string }): Record<string, string | undefined> {
  const blocked = /(?:CREDENTIAL|_API_KEY$|_AUTH_TOKEN$|_ACCESS_TOKEN$|_SESSION_TOKEN$|_BEARER_TOKEN$|_PASSWORD$|_SECRET$|_SECRET_KEY$|_TOKEN$)/i;
  const env: Record<string, string | undefined> = {};
  for (const [key, value] of Object.entries(process.env)) {
    const upper = key.toUpperCase();
    if (!blocked.test(key) && !upper.startsWith("OTEL_") && upper !== "SENTRY_DSN"
        && upper !== "NODE_OPTIONS" && upper !== "NODE_PATH"
        && upper !== "CLAUDE_CODE_MAX_RETRIES" && upper !== "KAIZEN_CLAUDE_PROVIDER_RETRIES") {
      env[key] = value;
    }
  }
  const temporary = join(roots.runtime, "temp");
  env.TEMP = temporary;
  env.TMP = temporary;
  env.TMPDIR = temporary;
  env.SQLITE_TMPDIR = temporary;
  env.XDG_CACHE_HOME = roots.cache;
  env.CLAUDE_AGENT_SDK_CLIENT_APP = "agent-kaizen";
  env.CLAUDE_CODE_ENABLE_TELEMETRY = "0";
  env.DISABLE_TELEMETRY = "1";
  env.DISABLE_AUTOUPDATER = "1";
  env.CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC = "1";
  env.CLAUDE_CODE_DISABLE_AUTO_MEMORY = "1";
  env.CLAUDE_CODE_IDE_SKIP_AUTO_INSTALL = "1";
  if (process.env.KAIZEN_CLAUDE_PROVIDER_RETRIES === "0") env.CLAUDE_CODE_MAX_RETRIES = "0";
  return env;
}

/** Report whether one provider effort label is an exact, nonempty, bounded string without normalization drift. */
function validEffort(value: unknown): value is Effort {
  return typeof value === "string" && value.length >= 1 && value.length <= MAX_EFFORT_LENGTH
    && value === value.trim();
}

/** Normalize the provider model catalog into the bounded host shape while preserving novel exact effort labels. */
export function sanitizeCatalog(value: unknown): ModelEntry[] {
  if (!Array.isArray(value) || value.length < 1) throw new ProtocolFailure("DENIED_MODEL_UNAVAILABLE", "models");
  const seen = new Set<string>();
  return value.map((raw, index) => {
    const entry = objectValue(raw, `models[${index}]`);
    const id = stringValue(entry.value, `models[${index}].value`, 256);
    const label = stringValue(entry.displayName, `models[${index}].displayName`, 256);
    const description = typeof entry.description === "string" ? entry.description.slice(0, 1024) : "";
    if (seen.has(id)) throw new ProtocolFailure("DENIED_MODEL_UNAVAILABLE", `models[${index}].value`);
    seen.add(id);
    const rawEfforts = entry.supportedEffortLevels ?? [];
    if (!Array.isArray(rawEfforts) || rawEfforts.length > MAX_EFFORTS_PER_MODEL
        || rawEfforts.some((item) => !validEffort(item))) {
      throw new ProtocolFailure("DENIED_MODEL_UNAVAILABLE", `models[${index}].supportedEffortLevels`);
    }
    const efforts = [...new Set(rawEfforts)] as Effort[];
    if (efforts.length !== rawEfforts.length) {
      throw new ProtocolFailure("DENIED_MODEL_UNAVAILABLE", `models[${index}].supportedEffortLevels`);
    }
    return {
      id,
      label,
      description,
      reasoning_efforts: efforts,
      supports_adaptive_thinking: entry.supportsAdaptiveThinking === true,
      supports_fast_mode: entry.supportsFastMode === true,
    };
  });
}

/** Normalize one SDK message's journal identity and metadata without copying or exposing provider prose. */
export function normalizeSdkMessage(sdkMessage: SDKMessage): NormalizedSdkMessage {
  const message = sdkMessage as SDKMessage & JsonObject;
  const sourceId = typeof message.uuid === "string" && IDENTIFIER.test(message.uuid)
    ? `sdk-${message.uuid}`.slice(0, 128)
    : `sdk-${randomUUID()}`;
  return {
    message,
    sourceId,
    sdkType: typeof message.type === "string" ? message.type : "unknown",
    ...(typeof message.subtype === "string" ? { sdkSubtype: message.subtype } : {}),
  };
}

/** Extract text only from the exact partial-message delta envelope; all other SDK messages return undefined. */
export function extractTextDelta(message: JsonObject): string | undefined {
  if (message.type !== "stream_event") return undefined;
  const event = objectValue(message.event, "stream_event");
  if (event.type !== "content_block_delta") return undefined;
  const delta = objectValue(event.delta, "stream_event.delta");
  return delta.type === "text_delta" && typeof delta.text === "string" ? delta.text : undefined;
}

/** Start one non-persistent streaming SDK query and override all caller attempts to widen lifecycle or stderr policy. */
export function startSdkQuery(input: AsyncInput, options: GovernedQueryOptions): Query {
  return query({
    prompt: input,
    options: {
      ...options,
      includePartialMessages: true,
      persistSession: false,
      stderr: suppressProviderStderr,
    } as QueryOptions,
  });
}
