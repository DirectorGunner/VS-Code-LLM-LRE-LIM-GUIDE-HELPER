/** Ordered in-memory 192 KiB model-I/O chunk transport with exact replay, hash, size, and DB-ACK checks. */

import { createHash } from "node:crypto";

export const JOURNAL_CHUNK_BYTES = 192 * 1024;
export const MAX_JOURNAL_PAYLOAD_BYTES = 32 * 1024 * 1024;
const IDENTIFIER = /^[A-Za-z0-9._:-]{1,128}$/;
const SHA256 = /^[0-9a-f]{64}$/;
const BOUNDARIES = new Set([
  "query_configuration", "user_message", "sdk_message", "callback_input", "callback_output",
  "control_request", "control_result",
]);

export type JournalBoundary =
  | "query_configuration" | "user_message" | "sdk_message" | "callback_input"
  | "callback_output" | "control_request" | "control_result";

export interface ModelIOChunk {
  type: "model_io_chunk";
  transfer_id: string;
  index: number;
  count: number;
  payload_bytes: number;
  payload_sha256: string;
  data_b64: string;
}

export interface JournalChunkBody {
  boundary_kind: JournalBoundary;
  source_event_id: string;
  chunk: ModelIOChunk;
}

export interface ModelIOAck {
  type: "model_io_ack";
  model_io_id: string;
  payload_sha256: string;
  payload_bytes: number;
  delivery_state: "committed";
}

interface JournalState {
  boundaryKind: JournalBoundary;
  sourceEventId: string;
  payloadBytes: number;
  payloadSha256: string;
  count: number;
  chunks: Buffer[];
}

interface CompletedJournal {
  state: JournalState;
  payload: Buffer;
}

/** Fail-closed journal error with stable host-visible code and field. */
export class JournalFailure extends Error {
  /** Create a stable journal denial without exposing payload or provider text. */
  constructor(readonly code = "DENIED_WORKER_PROTOCOL", readonly field = "journal") {
    super(`${code}: ${field}`);
  }
}

/** Serialize one complete SDK-visible value before any projection, action, callback resolution, or reuse. */
export function serializeJournal(value: unknown): Buffer {
  let encoded: string;
  try {
    encoded = JSON.stringify(value);
  } catch {
    throw new JournalFailure("DENIED_WORKER_PROTOCOL", "journal.payload");
  }
  if (encoded === undefined) throw new JournalFailure("DENIED_WORKER_PROTOCOL", "journal.payload");
  const payload = Buffer.from(encoded, "utf8");
  if (payload.length > MAX_JOURNAL_PAYLOAD_BYTES) {
    throw new JournalFailure("DENIED_WORKER_OVERSIZE", "journal.payload_bytes");
  }
  return payload;
}

/** Split exact bytes into the frozen core model_io_chunk shape plus worker boundary metadata. */
export function journalChunkBodies(
  payload: Buffer,
  transferId: string,
  boundaryKind: JournalBoundary,
  sourceEventId: string,
): JournalChunkBody[] {
  if (!Buffer.isBuffer(payload) || payload.length > MAX_JOURNAL_PAYLOAD_BYTES) {
    throw new JournalFailure("DENIED_WORKER_OVERSIZE", "journal.payload");
  }
  if (!IDENTIFIER.test(transferId)) throw new JournalFailure("DENIED_WORKER_PROTOCOL", "transfer_id");
  if (!IDENTIFIER.test(sourceEventId)) throw new JournalFailure("DENIED_WORKER_PROTOCOL", "source_event_id");
  if (!BOUNDARIES.has(boundaryKind)) throw new JournalFailure("DENIED_WORKER_PROTOCOL", "boundary_kind");
  const payloadSha256 = createHash("sha256").update(payload).digest("hex");
  const chunks: Buffer[] = [];
  for (let index = 0; index < payload.length; index += JOURNAL_CHUNK_BYTES) {
    chunks.push(payload.subarray(index, index + JOURNAL_CHUNK_BYTES));
  }
  if (chunks.length === 0) chunks.push(Buffer.alloc(0));
  return chunks.map((chunk, index) => ({
    boundary_kind: boundaryKind,
    source_event_id: sourceEventId,
    chunk: {
      type: "model_io_chunk",
      transfer_id: transferId,
      index,
      count: chunks.length,
      payload_bytes: payload.length,
      payload_sha256: payloadSha256,
      data_b64: chunk.toString("base64"),
    },
  }));
}

