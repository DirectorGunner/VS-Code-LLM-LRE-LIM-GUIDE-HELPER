import assert from "node:assert/strict";
import test from "node:test";

import { ConversationViewState, normalizeSerializedPanelState } from "../../extension/src/conversationViewState";

test("same-tab workflow navigation preserves Back without transcript state", () => {
  const state = new ConversationViewState();
  state.navigate("workflows");
  state.navigate("workflow-detail", "workflow-1");
  assert.deepEqual(state.snapshot(), { screen: "workflow-detail", previousScreen: "workflows", selectedWorkflowId: "workflow-1" });
  state.back();
  assert.deepEqual(state.snapshot(), { screen: "workflows" });
});

test("serializer healing accepts metadata only and repairs invalid detail state", () => {
  assert.deepEqual(normalizeSerializedPanelState({ conversationId: " c ", screen: "workflow-detail", prompt: "must not persist" }), {
    conversationId: "c", screen: "workflows",
  });
  assert.equal(normalizeSerializedPanelState({ screen: "chat" }), undefined);
  const state = new ConversationViewState();
  state.restore({ screen: "unknown", selectedWorkflowId: "ignored" });
  assert.deepEqual(state.snapshot(), { screen: "chat" });
});
