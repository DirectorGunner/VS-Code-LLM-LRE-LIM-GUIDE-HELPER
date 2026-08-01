import assert from "node:assert/strict";
import { test } from "node:test";

import { ConversationController, RUN_CURSORS_KEY } from "../../extension/src/conversationController";
import type { StagedContext } from "../../extension/src/contextStager";
import { Backend, chat, claudeCapability, fileContext, localCapability, MemoryMemento, prompts, Renderer, stagedImage } from "./conversationControllerHelpers";

function selectionContext(id = "ctx-selection"): StagedContext {
  return {
    ref: {
      id,
      kind: "selection",
      source_path: "src/app.ts",
      range: { start: { line: 1, character: 2 }, end: { line: 1, character: 5 } },
      snapshot_ref: `sha256:${"a".repeat(64)}`,
      sha256: "a".repeat(64),
      bytes: 3,
      encoding: "utf-8",
    },
    label: "app.ts:2-2",
    bytes: 3,
    tokensEstimate: 1,
    absolutePath: "/abs/src/app.ts",
  };
}

test("governed context crosses start and turn envelopes exactly, clears only on durable acceptance, and survives denial", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = {
    status: "OK",
    engines: [localCapability({ features: {
      streaming: false, image_attachments: false, governed_context: true, diff_snapshots: false, writer_leasing: false,
    } })],
  };
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  const renderer = new Renderer("context");
  await controller.initialize();
  controller.attach(renderer);
  assert.equal(controller.addContext(fileContext()), true);
  await controller.handle({ type: "userPrompt", prompt: "first", requestToken: "p1" });
  assert.deepEqual(backend.starts[0].context_refs, [fileContext().ref]);
  assert.equal(renderer.snapshot?.contextChips.length, 1, "request acknowledgement alone does not discard context");
  backend.emit([chat(1, "user", "first")], "idle");
  assert.equal(renderer.snapshot?.contextChips.length, 0, "durable user event clears the submitted context");

  assert.equal(controller.addContext(selectionContext()), true);
  backend.turnResponse = { status: "DENIED", code: "DENIED_CONTEXT_INVALID", message: "context denied" };
  await controller.handle({ type: "userPrompt", prompt: "second", requestToken: "p2" });
  assert.deepEqual(backend.turnEnvelopes.at(-1)?.context_refs, [selectionContext().ref]);
  assert.equal(renderer.snapshot?.contextChips.length, 1, "daemon denial preserves the complete composer context envelope");
  assert.equal(renderer.snapshot?.banner?.code, "DENIED_CONTEXT_INVALID");

  backend.turnResponse = { status: "OK" };
  await controller.handle({ type: "userPrompt", prompt: "second", requestToken: "p3" });
  backend.emit([chat(2, "user", "second")], "idle");
  assert.equal(renderer.snapshot?.contextChips.length, 0);
  controller.dispose();
});

test("opaque traversal reference reaches the normal start envelope and preserves zero-session denial", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = { status: "OK", engines: [claudeCapability()] };
  backend.startResponse = { status: "DENIED", code: "DENIED_CONTEXT_INVALID", message: "context denied" };
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  const renderer = new Renderer("traversal");
  await controller.initialize();
  controller.attach(renderer);
  await controller.handle({
    type: "profileChange", engine: "claude",
    profile: {
      model: "account-model-a", reasoning_effort: "low", max_turns: 8,
      permission_mode: "plan", auth_mode: "subscription",
    },
  });
  const invalid: StagedContext = {
    ref: { id: "traversal-reference", kind: "file", source_path: "../outside.txt" },
    label: "outside.txt",
    bytes: 0,
    tokensEstimate: 0,
    absolutePath: "/abs/outside.txt",
  };
  assert.equal(controller.addContext(invalid), true, "host envelope accepts the bounded opaque reference");
  await controller.handle({ type: "userPrompt", prompt: "bounded traversal probe", requestToken: "traversal-reference" });
  assert.deepEqual(backend.starts[0].context_refs, [invalid.ref]);
  assert.equal(renderer.snapshot?.banner?.code, "DENIED_CONTEXT_INVALID");
  assert.equal(renderer.snapshot?.conversation, null, "daemon denial creates no accepted session");
  assert.deepEqual(renderer.snapshot?.contextChips.map((item) => item.sourcePath), ["../outside.txt"]);
  controller.dispose();
});