/** Require one non-null object for strict journal shape validation. */
function objectValue(value: unknown, field: string): Record<string, unknown> {
  if (value === null || typeof value !== "object" || Array.isArray(value)) {
    throw new JournalFailure("DENIED_WORKER_PROTOCOL", field);
  }
  return value as Record<string, unknown>;
}

/** Require an integer inside the inclusive journal bound or fail on the named field. */
function integerValue(value: unknown, field: string, minimum: number, maximum: number): number {
  if (!Number.isInteger(value) || (value as number) < minimum || (value as number) > maximum) {
    throw new JournalFailure("DENIED_WORKER_PROTOCOL", field);
  }
  return value as number;
}

/** Reject missing or additional journal keys before interpreting any member. */
function exactKeys(value: Record<string, unknown>, keys: readonly string[], field: string): void {
  if (Object.keys(value).length !== keys.length || Object.keys(value).some((key) => !keys.includes(key))) {
    throw new JournalFailure("DENIED_WORKER_PROTOCOL", field);
  }
}

/** Decode canonical base64 only, rejecting alternate encodings and malformed padding. */
function decodeBase64(value: unknown): Buffer {
  if (typeof value !== "string" || value.length % 4 !== 0 || !/^(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?$/.test(value)) {
    throw new JournalFailure("DENIED_WORKER_PROTOCOL", "data_b64");
  }
  const decoded = Buffer.from(value, "base64");
  if (decoded.toString("base64") !== value) throw new JournalFailure("DENIED_WORKER_PROTOCOL", "data_b64");
  return decoded;
}

/** Validate one outer journal body and its exact core model_io_chunk member. */
export function validateJournalChunk(value: unknown): { body: JournalChunkBody; raw: Buffer } {
  const outer = objectValue(value, "journal.chunk");
  exactKeys(outer, ["boundary_kind", "source_event_id", "chunk"], "journal.chunk");
  if (typeof outer.boundary_kind !== "string" || !BOUNDARIES.has(outer.boundary_kind)) {
    throw new JournalFailure("DENIED_WORKER_PROTOCOL", "boundary_kind");
  }
  if (typeof outer.source_event_id !== "string" || !IDENTIFIER.test(outer.source_event_id)) {
    throw new JournalFailure("DENIED_WORKER_PROTOCOL", "source_event_id");
  }
  const rawChunk = objectValue(outer.chunk, "journal.chunk");
  exactKeys(rawChunk, ["type", "transfer_id", "index", "count", "payload_bytes", "payload_sha256", "data_b64"], "journal.chunk");
  if (rawChunk.type !== "model_io_chunk" || typeof rawChunk.transfer_id !== "string" || !IDENTIFIER.test(rawChunk.transfer_id)) {
    throw new JournalFailure("DENIED_WORKER_PROTOCOL", "transfer_id");
  }
  if (typeof rawChunk.payload_sha256 !== "string" || !SHA256.test(rawChunk.payload_sha256)) {
    throw new JournalFailure("DENIED_WORKER_PROTOCOL", "payload_sha256");
  }
  const payloadBytes = integerValue(rawChunk.payload_bytes, "payload_bytes", 0, MAX_JOURNAL_PAYLOAD_BYTES);
  const maximumCount = Math.ceil(MAX_JOURNAL_PAYLOAD_BYTES / JOURNAL_CHUNK_BYTES);
  const count = integerValue(rawChunk.count, "count", 1, maximumCount);
  const index = integerValue(rawChunk.index, "index", 0, count - 1);
  const expectedCount = Math.max(1, Math.ceil(payloadBytes / JOURNAL_CHUNK_BYTES));
  if (count !== expectedCount) throw new JournalFailure("DENIED_MODEL_IO_HASH_MISMATCH", "count");
  const raw = decodeBase64(rawChunk.data_b64);
  const expectedBytes = index < count - 1 ? JOURNAL_CHUNK_BYTES : payloadBytes - JOURNAL_CHUNK_BYTES * (count - 1);
  if (raw.length !== expectedBytes) throw new JournalFailure("DENIED_MODEL_IO_HASH_MISMATCH", "data_b64");
  return {
    body: {
      boundary_kind: outer.boundary_kind as JournalBoundary,
      source_event_id: outer.source_event_id,
      chunk: {
        type: "model_io_chunk",
        transfer_id: rawChunk.transfer_id,
        index,
        count,
        payload_bytes: payloadBytes,
        payload_sha256: rawChunk.payload_sha256,
        data_b64: rawChunk.data_b64 as string,
      },
    },
    raw,
  };
}

/** Assemble strict chunks in arrival order and retain completed bytes until one consuming operation removes them. */
export class JournalReceiver {
  private readonly active = new Map<string, JournalState>();
  private readonly complete = new Map<string, CompletedJournal>();

  /** Accept the next exact chunk, reject divergent replay/order, and retain verified completed bytes. */
  accept(value: unknown): { transferId: string; complete: boolean; payload?: Buffer } {
    const { body, raw } = validateJournalChunk(value);
    const chunk = body.chunk;
    const existing = this.complete.get(chunk.transfer_id);
    if (existing) {
      const expected = existing.state.chunks[chunk.index];
      if (!this.sameMetadata(existing.state, body) || !expected?.equals(raw)) {
        throw new JournalFailure("DENIED_MODEL_IO_REPLAY_MISMATCH", "journal.replay");
      }
      return { transferId: chunk.transfer_id, complete: chunk.index === chunk.count - 1,
        ...(chunk.index === chunk.count - 1 ? { payload: existing.payload } : {}) };
    }
    let state = this.active.get(chunk.transfer_id);
    if (!state) {
      if (chunk.index !== 0) throw new JournalFailure("DENIED_MODEL_IO_CHUNK_ORDER", "index");
      state = {
        boundaryKind: body.boundary_kind,
        sourceEventId: body.source_event_id,
        payloadBytes: chunk.payload_bytes,
        payloadSha256: chunk.payload_sha256,
        count: chunk.count,
        chunks: [],
      };
      this.active.set(chunk.transfer_id, state);
    } else if (!this.sameMetadata(state, body)) {
      throw new JournalFailure("DENIED_MODEL_IO_REPLAY_MISMATCH", "journal.metadata");
    }
    if (chunk.index !== state.chunks.length) throw new JournalFailure("DENIED_MODEL_IO_CHUNK_ORDER", "index");
    state.chunks.push(raw);
    if (state.chunks.length < state.count) return { transferId: chunk.transfer_id, complete: false };
    const payload = Buffer.concat(state.chunks);
    if (payload.length !== state.payloadBytes || createHash("sha256").update(payload).digest("hex") !== state.payloadSha256) {
      this.active.delete(chunk.transfer_id);
      throw new JournalFailure("DENIED_MODEL_IO_HASH_MISMATCH", "journal.payload");
    }
    this.active.delete(chunk.transfer_id);
    this.complete.set(chunk.transfer_id, { state, payload });
    return { transferId: chunk.transfer_id, complete: true, payload };
  }

  /** Remove and return one complete payload exactly once, denying unknown or replayed transfers. */
  consume(transferId: string): Buffer {
    if (!IDENTIFIER.test(transferId)) throw new JournalFailure("DENIED_WORKER_PROTOCOL", "transfer_id");
    const completed = this.complete.get(transferId);
    if (!completed) throw new JournalFailure("DENIED_WORKER_PROTOCOL", "transfer_id");
    this.complete.delete(transferId);
    return completed.payload;
  }

  /** Compare immutable transfer metadata before accepting a subsequent chunk or replay. */
  private sameMetadata(state: JournalState, body: JournalChunkBody): boolean {
    const chunk = body.chunk;
    return state.boundaryKind === body.boundary_kind && state.sourceEventId === body.source_event_id
      && state.payloadBytes === chunk.payload_bytes && state.payloadSha256 === chunk.payload_sha256
      && state.count === chunk.count;
  }
}

/** Validate the store ACK that releases one complete inbound SDK boundary. */
export function validateJournalAck(value: unknown, transferId: string, payload: Buffer): ModelIOAck {
  const wrapper = objectValue(value, "journal.ack");
  exactKeys(wrapper, ["transfer_id", "ack"], "journal.ack");
  if (wrapper.transfer_id !== transferId) throw new JournalFailure("DENIED_WORKER_PROTOCOL", "transfer_id");
  const ack = objectValue(wrapper.ack, "journal.ack");
  exactKeys(ack, ["type", "model_io_id", "payload_sha256", "payload_bytes", "delivery_state"], "journal.ack");
  if (ack.type !== "model_io_ack" || typeof ack.model_io_id !== "string" || !IDENTIFIER.test(ack.model_io_id)
      || ack.delivery_state !== "committed") {
    throw new JournalFailure("DENIED_WORKER_PROTOCOL", "journal.ack");
  }
  const digest = createHash("sha256").update(payload).digest("hex");
  if (ack.payload_sha256 !== digest || ack.payload_bytes !== payload.length) {
    throw new JournalFailure("DENIED_MODEL_IO_HASH_MISMATCH", "journal.ack");
  }
  return ack as unknown as ModelIOAck;
}
