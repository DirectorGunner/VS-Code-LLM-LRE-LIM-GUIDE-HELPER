/** Last-good conversation history plus chunk-verified model-I/O transcript authority. */

import * as crypto from "node:crypto";

import { historyFromSessionList } from "./historyModel";
import type { HistorySnapshot, TranscriptMessageView } from "./webviewProtocol";

const MAX_PAYLOAD_BYTES = 32 * 1024 * 1024;
const CHUNK_BYTES = 192 * 1024;
const MAX_CHUNKS = Math.ceil(MAX_PAYLOAD_BYTES / CHUNK_BYTES);
const CHUNK_KEYS = ["count", "data_b64", "index", "payload_bytes", "payload_sha256", "transfer_id", "type"] as const;
const CHUNK_ENVELOPE_KEYS = ["agent_run_id", "chunk", "entry", "status"] as const;
const PAGE_ENVELOPE_KEYS = ["after_id", "agent_run_id", "entries", "next_after_id", "status"] as const;

export interface ModelIoWireEntry {
  id: string;
  created_at: string;
  session_id: string;
  agent_run_id: string;
  turn_id?: string;
  direction: "outbound" | "inbound" | "internal";
  boundary_kind: string;
  payload_format: "sdk-json-v1" | "revision-json-v1";
  payload_sha256: string;
  payload_bytes: number;
  delivery_state: string;
}

export interface VerifiedModelIoChunk {
  transferId: string;
  index: number;
  count: number;
  payloadBytes: number;
  payloadSha256: string;
  data: Uint8Array;
}

export interface VerifiedModelIoEntry extends ModelIoWireEntry {
  payload: Uint8Array;
  json: unknown;
}

export interface ModelIoTranscriptProjection {
  messages: TranscriptMessageView[];
  retainedBytes: number;
}

export interface ModelIoReplyAttribution {
  provider: string;
  model: string;
}

export interface VerifiedModelIoPage {
  entries: ModelIoWireEntry[];
  nextAfterId?: string;
}

/** Validate a metadata-only page and reject accidental inline payload transport. */
export function verifyModelIoMetadata(value: unknown): ModelIoWireEntry[] {
  if (!Array.isArray(value)) throw new Error("DENIED_MODEL_IO_HISTORY_INVALID");
  const entries = value.map((raw) => verifyModelIoMetadataEntry(raw));
  if (new Set(entries.map((entry) => entry.id)).size !== entries.length) throw new Error("DENIED_MODEL_IO_HISTORY_DUPLICATE");
  return entries;
}

/** Validate one exact metadata page and bind every occurrence to the requested session/run. */
export function verifyModelIoPage(value: unknown, sessionId: string, agentRunId: string, expectedAfterId?: string): VerifiedModelIoPage {
  const envelope = object(value, "DENIED_MODEL_IO_HISTORY_INVALID");
  if (Object.keys(envelope).sort().join("\0") !== [...PAGE_ENVELOPE_KEYS].sort().join("\0") || envelope.status !== "OK" || envelope.agent_run_id !== agentRunId || envelope.after_id !== (expectedAfterId ?? null)) {
    throw new Error("DENIED_MODEL_IO_HISTORY_ENVELOPE");
  }
  const entries = verifyModelIoMetadata(envelope.entries);
  if (entries.some((entry) => entry.session_id !== sessionId || entry.agent_run_id !== agentRunId)) throw new Error("DENIED_MODEL_IO_REPLAY_MISMATCH");
  const expectedNext = entries.at(-1)?.id ?? expectedAfterId;
  const nextAfterId = clean(envelope.next_after_id, 128);
  if (envelope.next_after_id !== null && !nextAfterId) throw new Error("DENIED_MODEL_IO_HISTORY_CURSOR");
  if ((envelope.next_after_id === null ? undefined : nextAfterId) !== expectedNext) throw new Error("DENIED_MODEL_IO_HISTORY_CURSOR");
  return { entries, ...(nextAfterId ? { nextAfterId } : {}) };
}

