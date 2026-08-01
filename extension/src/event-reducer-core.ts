/** In-place reducer loop for unseen durable run/sequence events. */

import type { WireEvent } from "./webviewProtocol";
import {
  LEGACY_RUN_ID,
  TOOL_ERROR,
  TURN_CLOSE_MARKERS,
  type ApprovalCard,
  type ApprovalCardStatus,
  type ProviderActivityCard,
  type ReducerOp,
  type ReducerState,
  type ToolCard,
  type TranscriptMessage,
} from "./event-reducer-types";
import {
  appendTimeline,
  approvalAuditOf,
  approvalQuestionsOf,
  chatMessageOf,
  cleanRunId,
  decodeBody,
  finalTerminalState,
  legacyFinalizationText,
  providerActivityGroup,
  providerActivityOf,
  processCardOf,
  replaceApproval,
  replaceProviderActivity,
  scopedCorrelation,
  timelineIdentity,
  toolNameOf,
  turnTerminalState,
  updateCard,
} from "./event-reducer-support";

/** Mutate reducer state in place and return operations for unseen run/sequence events. */
export function reduceEvents(
  state: ReducerState,
  events: readonly WireEvent[],
  defaultRunId = LEGACY_RUN_ID,
): ReducerOp[] {
  const ops: ReducerOp[] = [];
  for (const ev of events) {
    const agentRunId = cleanRunId(ev.agent_run_id) ?? defaultRunId;
    const eventKey = timelineIdentity(agentRunId, ev.sequence_no);
    if (state.seenEventKeys.has(eventKey)) continue;
    state.seenEventKeys.add(eventKey);
    const body = decodeBody(ev);
    switch (ev.event_kind) {
      case "chat_message": {
        if (ev.marker !== "point") break;
        const message = chatMessageOf(body, ev);
        if (!message) break;
        state.sawChatMessages = true;
        state.transcript.push(message);
        appendTimeline(state, { kind: "message", key: eventKey, agentRunId, sequenceNo: ev.sequence_no, message });
        ops.push({ kind: "chatMessage", message });
        break;
      }
      case "tool_call": {
        const correlationId = ev.correlation_id ?? eventKey;
        const correlationKey = scopedCorrelation(agentRunId, correlationId);
        if (ev.marker === "open") {
          const existing = state.cards.get(correlationKey);
          if (existing) break;
          const tool = toolNameOf(ev, body);
          const card: ToolCard = {
            timelineKey: eventKey,
            agentRunId,
            sequenceNo: ev.sequence_no,
            correlationId,
            tool,
            status: "running",
            summary: ev.summary ?? "",
            ...processCardOf(tool, body, undefined, "running"),
          };
          state.cards.set(correlationKey, card);
          appendTimeline(state, { kind: "tool", key: eventKey, agentRunId, sequenceNo: ev.sequence_no, card });
          ops.push({ kind: "toolCard", card });
        } else if (ev.marker === "close_ok") {
          const card = updateCard(state, agentRunId, correlationId, "ok", ev, body, eventKey);
          ops.push({ kind: "toolCard", card });
        } else if (ev.marker === "close_fail" || ev.marker === "close_canceled") {
          const policyBlocked = ev.marker === "close_fail" && !!ev.code && ev.code !== TOOL_ERROR;
          const card = updateCard(state, agentRunId, correlationId, policyBlocked ? "blocked" : "error", ev, body, eventKey);
          ops.push({ kind: "toolCard", card });
          if (policyBlocked) {
            ops.push({ kind: "blockedTool", correlationId, summary: card.summary, code: ev.code ?? undefined });
          }
        }
        break;
      }
      case "approval": {
        const correlationId = ev.correlation_id ?? eventKey;
        const correlationKey = scopedCorrelation(agentRunId, correlationId);
        if (ev.marker === "open") {
          const prior = state.approvals.get(correlationKey);
          const questions = approvalQuestionsOf(body);
          const audit = approvalAuditOf(body);
          const approval: ApprovalCard = {
            timelineKey: prior?.timelineKey ?? eventKey,
            agentRunId,
            sequenceNo: prior?.sequenceNo ?? ev.sequence_no,
            correlationId,
            status: "pending",
            summary: ev.summary ?? "tool requires approval",
            ...(questions ? { questions } : {}),
            ...(audit ? { audit } : {}),
          };
          state.approvals.set(correlationKey, approval);
          if (prior) replaceApproval(state, prior.timelineKey, approval);
          else appendTimeline(state, { kind: "approval", key: eventKey, agentRunId, sequenceNo: ev.sequence_no, approval });
          ops.push({ kind: "approvalRequest", approval });
        } else if (ev.marker === "declined" || ev.marker === "resolved" || ev.marker === "timed_out") {
          const prior = state.approvals.get(correlationKey);
          const decision = body.decision;
          const status: ApprovalCardStatus =
            ev.marker === "timed_out" ? "timed_out" : ev.marker === "declined" || decision === "denied" ? "denied" : "approved";
          const approval: ApprovalCard = {
            timelineKey: prior?.timelineKey ?? eventKey,
            agentRunId,
            sequenceNo: prior?.sequenceNo ?? ev.sequence_no,
            correlationId,
            status,
            summary: ev.summary ?? prior?.summary ?? "approval resolved",
            code: ev.code ?? undefined,
            ...(prior?.questions ? { questions: prior.questions } : {}),
            ...(prior?.audit ? { audit: prior.audit } : {}),
          };
          state.approvals.set(correlationKey, approval);
          if (prior) replaceApproval(state, prior.timelineKey, approval);
          else appendTimeline(state, { kind: "approval", key: eventKey, agentRunId, sequenceNo: ev.sequence_no, approval });
          ops.push({ kind: "approvalUpdate", approval });
          if (status === "denied") {
            ops.push({ kind: "blockedTool", correlationId, summary: approval.summary, code: ev.code ?? undefined });
          }
        }
        break;
      }
      case "provider_activity": {
        if (ev.marker !== "point") break;
        const revision = providerActivityOf(body, ev, eventKey);
        if (!revision) break;
        const groupId = providerActivityGroup(body, ev, revision);
        const activityKey = scopedCorrelation(agentRunId, `provider-activity:${revision.transportId}:${groupId}`);
        const prior = state.providerActivities.get(activityKey);
        if (prior) {
          prior.revisions.push(revision);
          prior.partial ||= revision.partial;
          replaceProviderActivity(state, prior.timelineKey, prior);
          ops.push({ kind: "providerActivity", activity: prior });
          break;
        }
        const activity: ProviderActivityCard = {
          timelineKey: eventKey,
          agentRunId,
          sequenceNo: ev.sequence_no,
          groupId,
          providerId: revision.providerId,
          transportId: revision.transportId,
          partial: revision.partial,
          revisions: [revision],
        };
        state.providerActivities.set(activityKey, activity);
        appendTimeline(state, { kind: "providerActivity", key: eventKey, agentRunId, sequenceNo: ev.sequence_no, activity });
        ops.push({ kind: "providerActivity", activity });
        break;
      }
      case "turn": {
        if (ev.marker === "open") state.turnState = "running";
        if (TURN_CLOSE_MARKERS.has(ev.marker)) {
          state.turnState = "idle";
          ops.push({ kind: "turnDone", terminalState: turnTerminalState(ev, body) });
        }
        break;
      }
      case "finalization": {
        state.terminal = true;
        state.turnState = "idle";
        state.terminalState = finalTerminalState(ev, body);
        const legacyText = ev.marker === "close_ok" && !state.sawChatMessages
          ? legacyFinalizationText(ev, body)
          : undefined;
        if (legacyText) {
          const message: TranscriptMessage = { role: "assistant", text: legacyText, source: "driven" };
          const key = timelineIdentity(agentRunId, ev.sequence_no);
          if (!state.timelineIndex.has(key)) {
            state.transcript.push(message);
            appendTimeline(state, { kind: "message", key, agentRunId, sequenceNo: ev.sequence_no, message });
          }
          ops.push({ kind: "assistantText", text: legacyText });
        }
        ops.push({ kind: "runDone", terminalState: state.terminalState });
        break;
      }
      case "subagent": {
        const correlationId = ev.correlation_id ?? eventKey;
        if (ev.marker === "open") {
          const correlationKey = scopedCorrelation(agentRunId, correlationId);
          if (state.cards.has(correlationKey)) break;
          const card: ToolCard = {
            timelineKey: eventKey,
            agentRunId,
            sequenceNo: ev.sequence_no,
            correlationId,
            tool: "subagent",
            status: "running",
            summary: ev.summary ?? "subagent started",
          };
          state.cards.set(correlationKey, card);
          appendTimeline(state, { kind: "tool", key: eventKey, agentRunId, sequenceNo: ev.sequence_no, card });
          ops.push({ kind: "toolCard", card });
        } else if (TURN_CLOSE_MARKERS.has(ev.marker)) {
          const status = ev.marker === "close_ok" ? "ok" : "error";
          ops.push({ kind: "toolCard", card: updateCard(state, agentRunId, correlationId, status, ev, body, eventKey) });
        }
        break;
      }
      default:
        break;
    }
  }
  return ops;
}
