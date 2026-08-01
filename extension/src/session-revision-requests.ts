/** Immutable model-I/O and workflow revision request builders. */

import * as crypto from "node:crypto";

import { LoopbackResponse, MAX_LINE_BYTES } from "./protocol";
import { canonicalRevisionJson, validUtf8Text } from "./capability-normalization";

const CONTROL_TIMEOUT_MS = 10_000;
const REVISION_CHUNK_BYTES = 192 * 1024;
const REVISION_MAX_BYTES = 32 * 1024 * 1024;
const REVISION_INLINE_BYTES = Math.floor(MAX_LINE_BYTES * 0.75);

export interface ModelIoRevision {
  revises_model_io_id: string;
  edited_payload: unknown;
  reason: string;
  correlation_id?: string;
  turn_id?: string;
}

type Request = (args: Record<string, unknown>) => Promise<LoopbackResponse>;

/** Commit one revision inline or through exact acknowledged chunks. */
export async function reviseModelIo(
  args: ModelIoRevision,
  agentRunId: string | null,
  control: Request,
  request: (args: Record<string, unknown>, timeoutMs: number) => Promise<LoopbackResponse>,
): Promise<LoopbackResponse> {
  if (agentRunId === null) return { status: "ERROR", code: "NO_ACTIVE_RUN" };
  if (!validUtf8Text(args.reason, 4_096)) return { status: "DENIED", code: "DENIED_REVISION_REASON" };
  let payload: Buffer;
  try {
    payload = Buffer.from(canonicalRevisionJson(args.edited_payload), "utf-8");
  } catch {
    return { status: "DENIED", code: "DENIED_MODEL_IO_SERIALIZATION" };
  }
  if (payload.byteLength <= REVISION_INLINE_BYTES) return control({ ...args });
  if (payload.byteLength > REVISION_MAX_BYTES) return { status: "DENIED", code: "DENIED_MODEL_IO_CHUNK_SIZE" };

  const transferId = crypto.randomUUID();
  const count = Math.max(1, Math.ceil(payload.byteLength / REVISION_CHUNK_BYTES));
  const payloadSha256 = crypto.createHash("sha256").update(payload).digest("hex");
  for (let index = 0; index < count; index += 1) {
    const part = payload.subarray(index * REVISION_CHUNK_BYTES, Math.min(payload.byteLength, (index + 1) * REVISION_CHUNK_BYTES));
    const frame = {
      agent_run_id: agentRunId,
      revises_model_io_id: args.revises_model_io_id,
      reason: args.reason,
      transfer_id: transferId,
      index,
      count,
      payload_bytes: payload.byteLength,
      payload_sha256: payloadSha256,
      data_b64: part.toString("base64"),
      ...(args.turn_id ? { turn_id: args.turn_id } : {}),
      ...(args.correlation_id ? { correlation_id: args.correlation_id } : {}),
    };
    let response: LoopbackResponse;
    try {
      response = await request(frame, CONTROL_TIMEOUT_MS);
    } catch {
      response = await request(frame, CONTROL_TIMEOUT_MS);
    }
    if (response.status !== "OK") return response;
    const final = index + 1 === count;
    if (response.transfer_id !== transferId || response.next_index !== index + 1 || response.complete !== final) {
      return { status: "DENIED", code: "DENIED_MODEL_IO_ACK_MISMATCH" };
    }
    if (final) return response;
  }
  return { status: "DENIED", code: "DENIED_MODEL_IO_ACK_MISMATCH" };
}

/** Validate and build one immutable workflow revision request. */
export function reviseWorkflow(
  workflowId: string,
  source: string,
  reason: string,
  revisionRoute: "save" | "edit",
  expectedSourceRevisionId: string | undefined,
  control: Request,
): Promise<LoopbackResponse> {
  if (!validUtf8Text(source, 4 * 1024 * 1024)) {
    return Promise.resolve({ status: "DENIED", code: "DENIED_WORKFLOW_SOURCE_TOO_LARGE" });
  }
  if (!validUtf8Text(reason, 4_096)) {
    return Promise.resolve({ status: "DENIED", code: "DENIED_REVISION_REASON" });
  }
  return control({
    workflow_id: workflowId,
    source,
    reason,
    revision_route: revisionRoute,
    expected_source_revision_id: expectedSourceRevisionId ?? null,
  });
}
