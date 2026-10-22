/** Authoritative model-I/O metadata, bounded transcript projection, and Audit Output selection loading. */

import { AuditOutputController } from "./auditOutputController";
import {
  assembleModelIoEntry,
  attributeModelIoTranscript,
  ConversationHistoryStore,
  ModelIoReplyAttribution,
  ModelIoWireEntry,
  projectModelIoTranscript,
  VerifiedModelIoChunk,
  VerifiedModelIoEntry,
  verifyModelIoChunk,
  verifyModelIoPage,
} from "./conversationHistory";
import { ActiveConversation, cleanOptional, errorText, MODEL_IO_LINKED_RUNS } from "./conversationControllerSupport";
import type { TranscriptMessageView } from "./webviewProtocol";

const MODEL_IO_TRANSCRIPT_ROWS = 2_000;
const MODEL_IO_TRANSCRIPT_BYTES = 8 * 1024 * 1024;

interface RetainedModelIoProjection {
  payloadSha256: string;
  payloadBytes: number;
  messages: TranscriptMessageView[];
  retainedBytes: number;
}

export interface ModelIoReadPort {
  modelIo?(agentRunId: string, afterId?: string, limit?: number): Promise<Record<string, unknown>>;
  modelIoChunk?(agentRunId: string, modelIoId: string, index: number): Promise<Record<string, unknown>>;
}

interface ModelIoHost {
  active(): ActiveConversation | null;
  readClient(): ModelIoReadPort;
  banner(): { message: string; code?: string } | undefined;
  setBanner(value: { message: string; code?: string } | undefined): void;
  denyLocal(message: string, code: string): void;
  mergeContinuationNotice(notice: { runsOmitted: number }): void;
  broadcast(): void;
}

/** Own mutable model-I/O caches independently from conversation lifecycle and renderer coordination. */
export class ConversationModelIo {
  private readonly metadataByRun = new Map<string, Map<string, ModelIoWireEntry>>();
  private readonly projections = new Map<string, RetainedModelIoProjection>();
  private readonly runAttributions = new Map<string, ModelIoReplyAttribution>();
  private runIds: string[] = [];
  private omittedRuns = 0;
  private transcript: TranscriptMessageView[] = [];
  private refreshPromise: Promise<void> | undefined;
  private refreshRequested = false;
  private generation = 0;

  constructor(
    private readonly history: ConversationHistoryStore,
    private readonly audit: AuditOutputController,
    private readonly host: ModelIoHost,
  ) {}

  /** Return a defensive copy of the currently verified transcript projection for renderer snapshots. */
  snapshotTranscript(): TranscriptMessageView[] {
    return this.transcript.map((message) => ({ ...message }));
  }

  /** Coalesce concurrent refresh requests and schedule one follow-up refresh when authority changed mid-flight. */
  refresh(): Promise<void> {
    if (this.refreshPromise) {
      this.refreshRequested = true;
      return this.refreshPromise;
    }
    this.refreshRequested = false;
    const operation = this.refreshNow().finally(() => {
      if (this.refreshPromise !== operation) return;
      this.refreshPromise = undefined;
      if (this.refreshRequested) {
        this.refreshRequested = false;
        void this.refresh();
      }
    });
    this.refreshPromise = operation;
    return operation;
  }

