/** Protected history, status, and lifecycle rendering for the conversation shell. */

import type { ConversationSnapshot, HistoryEntryView, ThreadRating, WebviewToHost } from "../webviewProtocol.js";
import { composerPlaceholder, conversationVisibility } from "./conversationView.js";
import { historyAttribution, historyNotes, type HistoryRatingFilter } from "./historyView.js";
import {
  profileUsable as claudeProfileUsable,
  fileContextDenial,
  providerModeReason,
  providerTargetMode,
  providerTargets,
  selectedCapability,
  selectedProviderTarget,
} from "./profileControls.js";
import { resolveTextPack, uiText } from "./uiText.js";
import { MAX_IMAGES, type ShellElements } from "./shell-renderer-types.js";
import {
  actionButton,
  copyThreadId,
  displayDate,
  formatBytes,
  historyFact,
  historyFactEmpty,
  pauseLabel,
  textDiv,
  title,
} from "./shell-renderer-support.js";

/** One label per root source, so the status line names where the effective Kaizen root came from. */
const ROOT_SOURCE_LABEL: Record<ConversationSnapshot["root"]["source"], string> = {
  seeded: "Seeded Kaizen root",
  "kaizen-variable": "Kaizen root from KAIZEN",
  selected: "Selected Kaizen master",
  unavailable: "Kaizen root unavailable",
};

export abstract class ShellRendererBase {
  protected current: ConversationSnapshot | null = null;
  protected currentScreen: ConversationSnapshot["view"]["screen"] = "chat";
  protected historyController: "kaizen_controlled" | "externally_controlled" = "kaizen_controlled";
  protected historyRating: HistoryRatingFilter = "all";
  protected historyErrorsOnly = false;

  /** Capture fixed DOM and post-message collaborators; all mutable truth still arrives through render snapshots. */
  constructor(
    protected readonly elements: ShellElements,
    protected readonly post: (message: WebviewToHost) => void,
    protected readonly onViewFile: (sourcePath: string, label: string) => void = () => undefined,
  ) {
    this.elements.threadCopy.addEventListener("click", () => {
      const threadId = this.current?.conversation?.sessionId;
      if (threadId) void copyThreadId(this.elements.threadCopy, threadId);
    });
    for (const rating of ["poor", "acceptable", "excellent"] as const) {
      this.elements.threadRatingButtons?.[rating]?.addEventListener("click", () => this.rateThread(rating));
    }
    this.elements.threadRatingClear?.addEventListener("click", () => this.rateThread(null));
    this.elements.pruneConversation?.addEventListener("click", () => this.pruneActiveConversation());
    for (const rating of ["all", "unrated", "poor", "acceptable", "excellent"] as const) {
      this.elements.historyRatingButtons?.[rating]?.addEventListener("click", () => this.showHistoryRating(rating));
    }
    this.elements.historyErrorButtons?.all?.addEventListener("click", () => this.showHistoryErrors(false));
    this.elements.historyErrorButtons?.errors?.addEventListener("click", () => this.showHistoryErrors(true));
    this.bindFileSelection();
  }

  protected abstract bindFileSelection(): void;
  abstract showHistoryRating(rating: import("./historyView.js").HistoryRatingFilter): void;
  abstract showHistoryErrors(errorsOnly: boolean): void;
  abstract rateThread(rating: ThreadRating | null): void;
  abstract pruneActiveConversation(): void;
  abstract setMentionResultsVisible(visible: boolean): void;

