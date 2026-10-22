/** Conversation shell rendering outside the security-sensitive timeline renderer. */

import type { ConversationSnapshot, MentionCandidateView, ThreadRating } from "../webviewProtocol.js";
import { composerPlaceholder } from "./conversationView.js";
import { bindViewMenuKeyboard } from "./menuKeyboard.js";
import { historyMatches, historySummary, type HistoryRatingFilter } from "./historyView.js";
import {
  fileContextDenial,
  selectedCapability,
} from "./profileControls.js";
import { fileTypeGlyph, resolveTextPack, uiText } from "./uiText.js";
import { ShellRendererBase } from "./shell-renderer-base.js";
import { MAX_IMAGES } from "./shell-renderer-types.js";
import {
  actionButton,
  displayDate,
  epochToIso,
  formatBytes,
  textDiv,
  title,
} from "./shell-renderer-support.js";

export type { ShellElements } from "./shell-renderer-types.js";

/** Owns durable-snapshot shell DOM, navigation visibility, history filtering, and ephemeral-loss disclosure. */
export class ShellRenderer extends ShellRendererBase {
  /** The fixed Files control always opens its upward action menu; disabled states alone block activation. */
  protected bindFileSelection(): void {
    const { fileSelection, fileSelectionToggle, fileSelectionMenu } = this.elements;
    if (!fileSelection) return;
    fileSelectionToggle.addEventListener("click", (event: MouseEvent) => {
      // Only a degraded control (Observe, pending turn, or an explicit governed_context:false opt-out) blocks activation.
      if (fileSelection.dataset.disabled === "true") {
        event.preventDefault();
        fileSelection.open = false;
        return;
      }
    });
    fileSelection.addEventListener("toggle", () => fileSelectionToggle.setAttribute("aria-expanded", String(fileSelection.open)));
    bindViewMenuKeyboard(fileSelection, fileSelectionToggle, fileSelectionMenu);
  }

  /** Render every non-timeline conversation surface from one host snapshot in a stable order. */
  render(next: ConversationSnapshot, promptSubmissionPending: boolean): void {
    this.current = next;
    this.currentScreen = next.view.screen;
    this.renderQueue(next);
    this.renderContext(next);
    this.renderFileSelection(next);
    this.renderImages(next);
    this.renderThread(next);
    this.renderHistory();
    this.renderWarnings(next);
    this.renderRootConnection(next);
    this.renderRuntimeStatus(next);
    this.renderBanner(next);
    this.renderContinuation(next);
    this.renderState(next, promptSubmissionPending);
    this.renderWelcome(next);
    this.renderLossWarning();
    this.renderScreen();
  }

  /** Return the currently selected local screen used to implement toggle navigation. */
  screen(): ConversationSnapshot["view"]["screen"] { return this.currentScreen; }

  /** Select and immediately render a local screen while awaiting the host snapshot acknowledgement. */
  show(screen: ConversationSnapshot["view"]["screen"]): void {
    this.currentScreen = screen;
    this.renderScreen();
  }

  /** Switch the history controller filter and rerender the last-good host history snapshot. */
  showHistoryController(controller: "kaizen_controlled" | "externally_controlled"): void {
    this.historyController = controller;
    this.renderHistory();
  }

  /** Select a panel-local rating filter and rerender without mutating durable history. */
  showHistoryRating(rating: HistoryRatingFilter): void {
    this.historyRating = rating;
    this.renderHistory();
  }

  /** Toggle the panel-local durable-error filter and rerender without mutating thread state. */
  showHistoryErrors(errorsOnly: boolean): void {
    this.historyErrorsOnly = errorsOnly;
    this.renderHistory();
  }

  /** Request one authoritative bound-thread rating mutation without optimistic local state. */
  rateThread(rating: ThreadRating | null): void {
    if (!this.current?.conversation?.sessionId) return;
    this.post({ type: "threadRating", rating });
  }

  /** Route one bound, non-running prune identity to the host-owned native confirmation boundary. */
  pruneActiveConversation(): void {
    const conversation = this.current?.conversation;
    if (!conversation?.sessionId || conversation.state === "running" || this.current?.pendingPrompt) return;
    this.elements.overflow.open = false;
    this.post({ type: "pruneConversation", sessionId: conversation.sessionId });
  }

  /** Render governed-context mention results and stage an exact selected path through the host. */
  renderMentionResults(items: MentionCandidateView[]): void {
    const { mentionResults, prompt } = this.elements;
    const usable = this.current !== null && fileContextDenial(this.current) === undefined;
    if (!usable || items.length === 0) {
      mentionResults.replaceChildren();
      this.setMentionResultsVisible(false);
      return;
    }
    mentionResults.replaceChildren(...items.map((item, index) => {
      const option = actionButton(item.label, "mention-result", () => {
        prompt.value = prompt.value.replace(/(^|\s)@[^\s]*$/, "$1");
        this.post({ type: "mentionSelect", path: item.path });
        this.post({ type: "ephemeralState", hasDraft: prompt.value.length > 0 });
        this.setMentionResultsVisible(false);
      });
      option.id = `mention-option-${index}`;
      option.setAttribute("role", "option");
      option.title = `Attach ${item.path} as governed context`;
      option.setAttribute("aria-label", option.title);
      return option;
    }));
    this.setMentionResultsVisible(true);
  }

