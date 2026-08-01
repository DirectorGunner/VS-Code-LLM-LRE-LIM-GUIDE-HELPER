/** Serializable, metadata-only navigation state for one normal editor conversation tab. */

export type ConversationScreen = "chat" | "history" | "workflows" | "workflow-detail" | "audit";

export interface ConversationViewStateSnapshot {
  screen: ConversationScreen;
  previousScreen?: ConversationScreen;
  selectedWorkflowId?: string;
}

export interface SerializedPanelState extends ConversationViewStateSnapshot {
  conversationId: string;
}

/** Keep same-tab navigation independent from transcript, draft, and stream state. */
export class ConversationViewState {
  private value: ConversationViewStateSnapshot = { screen: "chat" };

  /** Return a defensive navigation snapshot. */
  snapshot(): ConversationViewStateSnapshot { return { ...this.value }; }

  /** Navigate to a supported screen while retaining one-step Back state. */
  navigate(screen: ConversationScreen, selectedWorkflowId?: string): void {
    const previousScreen = this.value.screen === screen ? this.value.previousScreen : this.value.screen;
    this.value = {
      screen,
      ...(previousScreen && previousScreen !== screen ? { previousScreen } : {}),
      ...(screen === "workflow-detail" && selectedWorkflowId ? { selectedWorkflowId: boundedId(selectedWorkflowId) } : {}),
    };
  }

  /** Restore the previous screen or chat without changing conversation data. */
  back(): void {
    const screen = this.value.previousScreen ?? "chat";
    this.value = { screen, ...(screen === "workflow-detail" && this.value.selectedWorkflowId ? { selectedWorkflowId: this.value.selectedWorkflowId } : {}) };
  }

  /** Heal untrusted serializer metadata to supported screens and bounded workflow identity. */
  restore(value: unknown): void {
    const normalized = normalizeViewState(value);
    this.value = normalized ?? { screen: "chat" };
  }
}

/** Normalize untrusted VS Code panel state without accepting prompt or payload fields. */
export function normalizeSerializedPanelState(value: unknown): SerializedPanelState | undefined {
  if (!value || typeof value !== "object" || Array.isArray(value)) return undefined;
  const row = value as Record<string, unknown>;
  const conversationId = boundedId(row.conversationId);
  if (!conversationId) return undefined;
  return { conversationId, ...(normalizeViewState(row) ?? { screen: "chat" }) };
}

/** Normalize one navigation snapshot and discard irrelevant serializer keys. */
function normalizeViewState(value: unknown): ConversationViewStateSnapshot | undefined {
  if (!value || typeof value !== "object" || Array.isArray(value)) return undefined;
  const row = value as Record<string, unknown>;
  const screen = isScreen(row.screen) ? row.screen : "chat";
  const previousScreen = isScreen(row.previousScreen) && row.previousScreen !== screen ? row.previousScreen : undefined;
  const selectedWorkflowId = screen === "workflow-detail" ? boundedId(row.selectedWorkflowId) : undefined;
  if (screen === "workflow-detail" && !selectedWorkflowId) return { screen: "workflows", ...(previousScreen ? { previousScreen } : {}) };
  return { screen, ...(previousScreen ? { previousScreen } : {}), ...(selectedWorkflowId ? { selectedWorkflowId } : {}) };
}

/** Accept only the five v6 same-tab screens. */
function isScreen(value: unknown): value is ConversationScreen {
  return value === "chat" || value === "history" || value === "workflows" || value === "workflow-detail" || value === "audit";
}

/** Trim an untrusted serializer identifier to its metadata-only bound. */
function boundedId(value: unknown): string | undefined {
  return typeof value === "string" && value.trim() ? value.trim().slice(0, 128) : undefined;
}