test("an engine that explicitly advertises governed_context:false keeps basic chat usable while staging stays dark", async () => {
  const backend = new Backend();
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  const renderer = new Renderer("dark");
  await controller.initialize();
  controller.attach(renderer);
  assert.equal(controller.supportsGovernedContext(), false);
  assert.equal(controller.addContext(fileContext()), false);
  assert.equal(renderer.snapshot?.contextChips.length, 0);
  assert.equal(renderer.snapshot?.banner?.code, "DENIED_CONTEXT_UNSUPPORTED");
  await controller.handle({ type: "userPrompt", prompt: "plain chat still works" });
  assert.equal(backend.starts.length, 1);
  assert.equal(backend.starts[0].context_refs, undefined);
  controller.dispose();
});

test("image attachments cross start/turn envelopes, queue ownership, and denial preservation without raw bytes", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = {
    status: "OK",
    engines: [localCapability({ features: {
      streaming: false, image_attachments: true, governed_context: false, diff_snapshots: false, writer_leasing: false,
    } })],
  };
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  const renderer = new Renderer("images");
  await controller.initialize();
  controller.attach(renderer);
  assert.equal(controller.addImage(stagedImage()), true);
  await controller.handle({ type: "userPrompt", prompt: "inspect", requestToken: "image-start" });
  assert.deepEqual(backend.starts[0].attachments, [stagedImage().ref]);
  for (const attachment of backend.starts[0].attachments ?? []) {
    assert.equal("data" in attachment || "base64" in attachment || "bytes_base64" in attachment, false);
  }
  assert.equal(renderer.snapshot?.imageChips.length, 1);
  backend.emit([chat(1, "user", "inspect")], "idle");
  assert.equal(renderer.snapshot?.imageChips.length, 0);

  assert.equal(controller.addImage(stagedImage("image-2")), true);
  backend.turnResponse = { status: "DENIED", code: "DENIED_ATTACHMENT_INVALID" };
  await controller.handle({ type: "userPrompt", prompt: "again", requestToken: "image-denied" });
  assert.deepEqual(backend.turnEnvelopes.at(-1)?.attachments, [stagedImage("image-2").ref]);
  assert.equal(renderer.snapshot?.imageChips.length, 1, "denial preserves staged image metadata");
  controller.dispose();
});

test("transcript-seeded continuation shows reduced fidelity without replaying old artifact bytes", async () => {
  const memory = new MemoryMemento();
  await memory.update(RUN_CURSORS_KEY, { session_id: "session-1", agent_run_id: "run-old" });
  const backend = new Backend();
  backend.listResponse = {
    status: "OK",
    sessions: [{
      session_id: "session-1", controller: "driven", engine: "claude", latest_run_id: "run-old",
      latest_run_state: "terminal", latest_terminal_state: "failure", resumable: true,
      runs: [{ id: "run-old", terminal: true, terminal_state: "failure", turn_state: "terminal",
        profile: { model: "opus", permission_mode: "plan", auth_mode: "subscription" } }],
    }],
  };
  backend.capabilitiesResponse = { status: "OK", engines: [localCapability({ id: "claude", auth_modes: ["subscription"] })] };
  backend.turnResponse = { status: "OK", session_id: "session-1", agent_run_id: "run-new", transcript_seeded: true };
  const controller = new ConversationController(memory, backend.factory, prompts());
  const renderer = new Renderer("fidelity");
  await controller.initialize();
  controller.attach(renderer);
  await controller.handle({ type: "userPrompt", prompt: "continue" });
  assert.equal(renderer.snapshot?.conversation?.continuationNotice?.mode, "reduced");
  assert.match(renderer.snapshot?.conversation?.continuationNotice?.message ?? "", /old artifact bytes were not replayed/i);
  const notice = renderer.snapshot?.conversation?.continuationNotice as unknown as Record<string, unknown> | undefined;
  assert.equal(notice ? Object.hasOwn(notice, "snapshot_ref") : false, false);
  for (const entry of renderer.snapshot?.history.entries ?? []) {
    assert.equal(Object.hasOwn(entry, "snapshot_ref"), false);
  }
  controller.dispose();
});
