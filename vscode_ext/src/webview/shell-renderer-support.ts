/** Small DOM, date, and label helpers shared by shell renderer layers. */

import type { ConversationSnapshot } from "../webviewProtocol.js";

/** Create an inert text-only div for shell labels and metadata. */
export function textDiv(className: string, text: string): HTMLDivElement {
  const div = document.createElement("div");
  div.className = className;
  div.textContent = text;
  return div;
}

/** Create one full-value history datum whose visual truncation is CSS-only. */
export function historyFact(label: string, display: string, authority = display): HTMLDivElement {
  const fact = textDiv("history-fact", `${label}: ${display}`);
  const full = `${label}: ${authority}`;
  fact.title = full;
  fact.setAttribute("aria-label", full);
  return fact;
}

/** Create an inert placeholder cell that keeps the fixed history meta grid aligned when a field is absent. */
export function historyFactEmpty(): HTMLDivElement {
  return textDiv("history-fact", "");
}

/** Create a type=button action with one fixed click callback. */
export function actionButton(label: string, className: string, action: () => void): HTMLButtonElement {
  const button = document.createElement("button");
  button.type = "button";
  button.className = className;
  button.textContent = label;
  button.title = label;
  button.setAttribute("aria-label", label);
  button.addEventListener("click", action);
  return button;
}

/** Copy one exact durable thread id; displayed ellipsis never changes the copied authority. */
export async function copyThreadId(button: HTMLButtonElement, threadId: string): Promise<void> {
  const original = button.textContent ?? "Copy";
  try {
    await navigator.clipboard.writeText(threadId);
    button.textContent = "Copied";
  } catch {
    button.textContent = "Copy failed";
  }
  window.setTimeout(() => { button.textContent = original; }, 1200);
}

/** Render a bounded byte count using bytes or rounded-up KiB. */
export function formatBytes(bytes: number): string { return bytes < 1024 ? `${bytes} B` : `${Math.ceil(bytes / 1024)} KiB`; }

/** Convert an epoch-ms mtime into an ISO instant for local display; undefined stays undefined. */
export function epochToIso(value: number | undefined): string | undefined {
  return value === undefined ? undefined : new Date(value).toISOString();
}

/** Format an ISO-like history timestamp locally while preserving malformed source text for diagnosis. */
export function displayDate(value: string | undefined): string | undefined {
  if (!value) return undefined;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

/** Convert a protocol identifier into a compact human-readable status label. */
export function title(value: string): string { return value.replace(/(^|-)([a-z])/g, (_, prefix: string, letter: string) => `${prefix ? " " : ""}${letter.toUpperCase()}`); }

/** Map queue-pause protocol reasons to stable human-readable disclosure text. */
export function pauseLabel(reason: ConversationSnapshot["followUpQueue"]["pauseReason"]): string {
  switch (reason) {
    case "approval_timeout": return "approval timed out";
    case "lease_conflict": return "workspace writer is busy";
    case "uncertain_transport": return "transport state is uncertain";
    case "interrupt": return "turn stopped";
    case "kill": return "conversation killed";
    default: return "turn ended abnormally";
  }
}