  /** Toggle mention-list accessibility state without persisting ephemeral query text. */
  setMentionResultsVisible(visible: boolean): void {
    this.elements.mentionResults.hidden = !visible;
    this.elements.prompt.setAttribute("aria-expanded", String(visible));
  }

  /** Render queued follow-ups in daemon dispatch order. */
  private renderQueue(next: ConversationSnapshot): void {
    this.elements.queueChips.replaceChildren(...next.followUpQueue.items.map((item, index) => {
      const chip = document.createElement("span");
      chip.className = "queue-chip";
      chip.dataset.dispatching = String(item.dispatching);
      chip.title = item.preview;
      chip.append(textDiv("queue-chip-index", String(index + 1)), textDiv("queue-chip-text", item.dispatching ? `Sending: ${item.preview}` : item.preview));
      return chip;
    }));
  }

  /** Render staged governed-context chips; file chips open the in-panel viewer, selections stay inert. */
  private renderContext(next: ConversationSnapshot): void {
    this.elements.contextChips.replaceChildren(...next.contextChips.map((item) => {
      const chip = document.createElement("span");
      chip.className = "context-chip";
      chip.title = item.sourcePath;
      const remove = actionButton("×", "context-remove", () => this.post({ type: "contextRemove", id: item.id }));
      remove.title = uiText.contextChips.remove(item.label);
      remove.setAttribute("aria-label", remove.title);
      const label = item.kind === "file"
        ? actionButton(item.label, "context-label context-open", () => this.onViewFile(item.sourcePath, item.label))
        : textDiv("context-label", item.label);
      if (item.kind === "file") {
        label.title = uiText.fileViewer.open(item.label);
        label.setAttribute("aria-label", label.title);
      }
      chip.append(textDiv("context-kind", item.kind === "selection" ? uiText.contextChips.kindSelection : uiText.contextChips.kindFile), label, remove);
      return chip;
    }));
  }

  /**
   * Reconcile the single Files control. Its fixed label stays compact while title/aria carry the staged
   * count; its upward menu always exposes add-file and add-selection actions, preceded by any staged rows
   * and followed by Attach image when the selected model advertises vision input.
   */
  private renderFileSelection(next: ConversationSnapshot): void {
    const { fileSelection, fileSelectionToggle, fileSelectionActive, fileSelectionMenu } = this.elements;
    if (!fileSelection) return;
    // resolve the file-selection wording through the selected language pack (English fallback).
    const text = resolveTextPack(next.language).fileSelection;
    const items = next.contextChips;
    const count = items.length;
    fileSelectionActive.textContent = text.idle;
    const summaryTitle = count === 0 ? text.idleTitle : text.stagedTitle(count);
    fileSelectionToggle.title = summaryTitle;
    fileSelectionToggle.setAttribute("aria-label", summaryTitle);
    const rows: Node[] = items.map((item) => {
      const row = document.createElement("div");
      row.className = "file-selection-row";
      row.setAttribute("role", "presentation");
      const remove = actionButton("×", "file-selection-remove", () => this.post({ type: "contextRemove", id: item.id }));
      remove.setAttribute("role", "menuitem");
      remove.title = text.remove(item.label);
      remove.setAttribute("aria-label", remove.title);
      const name = textDiv("file-selection-name", item.label);
      name.title = text.tooltip(
        item.absolutePath ?? item.sourcePath,
        formatBytes(item.bytes ?? 0),
        displayDate(epochToIso(item.modifiedAt)),
        item.importedFrom,
      );
      const tokens = textDiv("file-selection-tokens", item.tokensEstimate === undefined ? text.tokensUnknown : text.tokens(item.tokensEstimate));
      row.append(remove, textDiv("file-selection-icon", item.kind === "selection" ? "≡" : fileTypeGlyph(item.sourcePath)), name, tokens);
      return row;
    });
    const separator = document.createElement("div");
    separator.className = "view-menu-separator";
    separator.setAttribute("role", "separator");
    // At the effective cap show a truthful notice instead of the select-more action; otherwise offer more.
    // The notice states the applied limit (resolved by the host, clamped by the governed envelope).
    let capOrMore: Node;
    if (next.contextAtCap === true) {
      const applied = next.contextEffectiveLimit
        ? { maxFiles: next.contextEffectiveLimit.maxFiles, maxTotalKib: Math.ceil(next.contextEffectiveLimit.maxTotalBytes / 1024), scope: next.contextEffectiveLimit.scope }
        : undefined;
      const notice = textDiv("file-selection-cap", text.capNotice(applied));
      notice.setAttribute("role", "status");
      capOrMore = notice;
    } else {
      const more = actionButton(text.selectMore, "file-selection-action", () => { fileSelection.open = false; this.post({ type: "addFile" }); });
      more.setAttribute("role", "menuitem");
      more.title = text.selectMoreTitle;
      more.setAttribute("aria-label", more.title);
      capOrMore = more;
    }
    const addSelection = actionButton(text.addSelection, "file-selection-action", () => { fileSelection.open = false; this.post({ type: "addSelection" }); });
    addSelection.setAttribute("role", "menuitem");
    addSelection.title = text.addSelectionTitle;
    addSelection.setAttribute("aria-label", addSelection.title);
    const imageAttachments = selectedCapability(next)?.features.image_attachments === true;
    const addImage = imageAttachments && next.imageChips.length < MAX_IMAGES
      ? actionButton("Attach image...", "file-selection-action", () => { fileSelection.open = false; this.post({ type: "addImage" }); })
      : undefined;
    if (addImage) {
      addImage.setAttribute("role", "menuitem");
      addImage.title = "Attach an image to the next message";
      addImage.setAttribute("aria-label", addImage.title);
    }
    fileSelectionMenu.replaceChildren(...rows, ...(rows.length ? [separator] : []), capOrMore, addSelection, ...(addImage ? [addImage] : []));
  }

