/** Bounded status-feed folding and live-turn status-strip projection. */

import type { ConversationSnapshot, StatusFeedStep } from "../webviewProtocol.js";
import { uiText } from "./uiText.js";

const STATUS_STRIP_LIMIT = 200;
let statusStrip: HTMLElement;
let statusStripText: HTMLElement;
let statusStripElapsed: HTMLElement;
let snapshotReader: () => ConversationSnapshot | null;
let submittedPromptReader: () => boolean;
let statusStripSteps: StatusFeedStep[] = [];
let statusStepArrivalAt = 0;
let liveTurnEvent: { text: string; at: number } = { text: "", at: 0 };
let liveTurnEventKey = "";
let turnActivityStartedAt: number | undefined;
let timerStarted = false;

export function configureStatusStrip(
  elements: { strip: HTMLElement; text: HTMLElement; elapsed: HTMLElement },
  readSnapshot: () => ConversationSnapshot | null,
  hasSubmittedPrompt: () => boolean,
): void {
  statusStrip = elements.strip;
  statusStripText = elements.text;
  statusStripElapsed = elements.elapsed;
  snapshotReader = readSnapshot;
  submittedPromptReader = hasSubmittedPrompt;
  if (!timerStarted) {
    timerStarted = true;
    window.setInterval(() => {
      const next = currentSnapshot();
      if (next && !statusStrip.hidden && turnActivityStartedAt !== undefined) renderStatusStrip(next);
    }, 1_000);
  }
}

/** Show immediate local submission truth before the daemon emits its first status step. */
export function beginStatusTurn(): void {
  turnActivityStartedAt = Date.now();
  liveTurnEvent = { text: "", at: 0 };
  liveTurnEventKey = "";
  statusStrip.hidden = false;
  statusStripText.textContent = uiText.turnActivity.submitting;
  statusStripElapsed.textContent = uiText.turnActivity.elapsed("0s");
}

function currentSnapshot(): ConversationSnapshot | null {
  return snapshotReader();
}

function submittedPromptPending(): boolean {
  return submittedPromptReader();
}

/**
 * UIX-017: fold incremental status steps into the bounded rolling buffer. reset replaces the buffer (daemon
 * restart / seq rewind); otherwise steps are appended in seq order and deduplicated by seq so a snapshot
 * fold and a later broadcast never double-count the same step.
 */
export function ingestStatusFeed(steps: readonly StatusFeedStep[], reset: boolean): void {
  if (reset) statusStripSteps = [];
  if (steps.length > 0) {
    const seen = new Set(statusStripSteps.map((step) => step.seq));
    let admitted = false;
    for (const step of steps) {
      if (seen.has(step.seq)) continue;
      seen.add(step.seq);
      statusStripSteps.push(step);
      admitted = true;
    }
    statusStripSteps.sort((left, right) => left.seq - right.seq);
    if (statusStripSteps.length > STATUS_STRIP_LIMIT) statusStripSteps = statusStripSteps.slice(-STATUS_STRIP_LIMIT);
    // A newly folded step is fresh; timestamp it so a later streaming turn event can still win by arrival.
    if (admitted) statusStepArrivalAt = Date.now();
  }
  renderStatusStrip(currentSnapshot());
}

/**
 * UIX-009/017: derive the freshest live turn event the transcript already carries and record it with its
 * arrival time. Priority within the live-event class: streaming reply (with a growing char count) beats a
 * running tool span; a landed durable reply / terminal state supersedes both. `text` empty clears it so a
 * stale event never keeps winning the freshness race after the turn ends.
 */
export function observeLiveTurnEvent(next: ConversationSnapshot): void {
  const conversation = next.conversation;
  const turnActive = submittedPromptPending() || next.pendingPrompt || conversation?.state === "running";
  let text = "";
  if (turnActive) {
    const streaming = next.streamingBubble?.text ?? "";
    if (streaming.length > 0) {
      text = uiText.turnActivity.respondingSized(streaming.length);
    } else {
      const runningTool = [...next.timeline].reverse().find((item) => item.kind === "tool" && item.card.status === "running");
      if (runningTool && runningTool.kind === "tool") text = uiText.turnActivity.tool(runningTool.card.tool);
    }
  } else if (conversation?.state === "terminal" && conversation.terminalState === "success") {
    // The durable assistant reply landed and the turn settled successfully.
    text = uiText.turnActivity.replied;
  }
  // Only advance the arrival clock when the event's identity changes, so an unchanged event does not keep
  // beating an equally fresh backend step forever.
  const key = `${text}`;
  if (key !== liveTurnEventKey) {
    liveTurnEventKey = key;
    liveTurnEvent = { text, at: text ? Date.now() : 0 };
  } else if (text) {
    liveTurnEvent.text = text;
  } else {
    liveTurnEvent = { text: "", at: 0 };
  }
}

/**
 * UIX-017 PRIORITY RULE (the single documented selector for what the strip shows):
 *   active turn events > active turn ring steps > shared discovery/daemon steps > synthesized local state > daemon state.
 * Within the top three, freshness wins by arrival time so the strip never sits on backend-dispatch once any
 * newer signal (a streaming delta, a newer ring step) is observable. Synthesized local states cover the
 * pre-backend window (submitting/starting) and out-of-band conditions (reconnecting/stop requested). The
 * elapsed timer renders at the strip's right, left of the icon-only Stop, while a turn is active (UIX-009).
 */