/** Validate one exact indexed chunk response against its list-page metadata. */
export function verifyModelIoChunk(metadata: ModelIoWireEntry, agentRunId: string, expectedIndex: number, value: unknown): VerifiedModelIoChunk {
  const envelope = object(value, "DENIED_MODEL_IO_CHUNK_FORMAT");
  if (Object.keys(envelope).sort().join("\0") !== [...CHUNK_ENVELOPE_KEYS].sort().join("\0") || envelope.status !== "OK" || envelope.agent_run_id !== agentRunId) {
    throw new Error("DENIED_MODEL_IO_CHUNK_FORMAT");
  }
  const echoed = verifyModelIoMetadata([envelope.entry])[0];
  if (metadataIdentity(echoed) !== metadataIdentity(metadata)) throw new Error("DENIED_MODEL_IO_REPLAY_MISMATCH");
  const frame = object(envelope.chunk, "DENIED_MODEL_IO_CHUNK_FORMAT");
  if (Object.keys(frame).sort().join("\0") !== [...CHUNK_KEYS].sort().join("\0") || frame.type !== "model_io_chunk") {
    throw new Error("DENIED_MODEL_IO_CHUNK_FORMAT");
  }
  const count = frame.count;
  const index = frame.index;
  const payloadBytes = frame.payload_bytes;
  const payloadSha256 = frame.payload_sha256;
  const transferId = frame.transfer_id;
  const encoded = frame.data_b64;
  if (transferId !== metadata.id || payloadSha256 !== metadata.payload_sha256) throw new Error("DENIED_MODEL_IO_REPLAY_MISMATCH");
  if (index !== expectedIndex) throw new Error("DENIED_MODEL_IO_CHUNK_ORDER");
  if (typeof count !== "number" || !Number.isSafeInteger(count) || count < 1 || count > MAX_CHUNKS || count !== Math.max(1, Math.ceil(metadata.payload_bytes / CHUNK_BYTES))) {
    throw new Error("DENIED_MODEL_IO_CHUNK_COUNT");
  }
  if (typeof payloadBytes !== "number" || !Number.isSafeInteger(payloadBytes) || payloadBytes !== metadata.payload_bytes) throw new Error("DENIED_MODEL_IO_CHUNK_SIZE");
  if (typeof index !== "number" || !Number.isSafeInteger(index) || index < 0 || index >= count || typeof encoded !== "string" || !strictBase64(encoded)) {
    throw new Error("DENIED_MODEL_IO_CHUNK_FORMAT");
  }
  const bytes = Buffer.from(encoded, "base64");
  const expectedBytes = index < count - 1 ? CHUNK_BYTES : payloadBytes - index * CHUNK_BYTES;
  if (bytes.byteLength !== expectedBytes) throw new Error("DENIED_MODEL_IO_CHUNK_SIZE");
  return { transferId, index, count, payloadBytes, payloadSha256, data: bytes };
}

/** Assemble one complete contiguous transfer, then verify exact bytes and UTF-8 JSON before use. */
export function assembleModelIoEntry(metadata: ModelIoWireEntry, chunks: readonly VerifiedModelIoChunk[]): VerifiedModelIoEntry {
  if (!chunks.length || chunks.length !== chunks[0].count || chunks.length > MAX_CHUNKS) throw new Error("DENIED_MODEL_IO_CHUNK_COUNT");
  for (let index = 0; index < chunks.length; index += 1) {
    const chunk = chunks[index];
    if (chunk.index !== index) throw new Error("DENIED_MODEL_IO_CHUNK_ORDER");
    if (chunk.transferId !== metadata.id || chunk.count !== chunks.length || chunk.payloadBytes !== metadata.payload_bytes || chunk.payloadSha256 !== metadata.payload_sha256) {
      throw new Error("DENIED_MODEL_IO_REPLAY_MISMATCH");
    }
  }
  const payload = Buffer.concat(chunks.map((chunk) => Buffer.from(chunk.data)));
  if (payload.byteLength !== metadata.payload_bytes || crypto.createHash("sha256").update(payload).digest("hex") !== metadata.payload_sha256) {
    throw new Error("DENIED_MODEL_IO_HISTORY_INTEGRITY");
  }
  let json: unknown;
  try { json = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(payload)); } catch { throw new Error("DENIED_MODEL_IO_HISTORY_JSON"); }
  return { ...metadata, payload, json };
}