  /** Build one accessible history selector that posts only daemon session/run identities. */
  protected historyRow(entry: HistoryEntryView): HTMLElement {
    const row = document.createElement("article");
    row.className = "history-row";
    row.setAttribute("role", "listitem");
    if (entry.threadRating) row.dataset.rating = entry.threadRating;
    if (entry.hasErrors === true) row.dataset.hasErrors = "true";
    const button = document.createElement("button");
    button.type = "button";
    button.className = "history-row-open";
    button.title = `Open conversation: ${entry.title}`;
    button.setAttribute("aria-label", button.title);
    const meta = [entry.engine, entry.state, displayDate(entry.createdAt)].filter((value): value is string => !!value).join(" · ");
    const notes = historyNotes(entry);
    button.append(textDiv("history-row-title", entry.title), textDiv("history-row-snippet", entry.snippet ?? "No preview available"), textDiv("history-row-meta", meta), ...(notes.length ? [textDiv("history-row-note", notes.join(" · "))] : []));
    button.addEventListener("click", () => this.post({ type: "historySelect", sessionId: entry.sessionId, agentRunId: entry.agentRunId }));
    const threadId = document.createElement("code");
    threadId.className = "history-session-id";
    threadId.textContent = entry.threadId;
    threadId.title = entry.threadId;
    const copy = actionButton("Copy", "session-copy", () => void copyThreadId(copy, entry.threadId));
    copy.title = uiText.copyHistoryThreadTitle(entry.title);
    copy.setAttribute("aria-label", copy.title);
    const prune = actionButton("Prune", "session-prune", () => this.pruneHistoryConversation(entry));
    prune.disabled = entry.state === "running";
    prune.title = prune.disabled ? uiText.pruneRunning : uiText.pruneHistoryTitle(entry.title, entry.threadId);
    prune.setAttribute("aria-label", prune.title);
    const thread = document.createElement("div");
    thread.className = "history-session";
    thread.append(textDiv("session-label", "Session ID"), threadId, copy, prune);
    const details = document.createElement("div");
    details.className = "history-details";
    const startedBy = entry.startedBy ? historyAttribution(entry.startedBy) : undefined;
    const current = entry.current ? historyAttribution(entry.current) : undefined;
    const started = displayDate(entry.createdAt);
    const lastReply = displayDate(entry.lastReplyAt);
    // Fixed 4-cell two-column grid; a missing field renders an empty cell so the row/column alignment never shifts.
    details.append(
      startedBy ? historyFact("Started by", startedBy.display, startedBy.authority) : historyFactEmpty(),
      current ? historyFact("Current", current.display, current.authority) : historyFactEmpty(),
      started ? historyFact("Started", started, entry.createdAt) : historyFactEmpty(),
      lastReply ? historyFact("Last reply", lastReply, entry.lastReplyAt) : historyFactEmpty(),
    );
    const footer = document.createElement("footer");
    footer.className = "history-footer";
    footer.append(thread, details);
    row.append(button, footer);
    return row;
  }

  /** Route one history-row identity to the host without optimistic deletion or local confirmation. */
  private pruneHistoryConversation(entry: HistoryEntryView): void {
    if (entry.state === "running") return;
    this.post({ type: "pruneConversation", sessionId: entry.sessionId });
  }

  /** Render reduced-fidelity and expired-artifact disclosure without retrieving omitted bytes. */
  protected renderContinuation(next: ConversationSnapshot): void {
    const notice = next.conversation?.continuationNotice;
    const { continuationBanner } = this.elements;
    if (!notice) {
      continuationBanner.replaceChildren();
      continuationBanner.hidden = true;
      return;
    }
    const details = [
      ...(notice.omittedMessages ? [`${notice.omittedMessages} durable message${notice.omittedMessages === 1 ? "" : "s"} omitted`] : []),
      ...(notice.runsOmitted ? [`${notice.runsOmitted} linked run${notice.runsOmitted === 1 ? "" : "s"} omitted`] : []),
      ...(notice.expiredArtifacts?.map((item) => `${item.name ?? item.kind}${item.bytes ? ` (${formatBytes(item.bytes)})` : ""}: bytes expired`) ?? []),
    ];
    continuationBanner.textContent = `${notice.message}${details.length ? ` ${details.join("; ")}.` : ""}`;
    continuationBanner.hidden = false;
  }

  /** Apply screen visibility from host state plus an immediate local navigation selection. */
  protected renderScreen(): void {
    const { historyScreen, workflowScreen, auditScreen, welcome, chatScreen, composer } = this.elements;
    const visibility = conversationVisibility(this.current ? { ...this.current, view: { ...this.current.view, screen: this.currentScreen } } : null);
    historyScreen.hidden = this.currentScreen !== "history";
    workflowScreen.hidden = this.currentScreen !== "workflows" && this.currentScreen !== "workflow-detail";
    auditScreen.hidden = this.currentScreen !== "audit";
    welcome.hidden = !visibility.welcome;
    chatScreen.hidden = !visibility.chat;
    composer.hidden = !visibility.composer;
  }