export function renderStatusStrip(next: ConversationSnapshot | null): void {
  const conversation = next?.conversation;
  const running = next !== null && (submittedPromptPending() || next.pendingPrompt || conversation?.state === "running");
  const reconnecting = next?.banner?.code === "DAEMON_UNREACHABLE" && turnActivityStartedAt !== undefined;
  const failed = !running && !reconnecting && conversation?.state === "terminal" && !!conversation.terminalState && conversation.terminalState !== "success";
  if (running || reconnecting) {
    if (turnActivityStartedAt === undefined) turnActivityStartedAt = Date.now();
  } else {
    turnActivityStartedAt = undefined;
  }

  const stepLine = (step: StatusFeedStep): string => uiText.statusStrip.step(step.scope, step.stage, step.state, step.code);
  const turnStep = [...statusStripSteps].reverse().find((step) => step.scope.startsWith("turn:"));
  const sharedStep = [...statusStripSteps].reverse().find((step) => !step.scope.startsWith("turn:"));
  const newestStep = statusStripSteps.at(-1);
  const runtimeActivity = next?.localRuntimeActivity;
  const runtimeLine = runtimeActivity ? uiText.statusStrip.runtime(runtimeActivity.platform, runtimeActivity.state) : "";
  const daemonLine = next ? uiText.statusStrip.daemon(next.connection.state) : uiText.statusStrip.checking;

  // Selector: pick the freshest of the active-turn signals (live event vs turn ring step) by arrival time,
  // then fall back to a shared daemon/discovery step, synthesized local state, and current daemon truth.
  let line = "";
  if (next && (running || reconnecting || failed)) {
    if (failed) {
      line = uiText.turnActivity.stopped(conversation?.terminalState ?? "failed");
    } else if (reconnecting) {
      line = uiText.turnActivity.reconnecting;
    } else if (next.turnStop.state === "requested" || next.turnStop.state === "stopping") {
      line = uiText.turnActivity.stopRequested;
    } else {
      const liveText = liveTurnEvent.text;
      const preferLive = liveText && (!turnStep || liveTurnEvent.at >= statusStepArrivalAt);
      if (preferLive) {
        line = liveText;
      } else if (turnStep) {
        line = stepLine(turnStep);
      } else if (liveText) {
        line = liveText;
      } else if (sharedStep) {
        line = stepLine(sharedStep);
      } else if (conversation && conversation.state === "running" && !next.pendingPrompt) {
        line = uiText.turnActivity.working;
      } else if (conversation) {
        line = uiText.turnActivity.starting;
      } else {
        line = uiText.turnActivity.submitting;
      }
    }
  } else {
    const runtimeNewerThanStep = !!runtimeActivity && (!newestStep || runtimeActivity.changedAt >= statusStepArrivalAt);
    const runtimeTransitioning = runtimeActivity?.state === "starting" || runtimeActivity?.state === "stopping";
    const liveNewest = !!liveTurnEvent.text &&
      (!newestStep || liveTurnEvent.at >= statusStepArrivalAt) &&
      (!runtimeActivity || liveTurnEvent.at >= runtimeActivity.changedAt);
    if (runtimeLine && runtimeTransitioning && runtimeNewerThanStep) {
      line = runtimeLine;
    } else if (next?.connection.state === "stopped" || next?.connection.state === "unavailable") {
      // Current transport truth beats completed steps and terminal events from an earlier daemon lifetime.
      line = daemonLine;
    } else if (liveNewest) {
      // The turn just settled: a fresh terminal live event supersedes older shared/runtime activity.
      line = liveTurnEvent.text;
    } else if (runtimeLine && runtimeNewerThanStep) {
      // Fleet actions and Chat-originated runtime starts share this host timestamp and update immediately.
      line = runtimeLine;
    } else if (newestStep) {
      line = stepLine(newestStep);
    } else if (liveTurnEvent.text) {
      line = liveTurnEvent.text;
    }
  }

  if (!line) line = daemonLine;
  statusStrip.hidden = false;
  statusStripText.textContent = line;
  const stepHistory = statusStripSteps.slice(-12).map(stepLine).join("\n");
  statusStripText.title = line === daemonLine
    ? [daemonLine, next?.connection.detail].filter(Boolean).join("\n")
    : line === runtimeLine
      ? [runtimeLine, stepHistory].filter(Boolean).join("\n")
      : stepHistory;
  statusStripElapsed.textContent = (running || reconnecting) && turnActivityStartedAt !== undefined
    ? uiText.turnActivity.elapsed(formatElapsed(Date.now() - turnActivityStartedAt))
    : "";
}

function formatElapsed(milliseconds: number): string {
  const seconds = Math.max(0, Math.floor(milliseconds / 1_000));
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  const remainder = seconds % 60;
  if (minutes < 60) return `${minutes}m ${remainder}s`;
  return `${Math.floor(minutes / 60)}h ${minutes % 60}m`;
}

// UIX-009: the elapsed timer ticks in the strip while a turn is active, exactly as the removed
// turn-activity row did (one tick per second).
window.setInterval(() => {
  const next = currentSnapshot();
  if (next && !statusStrip.hidden && turnActivityStartedAt !== undefined) renderStatusStrip(next);
}, 1_000);
