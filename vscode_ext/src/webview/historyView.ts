/** Pure durable-history labels used by the bounded history renderer. */

import type { HistoryEntryView, HistoryRunAttributionView, HistorySnapshot, ThreadRating } from "../webviewProtocol.js";

export type HistoryRatingFilter = "all" | "unrated" | ThreadRating;

/** Describe result count, last-good staleness, and model-I/O authority without hiding cached rows. */
export function historySummary(snapshot: HistorySnapshot, shown: number, available = shown): string {
  const count = snapshot.truncated
    ? `${shown} shown; ${snapshot.sessionsOmitted ?? "additional"} conversation(s) omitted by the response limit.`
    : available !== shown ? `${shown} of ${available} conversations match the active filters.` : `${shown} conversation${shown === 1 ? "" : "s"}`;
  const stale = snapshot.stale ? ` Last-good cache is stale${snapshot.staleReason ? `: ${snapshot.staleReason}` : "."}` : "";
  const authority = snapshot.modelIoAuthority === "available" ? " Model-I/O authority verified." : snapshot.modelIoAuthority === "stale" ? " Model-I/O authority is stale." : " Model-I/O authority unavailable; legacy lifecycle history shown.";
  const projection = snapshot.modelIoTruncated ? ` Transcript projection retained ${snapshot.modelIoRetainedRows ?? 0} rows / ${snapshot.modelIoRetainedBytes ?? 0} bytes and omitted ${snapshot.modelIoOmittedRows ?? 0} rows plus ${snapshot.modelIoOmittedRuns ?? 0} linked runs at the local safety bound.` : "";
  return `${count}${stale}${authority}${projection}`;
}

/** Apply panel-local rating and error filters without changing daemon-backed history truth. */
export function historyMatches(entry: HistoryEntryView, rating: HistoryRatingFilter, errorsOnly: boolean): boolean {
  const ratingMatches = rating === "all" || (rating === "unrated" ? entry.threadRating === undefined : entry.threadRating === rating);
  return ratingMatches && (!errorsOnly || entry.hasErrors === true);
}

/** Return bounded fidelity notes for one durable history row. */
export function historyNotes(entry: HistoryEntryView): string[] {
  return [
    ...(entry.fidelity?.mode === "reduced" ? ["Reduced-fidelity continuation"] : []),
    ...(entry.omittedMessages ? [`${entry.omittedMessages} omitted message${entry.omittedMessages === 1 ? "" : "s"}`] : []),
    ...(entry.runsOmitted ? ["Some linked runs omitted"] : []),
    ...(entry.expiredArtifacts?.length ? [`${entry.expiredArtifacts.length} expired artifact${entry.expiredArtifacts.length === 1 ? "" : "s"}`] : []),
  ];
}

/**
 * Derive a compact display label from a provider model id.
 * Takes the substring after the last "/", strips a trailing "-GGUF" segment, then strips any ":<quant>" suffix.
 * Ids without a path or those suffixes pass through unchanged; the full original id is preserved by the caller's title.
 */
export function historyModelLabel(model: string): string {
  const base = model.slice(model.lastIndexOf("/") + 1);
  const withoutQuant = base.includes(":") ? base.slice(0, base.indexOf(":")) : base;
  return withoutQuant.replace(/-GGUF$/i, "");
}

/** Format immutable history provenance without consulting the mutable composer selection. */
export function historyAttribution(value: HistoryRunAttributionView): { display: string; authority: string } {
  const labels: Readonly<Record<string, string>> = {
    claude: "Claude",
    codex: "Codex",
    llama_cpp: "llama.cpp",
    ollama: "Ollama",
    openai_compatible: "llama.cpp",
    vllm: "vLLM",
  };
  return {
    display: `${labels[value.provider] ?? value.provider} - ${historyModelLabel(value.model)}`,
    authority: `${value.provider} ${value.model}`,
  };
}
