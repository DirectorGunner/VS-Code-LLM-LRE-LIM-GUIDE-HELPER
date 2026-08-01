import assert from "node:assert/strict";
import { test } from "node:test";

import {
  emptyState,
  reduceEvents,
} from "../../extension/src/eventReducer";
import type { WireEvent } from "../../extension/src/webviewProtocol";

test("provider-visible lifecycle revisions stay append-only, chronological, and partial after a capture gap", () => {
  const state = emptyState();
  const activity = (sequence_no: number, capture_kind: string, display_text: string, visibility = "displayed_to_user"): WireEvent => ({
    sequence_no,
    agent_run_id: "observed-run",
    event_kind: "provider_activity",
    marker: "point",
    turn_id: "vendor-turn-1",
    body: JSON.stringify({
      provider_io_id: `pio-${sequence_no}`,
      capture_kind,
      visibility,
      provider_id: "codex",
      transport_id: "codex-vscode",
      source_timestamp: `2026-07-22T18:24:0${sequence_no}Z`,
      display_text,
    }),
  });
  reduceEvents(state, [
    activity(1, "visible_reasoning_summary", "Inspecting the workspace"),
    activity(2, "action_progress", "Reading files"),
    activity(3, "action_progress", "Reading files"),
    activity(4, "gap", "Provider-visible content may be missing", "capture_gap"),
  ]);
  assert.equal(state.timeline.length, 1);
  assert.equal(state.timeline[0]?.kind, "providerActivity");
  if (state.timeline[0]?.kind !== "providerActivity") return;
  assert.deepEqual(state.timeline[0].activity.revisions.map((revision) => [
    revision.sequenceNo, revision.captureKind, revision.text,
  ]), [
    [1, "visible_reasoning_summary", "Inspecting the workspace"],
    [2, "action_progress", "Reading files"],
    [3, "action_progress", "Reading files"],
    [4, "gap", "Provider-visible content may be missing"],
  ], "identical consecutive provider-visible events remain separate durable revisions");
  assert.equal(state.timeline[0].activity.partial, true);
  assert.equal(state.timeline[0].activity.revisions[3]?.partial, true);
  assert.equal(state.providerActivities.size, 1);
});

test("every durable provider capture kind accepted by the backend replays", () => {
  const state = emptyState();
  const kinds = [
    "user_prompt",
    "assistant_delta",
    "assistant_message",
    "assistant_final",
    "visible_reasoning_summary",
    "action_start",
    "action_progress",
    "action_result",
    "approval_request",
    "approval_result",
    "error",
    "status",
    "session_start",
    "session_end",
    "gap",
  ];
  reduceEvents(state, kinds.map((capture_kind, index) => ({
    sequence_no: index + 1,
    agent_run_id: "provider-run",
    event_kind: "provider_activity",
    marker: "point",
    turn_id: "provider-turn",
    body: JSON.stringify({
      provider_io_id: `pio-${index + 1}`,
      capture_kind,
      visibility: capture_kind === "gap" ? "capture_gap" : "displayed_to_user",
      provider_id: "claude",
      transport_id: "claude-cli",
      display_text: capture_kind,
    }),
  })));
  assert.equal(state.timeline.length, 1);
  assert.equal(state.timeline[0]?.kind, "providerActivity");
  if (state.timeline[0]?.kind !== "providerActivity") return;
  assert.deepEqual(
    state.timeline[0].activity.revisions.map((revision) => revision.captureKind),
    kinds,
  );
});

test("provider activity rejects malformed or hidden-only projections without affecting replay", () => {
  const state = emptyState();
  const malformed: WireEvent[] = [
    { sequence_no: 1, event_kind: "provider_activity", marker: "point", body: JSON.stringify({ capture_kind: "status" }) },
    { sequence_no: 2, event_kind: "provider_activity", marker: "point", body: JSON.stringify({ provider_io_id: "pio", capture_kind: "hidden_reasoning", visibility: "displayed_to_user", provider_id: "codex", transport_id: "codex-cli" }) },
    { sequence_no: 3, event_kind: "provider_activity", marker: "point", body: JSON.stringify({ provider_io_id: "pio", capture_kind: "status", visibility: "hidden", provider_id: "codex", transport_id: "codex-cli" }) },
  ];
  assert.deepEqual(reduceEvents(state, malformed), []);
  assert.equal(state.timeline.length, 0);
  assert.deepEqual(reduceEvents(state, malformed), [], "replayed malformed rows remain idempotent");
});
