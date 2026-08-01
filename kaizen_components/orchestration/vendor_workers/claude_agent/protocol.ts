/** Stable fail-closed JSONL framing and bounded value validation shared by the Claude worker modules. */

import { JournalFailure } from "./journal.js";
import { WorkflowFailure, WorkflowRelaunchFailure } from "./workflow.js";

export const PROTOCOL_VERSION = 1;
export const MAX_FRAME_BYTES = 1_048_576;
export const IDENTIFIER = /^[A-Za-z0-9._:-]{1,128}$/;
export const TURN_EVENTS = new Set([
  "turn.open", "delta", "status", "rate_limit", "tool.invoke", "tool.open", "tool.close", "turn.result",
  "compaction.event",
]);

const HOST_OPERATIONS = new Set([
  "initialize",
  "capability.probe",
  "turn.start",
  "turn.release",
  "turn.steer",
  "turn.interrupt",
  "session.close",
  "tool.result",
  "journal.put",
  "journal.ack",
  "workflow.stop",
  "workflow.capabilities",
  "compaction.result",
]);
const protocolWrite = process.stdout.write.bind(process.stdout);

export type JsonObject = Record<string, unknown>;

export interface RequestFrame {
  v: 1;
  type: "request";
  id: string;
  op: string;
  session_id?: string;
  turn_id?: string;
  body: JsonObject;
}

/** Stable denial carrying only a public protocol code and field; provider prose never crosses this boundary. */
export class ProtocolFailure extends Error {
  /** Create a stable host-visible denial without retaining provider error text. */
  constructor(readonly code = "DENIED_WORKER_PROTOCOL", readonly field = "frame") {
    super(`${code}: ${field}`);
  }
}

/** Normalize helper failures into the worker's stable denial surface, replacing all unrecognized provider failures. */
export function protocolFailure(
  error: unknown,
  fallbackCode = "DENIED_WORKER_PROTOCOL",
  fallbackField = "operation",
): ProtocolFailure {
  if (error instanceof ProtocolFailure) return error;
  if (error instanceof JournalFailure) return new ProtocolFailure(error.code, error.field);
  if (error instanceof WorkflowRelaunchFailure) return new ProtocolFailure(error.code, error.field);
  if (error instanceof WorkflowFailure) return new ProtocolFailure("DENIED_WORKFLOW_UNAVAILABLE", error.field);
  return new ProtocolFailure(fallbackCode, fallbackField);
}

/** Require a non-null JSON object, rejecting arrays and scalar values with the named protocol field. */
export function objectValue(value: unknown, field: string): JsonObject {
  if (value === null || typeof value !== "object" || Array.isArray(value)) {
    throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", field);
  }
  return value as JsonObject;
}

/** Serialize JSON with recursively sorted object keys for stable cross-runtime contract hashing. */
export function canonicalJson(value: unknown): string {
  if (value === null || typeof value !== "object") return JSON.stringify(value);
  if (Array.isArray(value)) return `[${value.map((item) => canonicalJson(item)).join(",")}]`;
  const object = value as JsonObject;
  return `{${Object.keys(object).sort().map((key) => `${JSON.stringify(key)}:${canonicalJson(object[key])}`).join(",")}}`;
}

/** Require a non-empty bounded UTF-16 string and attribute failure to the supplied protocol field. */
export function stringValue(value: unknown, field: string, max = 4096): string {
  if (typeof value !== "string" || value.length < 1 || value.length > max) {
    throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", field);
  }
  return value;
}

/** Require a protocol identifier matching the shared 128-character allowlist. */
export function idValue(value: unknown, field: string): string {
  const result = stringValue(value, field, 128);
  if (!IDENTIFIER.test(result)) throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", field);
  return result;
}

/** Require an integer inside an inclusive range and emit the caller-selected stable denial code on failure. */
export function integerValue(
  value: unknown,
  field: string,
  minimum: number,
  maximum: number,
  code = "DENIED_WORKER_PROTOCOL",
): number {
  if (!Number.isInteger(value) || (value as number) < minimum || (value as number) > maximum) {
    throw new ProtocolFailure(code, field);
  }
  return value as number;
}

/** Require an absent or empty disabled SDK surface; any discovered item fails closed as unsupported. */
export function assertDisabledSurface(value: unknown, field: string): void {
  if (value === undefined) return;
  if (!Array.isArray(value) || value.length !== 0) {
    throw new ProtocolFailure("DENIED_TOOL_UNSUPPORTED", field);
  }
}

/** Parse and validate one bounded host request frame without accepting unknown keys or operations. */
export function validateRequest(raw: string): RequestFrame {
  if (Buffer.byteLength(raw, "utf8") + 1 > MAX_FRAME_BYTES) {
    throw new ProtocolFailure("DENIED_WORKER_OVERSIZE", "frame");
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    throw new ProtocolFailure();
  }
  const frame = objectValue(parsed, "frame");
  const allowed = new Set(["v", "type", "id", "op", "session_id", "turn_id", "body"]);
  if (Object.keys(frame).some((key) => !allowed.has(key)) || frame.v !== PROTOCOL_VERSION || frame.type !== "request") {
    throw new ProtocolFailure();
  }
  const id = idValue(frame.id, "id");
  const op = stringValue(frame.op, "op", 64);
  if (!HOST_OPERATIONS.has(op)) throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "op");
  const request: RequestFrame = { v: 1, type: "request", id, op, body: objectValue(frame.body, "body") };
  if (frame.session_id !== undefined) request.session_id = idValue(frame.session_id, "session_id");
  if (frame.turn_id !== undefined) request.turn_id = idValue(frame.turn_id, "turn_id");
  if (!request.session_id) throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "session_id");
  if (["turn.start", "turn.release", "turn.steer", "turn.interrupt", "tool.result", "compaction.result"].includes(op)) {
    if (!request.turn_id) throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "turn_id");
  } else if (request.turn_id && op !== "journal.put" && op !== "journal.ack") {
    throw new ProtocolFailure("DENIED_WORKER_PROTOCOL", "turn_id");
  }
  return request;
}

/** Write exactly one bounded compact JSONL frame to captured stdout or fail before emitting partial output. */
export function sendFrame(frame: JsonObject): void {
  const encoded = `${JSON.stringify(frame)}\n`;
  if (Buffer.byteLength(encoded, "utf8") > MAX_FRAME_BYTES) {
    throw new ProtocolFailure("DENIED_WORKER_OVERSIZE", "output_frame");
  }
  protocolWrite(encoded);
}

/** Split text only at Unicode code-point boundaries so every UTF-8 chunk stays within the byte ceiling. */
export function splitUtf8(text: string, maximum: number): string[] {
  const chunks: string[] = [];
  let current = "";
  let currentBytes = 0;
  for (const point of text) {
    const pointBytes = Buffer.byteLength(point, "utf8");
    if (current && currentBytes + pointBytes > maximum) {
      chunks.push(current);
      current = "";
      currentBytes = 0;
    }
    current += point;
    currentBytes += pointBytes;
  }
  if (current) chunks.push(current);
  return chunks;
}
