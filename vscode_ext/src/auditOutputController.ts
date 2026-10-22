/** Capability-gated Audit Output projection over lazy byte-verified model-I/O selections. */

import type { ModelIoWireEntry, VerifiedModelIoEntry } from "./conversationHistory";
import type { ApprovalView, AuditOutputSnapshot } from "./webviewProtocol";

export interface RevisionClient {
  revise?(args: { revises_model_io_id: string; edited_payload: unknown; reason: string; correlation_id?: string; turn_id?: string }): Promise<Record<string, unknown>>;
}

interface LoadedOriginal {
  id: string;
  metadataIdentity: string;
  payloadSha256: string;
  payloadBytes: number;
  payload: string;
}

interface LoadedRevision extends LoadedOriginal {
  originalId: string;
  reason: string;
}

interface SelectedRevisionProof {
  id: string;
  metadataIdentity: string;
}

/** Own per-conversation audit mode, metadata inventory, and at most one exact original/revision selection. */
export class AuditOutputController {
  private available = false;
  private reason = "Audit Output is unavailable from this daemon/runtime.";
  private readonly enabledSessions = new Set<string>();
  private metadata: readonly ModelIoWireEntry[] = [];
  private selectedOriginal: LoadedOriginal | undefined;
  private selectedRevision: LoadedRevision | undefined;
  private readonly selectedRevisions = new Map<string, SelectedRevisionProof>();

  /** Apply the selected engine's independent Audit Output capability. */
  configure(available: boolean, reason?: string): void {
    this.available = available;
    if (!available) this.enabledSessions.clear();
    this.reason = reason?.trim().slice(0, 512) || "Audit Output is unavailable from this daemon/runtime.";
  }

  /** Replace metadata authority without retaining any exact payload bytes or decoded JSON. */
  ingestMetadata(entries: readonly ModelIoWireEntry[]): void {
    this.metadata = entries.map((entry) => ({ ...entry }));
    if (this.selectedOriginal && !this.selectionStillCurrent(this.selectedOriginal)) this.selectedOriginal = undefined;
    if (this.selectedRevision && !this.selectionStillCurrent(this.selectedRevision)) this.selectedRevision = undefined;
    for (const [originalId, proof] of this.selectedRevisions) {
      if (!this.metadata.some((entry) => entry.boundary_kind === "revision" && entry.id === proof.id && modelIoMetadataIdentity(entry) === proof.metadataIdentity)) this.selectedRevisions.delete(originalId);
    }
  }

  /** Retain only the printable logical value from one exact selection; the caller discards verified bytes. */
  select(entry: VerifiedModelIoEntry): boolean {
    const current = this.metadata.find((candidate) => candidate.id === entry.id);
    if (!current || modelIoMetadataIdentity(current) !== modelIoMetadataIdentity(entry)) return false;
    if (entry.boundary_kind === "revision") {
      const body = object(entry.json);
      const originalId = bounded(body.revises_model_io_id, 128);
      const reason = exactUtf8Text(body.reason, 4_096);
      if (!originalId || !reason) return false;
      this.selectedRevision = {
        id: entry.id,
        metadataIdentity: modelIoMetadataIdentity(entry),
        originalId,
        reason,
        payload: printable(body.edited_payload),
        payloadSha256: entry.payload_sha256,
        payloadBytes: entry.payload_bytes,
      };
      this.selectedRevisions.set(originalId, { id: entry.id, metadataIdentity: modelIoMetadataIdentity(entry) });
      if (this.selectedOriginal && this.selectedOriginal.id !== originalId) this.selectedOriginal = undefined;
      return true;
    }
    this.selectedOriginal = {
      id: entry.id,
      metadataIdentity: modelIoMetadataIdentity(entry),
      payload: printable(entry.json),
      payloadSha256: entry.payload_sha256,
      payloadBytes: entry.payload_bytes,
    };
    if (this.selectedRevision && this.selectedRevision.originalId !== entry.id) this.selectedRevision = undefined;
    return true;
  }

  /** Enable or disable the explicit review mode for one durable conversation identity. */
  setEnabled(sessionId: string | undefined, enabled: boolean): boolean {
    if (!sessionId || !this.available) return false;
    if (enabled) this.enabledSessions.add(sessionId);
    else this.enabledSessions.delete(sessionId);
    return true;
  }

  /** Return whether explicit Audit Output mode is active for this durable conversation. */
  isEnabled(sessionId: string | undefined): boolean { return !!sessionId && this.enabledSessions.has(sessionId); }

  /** Prove a reference points at the currently selected, exact, committed callback input. */
  originalAvailable(originalId: string): boolean {
    return this.selectedOriginal?.id === originalId && this.metadata.some((entry) => entry.id === originalId && entry.boundary_kind === "callback_input" && entry.delivery_state === "committed");
  }

  /** Return the latest immutable revision explicitly selected for later approval. */
  selectedRevisionFor(originalId: string): string | undefined { return this.selectedRevisions.get(originalId)?.id; }