/** Project committed user and SDK message rows to transcript text without inventing unsupported shapes. */
export function transcriptFromModelIo(entries: readonly VerifiedModelIoEntry[]): TranscriptMessageView[] {
  return entries.flatMap((entry) => {
    if (entry.delivery_state !== "committed") return [];
    if (entry.boundary_kind !== "user_message" && entry.boundary_kind !== "sdk_message") return [];
    const text = payloadText(entry.json);
    if (!text) return [];
    const role = entry.boundary_kind === "user_message" ? "user" : payloadRole(entry.json) ?? "assistant";
    return [{ role, text, source: "driven", ...(entry.turn_id ? { turnId: entry.turn_id } : {}) }];
  });
}

/** Reduce one verified occurrence to its bounded payload-free transcript projection. */
export function projectModelIoTranscript(entry: VerifiedModelIoEntry): ModelIoTranscriptProjection {
  const messages = transcriptFromModelIo([entry]);
  const retainedBytes = messages.reduce((total, message) => total + Buffer.byteLength(message.role, "utf-8") + Buffer.byteLength(message.text, "utf-8") + Buffer.byteLength(message.turnId ?? "", "utf-8"), 0);
  return { messages, retainedBytes };
}

/** Attach immutable run provenance only to reconstructed assistant replies. */
export function attributeModelIoTranscript(messages: readonly TranscriptMessageView[], attribution: ModelIoReplyAttribution | undefined): TranscriptMessageView[] {
  return messages.map((message) => message.role === "assistant" && attribution ? { ...message, ...attribution } : { ...message });
}

/** Preserve last-good legacy history across transport failures and label its authority honestly. */
export class ConversationHistoryStore {
  private value: HistorySnapshot = { entries: [], truncated: false, modelIoAuthority: "unavailable" };

  /** Replace legacy session metadata after one authoritative list response. */
  updateLegacy(response: Record<string, unknown>): void {
    this.value = {
      ...historyFromSessionList(response),
      modelIoAuthority: this.value.modelIoAuthority,
      modelIoTruncated: this.value.modelIoTruncated,
      modelIoOmittedRows: this.value.modelIoOmittedRows,
      modelIoOmittedRuns: this.value.modelIoOmittedRuns,
      modelIoRetainedRows: this.value.modelIoRetainedRows,
      modelIoRetainedBytes: this.value.modelIoRetainedBytes,
    };
  }

  /** Retain prior entries and mark them stale after a transient list failure. */
  markStale(error: Error): void {
    this.value = { ...this.value, stale: true, staleReason: error.message.slice(0, 512) };
  }

  /** Mark exact model-I/O availability independently from legacy list freshness. */
  setModelIoAuthority(authority: "available" | "unavailable" | "stale"): void {
    this.value = { ...this.value, modelIoAuthority: authority };
  }

  /** Report payload-free projection retention without conflating it with legacy list truncation. */
  setModelIoProjection(retainedRows: number, retainedBytes: number, omittedRows: number): void {
    this.value = {
      ...this.value,
      modelIoRetainedRows: retainedRows,
      modelIoRetainedBytes: retainedBytes,
      modelIoOmittedRows: omittedRows,
      modelIoTruncated: omittedRows > 0 || (this.value.modelIoOmittedRuns ?? 0) > 0,
    };
  }

  /** Report linked runs excluded by the controller's global in-memory safety bound. */
  setModelIoRunOmission(omittedRuns: number): void {
    this.value = {
      ...this.value,
      modelIoOmittedRuns: omittedRuns,
      modelIoTruncated: omittedRuns > 0 || (this.value.modelIoOmittedRows ?? 0) > 0,
    };
  }

  /** Return a defensive history snapshot with no payload bytes. */
  snapshot(): HistorySnapshot {
    return { ...this.value, entries: this.value.entries.map((entry) => ({ ...entry })) };
  }
}