  /** Show service detection only until a persisted capability catalog can populate the composer. */
  protected renderWelcome(next: ConversationSnapshot): void {
    const { welcomeDiscover } = this.elements;
    if (!welcomeDiscover) return;
    const targets = providerTargets(next.capabilities, next.providerTargets ?? []);
    welcomeDiscover.hidden = targets.length > 0;
  }

  /** Render capability warnings as inert text nodes. */
  protected renderWarnings(next: ConversationSnapshot): void {
    const capability = selectedCapability(next);
    this.elements.warnings.replaceChildren(...(capability?.warnings ?? []).map((warning) => textDiv("warning", warning)));
  }

  /** Render toolkit-root and daemon transport status independently from provider catalog readiness. */
  protected renderRootConnection(next: ConversationSnapshot): void {
    const root = next.root.available ? `${ROOT_SOURCE_LABEL[next.root.source]}: ${next.root.kaizenRoot}` : next.root.reason ?? "Kaizen root unavailable; select a master project.";
    const connection = `${title(next.connection.state)} engine transport${next.connection.detail ? `: ${next.connection.detail}` : "."}`;
    this.elements.rootStatus.textContent = `${root} ${connection}`;
    this.elements.rootStatus.dataset.state = next.root.available && next.connection.state === "connected" ? "ready" : "unavailable";
  }

  /** Render sanitized provider readiness without vendor credential or raw-error details. */
  protected renderRuntimeStatus(next: ConversationSnapshot): void {
    const capability = selectedCapability(next);
    const runtime = capability?.id === "claude" ? capability.runtime : undefined;
    const { runtimeStatus } = this.elements;
    // Discovery affordance: no live and no cached catalog, so offer to start the on-demand engine.
    if (next.capabilitiesDiscoverable) {
      runtimeStatus.replaceChildren(
        document.createTextNode("No engine is running. "),
        actionButton("Detect Services", "banner-action", () => this.post({ type: "discoverEngine" })),
        document.createTextNode(" starts the on-demand engine and loads the model catalog."),
      );
      runtimeStatus.dataset.state = "discoverable";
      runtimeStatus.hidden = false;
      return;
    }
    if (!capability || !runtime) {
      const providerEmpty = next.connection.state === "connected" && next.capabilities.length === 0;
      // A cached (stale) catalog composes normally; label it rather than gating with an error.
      runtimeStatus.textContent = next.capabilitiesStale
        ? "Showing the last-known provider catalog; the engine is not running. It starts on your next turn."
        : providerEmpty ? "Kaizen engine connected; no provider engines are registered." : "";
      const shown = next.capabilitiesStale || providerEmpty;
      runtimeStatus.hidden = !shown;
      if (next.capabilitiesStale) runtimeStatus.dataset.state = "catalog-stale";
      else if (providerEmpty) runtimeStatus.dataset.state = "provider-empty";
      else delete runtimeStatus.dataset.state;
      return;
    }
    if (next.capabilitiesStale) {
      runtimeStatus.textContent = "Showing the last-known provider catalog; the engine is not running. It starts on your next turn.";
      runtimeStatus.dataset.state = "catalog-stale";
      runtimeStatus.hidden = false;
      return;
    }
    const available = capability.availability.state === "available";
    runtimeStatus.dataset.state = available ? runtime.status : capability.availability.state;
    if (!available && capability.availability.message) runtimeStatus.textContent = capability.availability.message;
    else if (!available && capability.availability.state === "auth_required") runtimeStatus.textContent = "Claude subscription authentication is required. Complete sign-in in an Anthropic-owned Claude application outside Kaizen, then Detect Services.";
    else if (!available) runtimeStatus.textContent = "Claude subscription provider is unavailable. Detect Services.";
    else if (runtime.status === "ready") runtimeStatus.textContent = `Claude subscription runtime ready${runtime.version ? ` (${runtime.version})` : ""}.`;
    else if (runtime.status === "auth_required") runtimeStatus.textContent = "Claude subscription authentication is required. Complete sign-in in an Anthropic-owned Claude application outside Kaizen, then Detect Services.";
    else runtimeStatus.textContent = "Claude subscription runtime is unavailable. Repair or install the Kaizen-managed runtime, then Detect Services.";
    // Append the snapshot-validation age when this entry was hydrated from a persisted snapshot;
    // the label clears once a live revalidation pass confirms it (the daemon drops probed_at).
    if (capability.snapshotLabel) {
      runtimeStatus.textContent = `${runtimeStatus.textContent ? `${runtimeStatus.textContent} ` : ""}(${capability.snapshotLabel})`;
    }
    runtimeStatus.hidden = false;
  }

