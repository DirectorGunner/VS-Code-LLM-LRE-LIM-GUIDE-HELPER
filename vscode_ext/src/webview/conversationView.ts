/** Pure same-tab conversation screen visibility decisions. */

import type { ConversationSnapshot } from "../webviewProtocol.js";

/** Compute welcome/chat/composer visibility without mutating conversation or draft state. */
export function conversationVisibility(snapshot: ConversationSnapshot | null): { welcome: boolean; chat: boolean; composer: boolean } {
  const chat = snapshot?.view.screen === "chat";
  const welcome = chat && snapshot?.conversation === null && snapshot.timeline.length === 0 && !snapshot.pendingPrompt;
  return { welcome, chat: chat && !welcome, composer: chat };
}

/** Describe why the composer accepts or rejects input without mislabeling a driven terminal run as observed. */
export function composerPlaceholder(conversation: ConversationSnapshot["conversation"], queueMode: boolean): string {
  if (conversation?.controller === "externally_controlled") return "Observed conversations are read-only";
  if (conversation?.state === "terminal" && conversation.resumable !== true) return "Conversation ended; start a new conversation";
  if (conversation?.readOnly) return "Conversation controls are unavailable";
  if (conversation?.resumable === true) return "Send to continue this conversation...";
  return queueMode ? "Add a follow-up (runs only after normal completion)..." : "Message the agent...";
}