  /** Boundedly refetch every linked run so mutable delivery transitions and prior-leg history stay current. */
  private async refreshNow(): Promise<void> {
    const active = this.host.active();
    const client = this.host.readClient();
    if (!active || active.controller !== "kaizen_controlled" || !client.modelIo || !client.modelIoChunk) {
      this.history.setModelIoAuthority("unavailable");
      return;
    }
    const generation = this.generation;
    const sessionId = active.sessionId;
    const runIds = this.runIds.length ? [...this.runIds] : [active.agentRunId];
    const nextMetadataByRun = new Map<string, Map<string, ModelIoWireEntry>>();
    try {
      for (const runId of runIds) {
        const runEntries = new Map<string, ModelIoWireEntry>();
        let afterId: string | undefined;
        let complete = false;
        for (let pageIndex = 0; pageIndex < 100; pageIndex += 1) {
          const response = await client.modelIo(runId, afterId, 100);
          if (response.status !== "OK") {
            if (generation === this.generation && this.host.active()?.sessionId === sessionId) {
              this.history.setModelIoAuthority(this.metadataByRun.size ? "stale" : "unavailable");
              this.host.broadcast();
            }
            return;
          }
          const page = verifyModelIoPage(response, sessionId, runId, afterId);
          for (const metadata of page.entries) {
            if (runEntries.has(metadata.id)) throw new Error("DENIED_MODEL_IO_HISTORY_DUPLICATE");
            runEntries.set(metadata.id, metadata);
          }
          if (page.entries.length < 100) {
            complete = true;
            break;
          }
          const next = page.nextAfterId;
          if (!next || next === afterId) throw new Error("DENIED_MODEL_IO_HISTORY_CURSOR");
          afterId = next;
        }
        if (!complete) throw new Error("DENIED_MODEL_IO_HISTORY_SAFETY_BOUND");
        nextMetadataByRun.set(runId, runEntries);
      }
      if (generation !== this.generation || this.host.active()?.sessionId !== sessionId) return;
      const allIds = [...nextMetadataByRun.values()].flatMap((entries) => [...entries.keys()]);
      if (new Set(allIds).size !== allIds.length) throw new Error("DENIED_MODEL_IO_HISTORY_DUPLICATE");
      this.metadataByRun.clear();
      for (const [runId, entries] of nextMetadataByRun) this.metadataByRun.set(runId, entries);
      const orderedMetadata = runIds.flatMap((runId) => [...(this.metadataByRun.get(runId)?.values() ?? [])]);
      this.audit.ingestMetadata(orderedMetadata);
      await this.rebuildProjection(client, orderedMetadata, generation, sessionId);
    } catch (error) {
      if (generation !== this.generation || this.host.active()?.sessionId !== sessionId) return;
      this.history.setModelIoAuthority(this.metadataByRun.size ? "stale" : "unavailable");
      this.host.setBanner({ message: `Model-I/O history unavailable: ${errorText(error)}`, code: "DENIED_MODEL_IO_HISTORY_INVALID" });
      this.host.broadcast();
    }
  }

  /** Rebuild the bounded transcript projection from committed metadata, reusing only hash-identical verified rows. */
  private async rebuildProjection(client: ModelIoReadPort, orderedMetadata: readonly ModelIoWireEntry[], generation: number, sessionId: string): Promise<void> {
    const priorProjections = new Map(this.projections);
    const nextProjections = new Map<string, RetainedModelIoProjection>();
    const eligible = orderedMetadata.filter((entry) => entry.delivery_state === "committed" && (entry.boundary_kind === "user_message" || entry.boundary_kind === "sdk_message"));
    let retainedRows = 0;
    let retainedBytes = 0;
    let omittedRows = 0;
    let projectionStale = false;
    for (let index = eligible.length - 1; index >= 0; index -= 1) {
      const metadata = eligible[index];
      if (retainedRows >= MODEL_IO_TRANSCRIPT_ROWS) {
        omittedRows += 1;
        continue;
      }
      let projection = priorProjections.get(metadata.id);
      if (!projection || projection.payloadSha256 !== metadata.payload_sha256 || projection.payloadBytes !== metadata.payload_bytes) {
        try {
          const verified = await this.fetchEntry(client, this.runIdForMetadata(metadata.id) ?? "", metadata);
          const projected = projectModelIoTranscript(verified);
          projection = { payloadSha256: metadata.payload_sha256, payloadBytes: metadata.payload_bytes, messages: projected.messages.map((message) => ({ ...message })), retainedBytes: projected.retainedBytes };
        } catch {
          omittedRows += 1;
          projectionStale = true;
          continue;
        }
      }
      if (!projection.messages.length) continue;
      const attribution = this.runAttributions.get(metadata.agent_run_id);
      const attributionBytes = attribution && projection.messages.some((message) => message.role === "assistant")
        ? Buffer.byteLength(attribution.provider, "utf-8") + Buffer.byteLength(attribution.model, "utf-8")
        : 0;
      const projectedBytes = projection.retainedBytes + attributionBytes;
      if (retainedBytes + projectedBytes > MODEL_IO_TRANSCRIPT_BYTES) {
        omittedRows += 1;
        continue;
      }
      nextProjections.set(metadata.id, projection);
      retainedRows += 1;
      retainedBytes += projectedBytes;
    }
    if (generation !== this.generation || this.host.active()?.sessionId !== sessionId) return;
    this.projections.clear();
    for (const [id, projection] of nextProjections) this.projections.set(id, projection);
    this.rebuildTranscriptFromCache(orderedMetadata);
    this.history.setModelIoProjection(retainedRows, retainedBytes, omittedRows);
    this.history.setModelIoAuthority(projectionStale ? "stale" : "available");
    if (projectionStale && !this.host.banner()) this.host.setBanner({ message: "Some model-I/O transcript rows failed integrity verification and were omitted", code: "DENIED_MODEL_IO_HISTORY_INVALID" });
    this.host.broadcast();
  }