  /** Render image chips from host-sanitized preview URIs and exact attachment identifiers. */
  private renderImages(next: ConversationSnapshot): void {
    this.elements.imageChips.replaceChildren(...next.imageChips.map((item) => {
      const chip = document.createElement("span");
      chip.className = "image-chip";
      if (item.previewUri) {
        const preview = document.createElement("img");
        preview.className = "image-preview";
        preview.src = item.previewUri;
        preview.alt = "";
        chip.append(preview);
      }
      const remove = actionButton("×", "context-remove", () => this.post({ type: "imageRemove", id: item.id }));
      remove.title = uiText.imageChips.remove(item.label);
      remove.setAttribute("aria-label", remove.title);
      chip.append(textDiv("context-label", uiText.imageChips.label(item.label, formatBytes(item.bytes))), remove);
      return chip;
    }));
  }

  /** Show the exact current thread identity while leaving only its visual representation truncatable. */
  private renderThread(next: ConversationSnapshot): void {
    const threadId = next.conversation?.sessionId;
    const { threadInfo, threadId: value, threadCopy } = this.elements;
    threadInfo.hidden = !threadId;
    value.textContent = threadId ?? "";
    value.title = threadId ?? "";
    threadCopy.disabled = !threadId;
    threadCopy.title = threadId ? uiText.copyThreadTitle(threadId) : uiText.copyThreadUnavailable;
    threadCopy.setAttribute("aria-label", threadCopy.title);
    const rating = next.conversation?.threadRating;
    for (const [value, button] of Object.entries(this.elements.threadRatingButtons) as Array<[ThreadRating, HTMLButtonElement]>) {
      button.disabled = !threadId;
      button.setAttribute("aria-pressed", String(rating === value));
    }
    this.elements.threadRatingClear.disabled = !threadId || rating === undefined;
    const updated = displayDate(next.conversation?.ratingUpdatedAt);
    this.elements.threadRatingStatus.textContent = !threadId ? "Open a session to rate it." : rating ? `Current: ${title(rating)}${updated ? ` · Updated ${updated}` : ""}` : "Current: Unrated";
  }

  /** Render newest-first driven or observed history without replaying payload bytes. */
  private renderHistory(): void {
    if (!this.current) return;
    const { historyDriven, historyCatchUp, historyMeta, historyList } = this.elements;
    historyDriven.setAttribute("aria-pressed", String(this.historyController === "kaizen_controlled"));
    historyCatchUp.setAttribute("aria-pressed", String(this.historyController === "externally_controlled"));
    for (const [rating, button] of Object.entries(this.elements.historyRatingButtons) as Array<[HistoryRatingFilter, HTMLButtonElement]>) {
      button.setAttribute("aria-pressed", String(this.historyRating === rating));
    }
    this.elements.historyErrorButtons.all.setAttribute("aria-pressed", String(!this.historyErrorsOnly));
    this.elements.historyErrorButtons.errors.setAttribute("aria-pressed", String(this.historyErrorsOnly));
    const available = this.current.history.entries.filter((entry) => entry.controller === this.historyController);
    const entries = available.filter((entry) => historyMatches(entry, this.historyRating, this.historyErrorsOnly));
    historyMeta.textContent = historySummary(this.current.history, entries.length, available.length);
    const empty = available.length ? `No ${this.historyController} conversations match these filters.` : `No ${this.historyController} conversations.`;
    historyList.replaceChildren(...(entries.length ? entries.map((entry) => this.historyRow(entry)) : [textDiv("history-empty", empty)]));
  }
}
