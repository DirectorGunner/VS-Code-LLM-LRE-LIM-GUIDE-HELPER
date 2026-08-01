/** Fixed DOM ports and limits shared by shell renderer layers. */

import type { ThreadRating } from "../webviewProtocol.js";
import type { HistoryRatingFilter } from "./historyView.js";

export const MAX_IMAGES = 4;

export interface ShellElements {
  welcome: HTMLElement;
  welcomeDiscover: HTMLElement;
  chatScreen: HTMLElement;
  historyScreen: HTMLElement;
  historyList: HTMLElement;
  historyMeta: HTMLElement;
  historyDriven: HTMLButtonElement;
  historyObserved: HTMLButtonElement;
  historyRatingButtons: Readonly<Record<HistoryRatingFilter, HTMLButtonElement>>;
  historyErrorButtons: Readonly<Record<"all" | "errors", HTMLButtonElement>>;
  workflowScreen: HTMLElement;
  auditScreen: HTMLElement;
  warnings: HTMLElement;
  rootStatus: HTMLElement;
  runtimeStatus: HTMLElement;
  banner: HTMLElement;
  continuationBanner: HTMLElement;
  lossWarning: HTMLElement;
  status: HTMLElement;
  threadInfo: HTMLElement;
  threadId: HTMLElement;
  threadCopy: HTMLButtonElement;
  threadRatingButtons: Readonly<Record<ThreadRating, HTMLButtonElement>>;
  threadRatingClear: HTMLButtonElement;
  threadRatingStatus: HTMLElement;
  pruneConversation: HTMLButtonElement;
  overflow: HTMLDetailsElement;
  queueChips: HTMLElement;
  contextChips: HTMLElement;
  imageChips: HTMLElement;
  contextActions: HTMLElement;
  mentionResults: HTMLElement;
  providerInstruction?: HTMLElement;
  prompt: HTMLTextAreaElement;
  send: HTMLButtonElement;
  turnStop: HTMLButtonElement;
  newConversation: HTMLButtonElement;
  fileSelection: HTMLDetailsElement;
  fileSelectionToggle: HTMLElement;
  fileSelectionActive: HTMLElement;
  fileSelectionMenu: HTMLElement;
  fileSelectionAnnouncement: HTMLElement;
  addImage: HTMLButtonElement;
  discoverProviders: HTMLButtonElement;
  kill: HTMLButtonElement;
  composer: HTMLElement;
}