  /** Fetch one contiguous chunk transfer and reject any metadata, order, count, byte, or hash drift. */
  private async fetchEntry(client: ModelIoReadPort, runId: string, metadata: ModelIoWireEntry): Promise<VerifiedModelIoEntry> {
    if (!client.modelIoChunk || !runId) throw new Error("DENIED_MODEL_IO_CHUNK_UNAVAILABLE");
    const chunks: VerifiedModelIoChunk[] = [];
    let count = 1;
    for (let index = 0; index < count; index += 1) {
      const response = await client.modelIoChunk(runId, metadata.id, index);
      if (response.status !== "OK") throw new Error(cleanOptional(response.code) ?? "DENIED_MODEL_IO_CHUNK_UNAVAILABLE");
      const chunk = verifyModelIoChunk(metadata, runId, index, response);
      chunks.push(chunk);
      count = chunk.count;
    }
    return assembleModelIoEntry(metadata, chunks);
  }

  /** Load one explicitly selected Audit Output occurrence, then discard its exact transfer bytes. */
  async loadSelection(modelIoId: string): Promise<void> {
    const active = this.host.active();
    const client = this.host.readClient();
    if (!active || active.controller !== "kaizen_controlled" || !client.modelIoChunk) return this.host.denyLocal("Audit Output selection is unavailable", "DENIED_AUDIT_OUTPUT_UNAVAILABLE");
    const id = cleanOptional(modelIoId);
    if (!id) return this.host.denyLocal("Audit Output selection is invalid", "DENIED_MODEL_IO_NOT_FOUND");
    const runId = this.runIdForMetadata(id);
    const metadata = runId ? this.metadataByRun.get(runId)?.get(id) : undefined;
    if (!runId || !metadata) return this.host.denyLocal("Refresh authoritative history before loading this Audit Output occurrence", "DENIED_MODEL_IO_NOT_FOUND");
    const generation = this.generation;
    const sessionId = active.sessionId;
    try {
      const verified = await this.fetchEntry(client, runId, metadata);
      if (generation !== this.generation || this.host.active()?.sessionId !== sessionId) return;
      if (!this.audit.select(verified)) return this.host.denyLocal("Audit Output selection changed during verification", "DENIED_MODEL_IO_REPLAY_MISMATCH");
      const banner = this.host.banner();
      if (banner?.code === "DENIED_MODEL_IO_NOT_FOUND" || banner?.code === "DENIED_MODEL_IO_REPLAY_MISMATCH") this.host.setBanner(undefined);
    } catch (error) {
      this.host.setBanner({ message: `Audit Output selection unavailable: ${errorText(error)}`, code: "DENIED_MODEL_IO_HISTORY_INVALID" });
    }
    this.host.broadcast();
  }