  /** Render structured host banners and only the two bounded recovery actions. */
  protected renderBanner(next: ConversationSnapshot): void {
    const { banner } = this.elements;
    if (!next.banner) {
      banner.replaceChildren();
      banner.hidden = true;
      return;
    }
    const label = `${next.banner.message}${next.banner.code ? ` [${next.banner.code}]` : ""}`;
    const content: Node[] = [document.createTextNode(label)];
    if (next.banner.code === "DAEMON_SPAWN_FAILED") content.push(document.createTextNode(" "), actionButton("Retry engine discovery", "banner-action", () => this.post({ type: "discoverEngine" })));
    else if (next.banner.code === "DAEMON_UNREACHABLE") content.push(document.createTextNode(" "), actionButton("Retry engine", "banner-action", () => this.post({ type: "discoverEngine" })));
    else if (next.banner.code === "KAIZEN_ROOT_UNAVAILABLE") content.push(document.createTextNode(" "), actionButton("Select Master Project", "banner-action", () => this.post({ type: "selectMasterProject" })));
    banner.replaceChildren(...content);
    banner.hidden = false;
  }

  /** Reconcile composer, Stop, discovery, context, image, and lifecycle controls from authoritative state. */
  protected renderState(next: ConversationSnapshot, promptSubmissionPending: boolean): void {
    const { prompt, send, turnStop, kill, newConversation, pruneConversation, addImage, fileSelection, fileSelectionToggle, mentionResults, providerInstruction, discoverProviders } = this.elements;
    const conversation = next.conversation;
    const readOnly = conversation?.readOnly ?? false;
    const running = conversation?.state === "running";
    const pruneInProgress = running || next.pendingPrompt;
    const resumable = conversation?.resumable === true;
    const terminal = conversation?.state === "terminal" && !resumable;
    const successorRequired = next.successorRequired === true && conversation?.controller === "kaizen_controlled";
    const queueMode = running || next.pendingPrompt;
    const imageAttachments = selectedCapability(next)?.features.image_attachments === true;
    const fileDenial = fileContextDenial(next);
    const profileUsable = claudeProfileUsable(next);
    const providerTarget = selectedProviderTarget(next);
    const providerMode = providerTargetMode(providerTarget);
    const observeOnly = providerMode === "observe";
    const partialCapture = providerTarget?.advertised?.observation.state === "partial";
    this.elements.status.textContent = conversation ? `${conversation.controller} - ${conversation.engine} - ${resumable ? "resumable" : conversation.state}${conversation.terminalState && !resumable ? ` - ${conversation.terminalState}` : ""}` : next.pendingPrompt ? "Starting..." : "Ready";
    this.elements.status.dataset.state = queueMode ? "running" : resumable ? "idle" : conversation?.state ?? "idle";
    prompt.disabled = observeOnly || (!successorRequired && (readOnly || terminal)) || promptSubmissionPending;
    send.disabled = prompt.disabled || prompt.value.trim().length === 0 || (prompt.value.trim() !== "/workflows" && !profileUsable);
    send.title = observeOnly
      ? uiText.observe.sendDenied
      : prompt.value.trim() !== "/workflows" && !profileUsable ? "Select a model and verify the selected provider is available before sending" : queueMode ? "Queue this message for the current conversation" : "Send this message to the selected provider and model";
    send.setAttribute("aria-label", send.title);
    send.textContent = queueMode ? "Queue" : "Send";
    prompt.placeholder = observeOnly && providerTarget
      ? uiText.observe.promptPlaceholder(providerTarget.label)
      : successorRequired ? "Send to continue this conversation..." : composerPlaceholder(conversation ?? null, queueMode);
    if (providerInstruction && observeOnly && providerTarget) {
      providerInstruction.textContent = uiText.observe.instruction(providerTarget.label, partialCapture);
      providerInstruction.dataset.partial = String(partialCapture);
      providerInstruction.title = providerModeReason(providerTarget);
      providerInstruction.hidden = false;
    } else if (providerInstruction) {
      providerInstruction.textContent = "";
      providerInstruction.title = "";
      delete providerInstruction.dataset.partial;
      providerInstruction.hidden = true;
    }
    // Stop is icon-only in the status strip; the glyph is static, state and reason ride title/aria only.
    turnStop.hidden = false;
    turnStop.disabled = !next.turnStop.enabled;
    turnStop.title = !next.turnStop.enabled
      ? uiText.turnStop.disabled
      : next.turnStop.state === "stopping"
        ? uiText.turnStop.stopping
        : next.turnStop.state === "requested"
          ? uiText.turnStop.requested
          : uiText.turnStop.stop;
    turnStop.setAttribute("aria-label", turnStop.title);
    kill.disabled = !conversation || conversation.state === "terminal" || readOnly;
    kill.title = !conversation ? "Open a conversation before forcing it to stop" : conversation.state === "terminal" ? "This conversation has already stopped" : readOnly ? "This observed conversation cannot be stopped here" : "Force this conversation to stop";
    kill.setAttribute("aria-label", kill.title);
    pruneConversation.disabled = !conversation || pruneInProgress;
    pruneConversation.title = !conversation ? uiText.pruneUnavailable : pruneInProgress ? uiText.pruneRunning : uiText.pruneActiveTitle;
    pruneConversation.setAttribute("aria-label", pruneConversation.title);
    newConversation.disabled = false;
    // Image attachment is offered inside Files, so this button stays hidden and never occupies row space.
    addImage.hidden = true;
    addImage.disabled = !imageAttachments || next.pendingPrompt || next.imageChips.length >= MAX_IMAGES;
    // File Selection degrades disabled-not-hidden only for Observe, a pending turn, or an
    // explicit governed_context:false opt-out; <details> has no native disabled, so a degraded control closes,
    // marks the summary aria-disabled with the truthful reason, and blocks activation via the bound handler.
    if (fileSelection) {
      const fileDisabled = fileDenial !== undefined;
      if (fileDisabled) {
        fileSelection.open = false;
        const fileText = resolveTextPack(next.language).fileSelection;
        const reason = fileDenial === "observe" ? fileText.deniedObserve : fileDenial === "pending" ? fileText.deniedPending : fileText.deniedUnsupported;
        fileSelectionToggle.title = reason;
        fileSelectionToggle.setAttribute("aria-label", reason);
      }
      fileSelectionToggle.setAttribute("aria-disabled", String(fileDisabled));
      fileSelection.dataset.disabled = String(fileDisabled);
    }
    if (fileDenial !== undefined) {
      mentionResults.replaceChildren();
      this.setMentionResultsVisible(false);
    }
    // Welcome-screen discovery ensures (adopts or spawns) the on-demand engine; disabled while an ensure is in flight.
    const discovering = next.pendingPrompt;
    discoverProviders.disabled = discovering;
    discoverProviders.title = discovering ? "Detecting services..." : "Detect services by starting the on-demand engine and loading the model catalog";
    discoverProviders.setAttribute("aria-label", discoverProviders.title);
  }

  /** Persistently disclose draft, queue, context, image, and queue-pause loss risk. */
  renderLossWarning(): void {
    const { prompt, lossWarning } = this.elements;
    const draft = prompt.value.length > 0;
    const queued = this.current?.followUpQueue.items.length ?? 0;
    const context = this.current?.contextChips.length ?? 0;
    const images = this.current?.imageChips.length ?? 0;
    if (!draft && queued === 0 && context === 0 && images === 0) {
      lossWarning.hidden = true;
      lossWarning.textContent = "";
      return;
    }
    const parts = [...(draft ? ["draft"] : []), ...(queued ? [`${queued} queued follow-up${queued === 1 ? "" : "s"}`] : []), ...(context ? [`${context} context chip${context === 1 ? "" : "s"}`] : []), ...(images ? [`${images} image${images === 1 ? "" : "s"}`] : [])];
    const pause = this.current?.followUpQueue.paused ? ` Queue paused: ${pauseLabel(this.current.followUpQueue.pauseReason)}. The head was preserved.` : "";
    lossWarning.textContent = `${parts.join(" and ")} ${parts.length === 1 ? "is" : "are"} temporary and will be lost if this tab reloads or closes.${pause}`;
    lossWarning.hidden = false;
  }
}