  /** Return payload-safe metadata cards and only the currently loaded exact values. */
  snapshot(sessionId?: string, approvals: readonly ApprovalView[] = []): AuditOutputSnapshot {
    const loadedRevision = this.selectedRevision;
    const items = this.metadata.flatMap((entry) => {
      if (entry.boundary_kind === "revision" || (entry.delivery_state !== "committed" && entry.delivery_state !== "accepted")) return [];
      const loaded = this.selectedOriginal?.id === entry.id;
      return [{
        id: entry.id,
        createdAt: entry.created_at,
        boundaryKind: entry.boundary_kind,
        direction: entry.direction,
        origin: entry.direction === "inbound" ? "provider-original" as const : "kaizen-original" as const,
        payloadSha256: entry.payload_sha256,
        payloadBytes: entry.payload_bytes,
        loaded,
        ...(loaded ? { payload: this.selectedOriginal?.payload } : {}),
        revisions: loadedRevision?.originalId === entry.id ? [{
          id: loadedRevision.id,
          reason: loadedRevision.reason,
          payload: loadedRevision.payload,
          payloadSha256: loadedRevision.payloadSha256,
          payloadBytes: loadedRevision.payloadBytes,
          loaded: true,
        }] : [],
      }];
    });
    const revisionItems = this.metadata.filter((entry) => entry.boundary_kind === "revision").map((entry) => {
      const loaded = loadedRevision?.id === entry.id;
      return {
        id: entry.id,
        createdAt: entry.created_at,
        payloadSha256: entry.payload_sha256,
        payloadBytes: entry.payload_bytes,
        loaded,
        ...(loaded ? { originalId: loadedRevision.originalId, reason: loadedRevision.reason, payload: loadedRevision.payload } : {}),
      };
    });
    return {
      available: this.available,
      enabled: !!sessionId && this.enabledSessions.has(sessionId),
      ...(!this.available ? { reason: this.reason } : {}),
      items,
      revisionItems,
      pendingGates: this.isEnabled(sessionId) ? approvals.filter((approval) => approval.status === "pending").map((approval) => {
        const referenced = approval.audit?.originalModelIoId;
        const metadataAvailable = !!referenced && this.metadata.some((entry) => entry.id === referenced && entry.boundary_kind === "callback_input" && entry.delivery_state === "committed");
        return {
          correlationId: approval.correlationId,
          agentRunId: approval.agentRunId,
          summary: approval.summary,
          ...(metadataAvailable ? {
            originalId: referenced,
            payloadLoaded: this.originalAvailable(referenced),
            ...(this.selectedRevisions.get(referenced) ? { selectedRevisionId: this.selectedRevisions.get(referenced)?.id } : {}),
          } : {
            unavailableReason: referenced ? "The referenced committed callback_input metadata is unavailable; approval remains blocked." : "The approval lacks a reference-only Audit Output body; approval remains blocked.",
          }),
        };
      }) : [],
    };
  }

  /** Record one edited JSON-compatible copy through the immutable revision route. */
  async revise(client: RevisionClient, originalId: string, editedPayload: unknown, reason: string, correlationId?: string): Promise<Record<string, unknown>> {
    if (!this.available || !client.revise) return { status: "DENIED", code: "DENIED_AUDIT_OUTPUT_UNAVAILABLE", message: this.reason };
    if (!exactUtf8Text(reason, 4_096)) return { status: "DENIED", code: "DENIED_REVISION_REASON", message: "A revision reason of at most 4096 UTF-8 bytes is required." };
    if (!this.originalAvailable(originalId)) return { status: "DENIED", code: "DENIED_MODEL_IO_NOT_FOUND", message: "Load and verify the exact original before editing." };
    return client.revise({ revises_model_io_id: originalId, edited_payload: editedPayload, reason, ...(correlationId ? { correlation_id: correlationId } : {}) });
  }

  private selectionStillCurrent(selection: LoadedOriginal): boolean {
    return this.metadata.some((entry) => entry.id === selection.id && modelIoMetadataIdentity(entry) === selection.metadataIdentity);
  }
}

/** Build an exact payload-free identity for one immutable model-I/O occurrence. */
function modelIoMetadataIdentity(entry: ModelIoWireEntry): string {
  return JSON.stringify([entry.id, entry.created_at, entry.session_id, entry.agent_run_id, entry.turn_id ?? null, entry.direction, entry.boundary_kind, entry.payload_format, entry.payload_sha256, entry.payload_bytes, entry.delivery_state]);
}

/** Serialize a selected logical value for inert textarea/pre rendering. */
function printable(value: unknown): string {
  try {
    const encoded = JSON.stringify(value);
    return typeof encoded === "string" ? encoded : "null";
  } catch { return "[unrenderable payload]"; }
}

/** Narrow an unknown value to a plain record. */
function object(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

/** Return a bounded trimmed string. */
function bounded(value: unknown, maximum: number): string | undefined {
  return typeof value === "string" && value.trim() ? [...value.trim()].slice(0, maximum).join("") : undefined;
}

/** Return exact nonempty UTF-8 text only when it fits the byte contract. */
function exactUtf8Text(value: unknown, maximumBytes: number): string | undefined {
  if (typeof value !== "string" || !value.trim() || value.includes("\0") || Buffer.byteLength(value, "utf8") > maximumBytes) return undefined;
  for (let index = 0; index < value.length; index += 1) {
    const code = value.charCodeAt(index);
    if (code >= 0xd800 && code <= 0xdbff) {
      const next = value.charCodeAt(index + 1);
      if (next < 0xdc00 || next > 0xdfff) return undefined;
      index += 1;
    } else if (code >= 0xdc00 && code <= 0xdfff) return undefined;
  }
  return value;
}