/** Validate one metadata row without interpreting exact payload bytes. */
function verifyModelIoMetadataEntry(value: unknown): ModelIoWireEntry {
  const row = object(value, "DENIED_MODEL_IO_HISTORY_INVALID");
  if ("payload" in row || "payload_base64" in row) throw new Error("DENIED_MODEL_IO_INLINE_PAYLOAD");
  const id = clean(row.id, 128);
  const createdAt = clean(row.created_at, 64);
  const sessionId = clean(row.session_id, 128);
  const agentRunId = clean(row.agent_run_id, 128);
  const direction = row.direction;
  const boundaryKind = clean(row.boundary_kind, 64);
  const payloadFormat = row.payload_format;
  const payloadSha256 = clean(row.payload_sha256, 64);
  const payloadBytes = row.payload_bytes;
  const deliveryState = clean(row.delivery_state, 32);
  if (!id || !createdAt || !sessionId || !agentRunId || !boundaryKind || !deliveryState || !payloadSha256 || !/^[0-9a-f]{64}$/.test(payloadSha256)
      || (direction !== "outbound" && direction !== "inbound" && direction !== "internal")
      || (payloadFormat !== "sdk-json-v1" && payloadFormat !== "revision-json-v1")
      || typeof payloadBytes !== "number" || !Number.isSafeInteger(payloadBytes) || payloadBytes < 0 || payloadBytes > MAX_PAYLOAD_BYTES) {
    throw new Error("DENIED_MODEL_IO_HISTORY_INVALID");
  }
  const turnId = clean(row.turn_id, 128);
  return {
    id, created_at: createdAt, session_id: sessionId, agent_run_id: agentRunId,
    ...(turnId ? { turn_id: turnId } : {}), direction, boundary_kind: boundaryKind, payload_format: payloadFormat,
    payload_sha256: payloadSha256, payload_bytes: payloadBytes, delivery_state: deliveryState,
  };
}

/** Extract text from supported SDK envelope shapes without recursively harvesting unrelated fields. */
function payloadText(value: unknown): string | undefined {
  if (typeof value === "string") return value;
  if (!value || typeof value !== "object" || Array.isArray(value)) return undefined;
  const row = value as Record<string, unknown>;
  for (const candidate of [row.prompt, row.text, row.content]) {
    if (typeof candidate === "string" && candidate) return candidate;
    if (Array.isArray(candidate)) {
      const parts = candidate.flatMap((part) => part && typeof part === "object" && typeof (part as Record<string, unknown>).text === "string"
        ? [(part as Record<string, unknown>).text as string] : []);
      if (parts.length) return parts.join("");
    }
  }
  if (row.message && typeof row.message === "object" && !Array.isArray(row.message)) return payloadText(row.message);
  return undefined;
}

/** Read an explicit supported role only; unknown SDK message roles remain assistant. */
function payloadRole(value: unknown): "user" | "assistant" | "system" | undefined {
  if (!value || typeof value !== "object" || Array.isArray(value)) return undefined;
  const role = (value as Record<string, unknown>).role;
  return role === "user" || role === "assistant" || role === "system" ? role : undefined;
}

/** Build a deterministic identity for list/chunk metadata comparison. */
function metadataIdentity(value: ModelIoWireEntry): string {
  return JSON.stringify([value.id, value.created_at, value.session_id ?? null, value.agent_run_id ?? null, value.turn_id ?? null, value.direction, value.boundary_kind, value.payload_format, value.payload_sha256, value.payload_bytes, value.delivery_state]);
}

/** Require canonical RFC 4648 base64 text, including empty payload chunks. */
function strictBase64(value: string): boolean {
  return /^(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?$/.test(value) && Buffer.from(value, "base64").toString("base64") === value;
}

/** Narrow an unknown value to a plain object or fail with the requested denial code. */
function object(value: unknown, code: string): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error(code);
  return value as Record<string, unknown>;
}

/** Trim one bounded optional metadata string. */
function clean(value: unknown, maximum: number): string | undefined {
  return typeof value === "string" && value.trim() && value.trim().length <= maximum ? value.trim() : undefined;
}
