/** Conversation controller receipt and replay responsibilities: the refusal codes that carry a durable receipt, the workspace binding a start needs, and the replay of one prior leg. */

import {
  reduceEvents,
} from "./eventReducer";
import {
  assertOk,
  cleanOptional,
  verifyReplayPage,
} from "./conversationControllerSupport";
import { sameWorkspaceRoot } from "./sessionClient";

import { ConversationControllerCapabilities } from "./conversation-capabilities";

/** Refusals that carry the durable identifiers of an effect this request already produced. */
export const RECEIPT_CONFLICT_CODES = ["DENIED_CLIENT_REQUEST_IN_PROGRESS", "DENIED_CLIENT_REQUEST_REPLAYED"];

export abstract class ConversationControllerReceipts extends ConversationControllerCapabilities {

  /** Bind every new run to the immutable activation workspace and fail configured/stale daemons closed. */
  protected startWorkspaceBinding(): { workspaceRoot: string; legacy: boolean } | undefined {
    const workspaceRoot = cleanOptional(this.activationRoot.workspaceRoot);
    const kaizenRoot = cleanOptional(this.activationRoot.kaizenRoot);
    if (!this.activationRoot.available || !workspaceRoot) {
      this.banner = { message: "Open a workspace before starting a conversation.", code: "DENIED_WORKSPACE_UNAVAILABLE" };
      return undefined;
    }
    if (!this.workspaceTargeting) {
      if (this.activationRoot.source === "seeded" && kaizenRoot && sameWorkspaceRoot(kaizenRoot, workspaceRoot)) return { workspaceRoot, legacy: true };
      this.banner = { message: "The connected daemon cannot target this configured workspace. Stop it and restart the visible daemon from this workspace.", code: "DENIED_WORKSPACE_TARGETING_UNSUPPORTED" };
      return undefined;
    }
    if (!sameWorkspaceRoot(this.workspaceTargeting.workspace_root, workspaceRoot)) {
      this.banner = { message: "The connected daemon is bound to a different workspace. Stop it and restart the visible daemon from this workspace.", code: "DENIED_WORKSPACE_BINDING_MISMATCH" };
      return undefined;
    }
    return { workspaceRoot, legacy: false };
  }

  /** Backfill one prior leg by cursor, degrading fidelity instead of failing restoration. */
  protected async replayDrivenLeg(runId: string): Promise<void> {
    let cursor = 0;
    try {
      for (let page = 0; page < 1_000; page += 1) {
        const replay = await (this.historyReadClient ?? this.client).eventsOnce(runId, cursor, 500);
        assertOk(replay, `Driven replay failed for ${runId}`);
        const { events, cursor: next } = verifyReplayPage(replay, runId, cursor);
        this.captureOmittedMessages(events, runId);
        reduceEvents(this.reducer, events, runId);
        if (events.length === 0 || next <= cursor) return;
        cursor = next;
      }
      this.mergeContinuationNotice({ omittedMessages: 1 }, "Prior conversation replay exceeded its safety bound.");
    } catch {
      this.mergeContinuationNotice({ omittedMessages: 1 }, "Some prior durable messages could not be replayed.");
    }
  }
}