  /** Resolve one globally unique occurrence id to its owning linked run. */
  private runIdForMetadata(modelIoId: string): string | undefined {
    for (const [runId, entries] of this.metadataByRun) if (entries.has(modelIoId)) return runId;
    return undefined;
  }

  /** Clear active-run authority caches before switching to a different occurrence lineage. */
  reset(): void {
    this.generation += 1;
    this.metadataByRun.clear();
    this.projections.clear();
    this.runAttributions.clear();
    this.runIds = [];
    this.omittedRuns = 0;
    this.transcript = [];
    this.audit.ingestMetadata([]);
    this.history.setModelIoProjection(0, 0, 0);
    this.history.setModelIoRunOmission(0);
    this.history.setModelIoAuthority("unavailable");
  }

  /** Set oldest-first linked-run order and ensure the active leg is represented exactly once. */
  setRunOrder(linkedRunIds: readonly string[], activeRunId: string, alreadyOmitted = 0, attributions: ReadonlyMap<string, ModelIoReplyAttribution> = new Map()): void {
    const all = [...new Set([...linkedRunIds.map(cleanOptional).filter((value): value is string => !!value), activeRunId])];
    const next = all.slice(-MODEL_IO_LINKED_RUNS);
    const orderChanged = next.length !== this.runIds.length || next.some((value, index) => value !== this.runIds[index]);
    this.runIds = next;
    this.runAttributions.clear();
    for (const runId of next) {
      const attribution = attributions.get(runId);
      if (attribution) this.runAttributions.set(runId, { ...attribution });
    }
    this.rebuildTranscriptFromCache();
    this.omittedRuns = alreadyOmitted + Math.max(0, all.length - next.length);
    this.history.setModelIoRunOmission(this.omittedRuns);
    if (this.omittedRuns) this.host.mergeContinuationNotice({ runsOmitted: this.omittedRuns });
    if (!orderChanged) return;
    this.generation += 1;
  }

  /** Append one daemon-minted continuation leg without dropping committed prior-leg entries. */
  appendRun(runId: string, attribution?: ModelIoReplyAttribution): void {
    if (this.runIds.includes(runId)) {
      if (attribution) this.setRunAttribution(runId, attribution);
      return;
    }
    const all = [...this.runIds, runId];
    const next = all.slice(-MODEL_IO_LINKED_RUNS);
    this.omittedRuns += Math.max(0, all.length - next.length);
    this.runIds = next;
    if (attribution) this.runAttributions.set(runId, { ...attribution });
    for (const retainedRunId of [...this.runAttributions.keys()]) if (!next.includes(retainedRunId)) this.runAttributions.delete(retainedRunId);
    this.history.setModelIoRunOmission(this.omittedRuns);
    if (this.omittedRuns) this.host.mergeContinuationNotice({ runsOmitted: this.omittedRuns });
    this.generation += 1;
  }

  /** Bind one run to daemon-acknowledged provider/model provenance without reloading unchanged payload bytes. */
  setRunAttribution(runId: string, attribution: ModelIoReplyAttribution | undefined): void {
    if (attribution) this.runAttributions.set(runId, { ...attribution });
    else this.runAttributions.delete(runId);
    this.rebuildTranscriptFromCache();
  }

  /** Recompose cached verified payload projections with current immutable per-run attribution. */
  private rebuildTranscriptFromCache(orderedMetadata?: readonly ModelIoWireEntry[]): void {
    const ordered = orderedMetadata ?? this.runIds.flatMap((runId) => [...(this.metadataByRun.get(runId)?.values() ?? [])]);
    this.transcript = ordered.flatMap((entry) => {
      const projection = this.projections.get(entry.id);
      return projection ? attributeModelIoTranscript(projection.messages, this.runAttributions.get(entry.agent_run_id)) : [];
    });
  }
}
