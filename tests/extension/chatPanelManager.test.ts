import assert from "node:assert/strict";
import { test } from "node:test";

import { FakePanel, fileContextForManager, harness, settleUntil } from "./chatPanelManagerHelpers";

test("every new conversation gets an isolated panel/controller/client-facing renderer", async () => {
  const h = harness();
  const first = await h.manager.newConversation();
  const second = await h.manager.newConversation();
  assert.notStrictEqual(first, second);
  assert.deepEqual(h.manager.openConversationIds(), [first, second]);
  assert.equal(h.controllers.length, 2);
  assert.notStrictEqual(h.controllers[0], h.controllers[1]);
  assert.notStrictEqual(h.renderers[0].id, h.renderers[1].id);
  h.controllers[0].queued.push("first-only");
  assert.deepEqual(h.controllers[0].snapshot().followUpQueue.items.map((item) => item.preview), ["first-only"]);
  assert.deepEqual(h.controllers[1].snapshot().followUpQueue.items, []);

  h.renderers[0].newConversation();
  await settleUntil(() => h.manager.openConversationIds().length === 3);
  assert.equal(h.manager.openConversationIds().length, 3, "in-webview New always creates another tab");
  assert.equal(h.panels[0].disposed, false, "origin remains open");
});

test("open/focus uses MRU while explicit new never reuses an empty panel", async () => {
  const h = harness();
  const first = await h.manager.newConversation();
  const second = await h.manager.newConversation();
  h.panels[0].activate();
  assert.equal(h.manager.activeConversationId(), first);
  assert.equal(await h.manager.openOrFocus(), first);
  assert.ok(h.renderers[0].focusCount > 0);
  const third = await h.manager.newConversation();
  assert.notEqual(third, first);
  assert.notEqual(third, second);
});

test("writer conflict and complete composer envelope remain isolated to the originating panel", async () => {
  const h = harness();
  await h.manager.newConversation();
  await h.manager.newConversation();
  const envelope = "exact prompt\nwith spacing  and metadata-token";
  h.renderers[0].writerConflict(envelope);
  assert.equal(h.controllers[0].snapshot().banner?.code, "DENIED_WORKSPACE_WRITER_BUSY");
  assert.equal(h.controllers[0].composerEnvelope, envelope);
  assert.equal(h.controllers[1].snapshot().banner, undefined);
  assert.equal(h.controllers[1].composerEnvelope, undefined);
});

test("status-feed forwarding routes only to the active conversation (UIX-035)", async () => {
  const h = harness();
  await h.manager.newConversation();
  await h.manager.newConversation();
  h.panels[1].activate();
  assert.equal(h.manager.activeConversationId(), h.controllers[1].conversationId);
  const steps = [{ seq: 1, scope: "capability-refresh", stage: "snapshot", state: "finish" as const, code: "OK", elapsedMs: 4 }];
  h.manager.ingestStatusFeed(steps, false);
  assert.deepEqual(h.controllers[1].statusFeeds, [{ steps, reset: false }], "the active controller receives the steps");
  assert.deepEqual(h.controllers[0].statusFeeds, [], "an inactive tab receives no foreign backend trail");
});

test("one shared poll fans out to all panels and panel creation adds no list request", async () => {
  const h = harness({ listResponse: { status: "OK", sessions: [{ session_id: "s", title: "Title" }] } });
  await h.manager.initialize();
  assert.equal(h.list.calls, 1);
  await h.manager.newConversation();
  await h.manager.newConversation();
  await h.manager.newConversation();
  assert.equal(h.list.calls, 1);
  const before = h.controllers.map((controller) => controller.refreshed);
  await h.manager.refreshSessions();
  assert.equal(h.list.calls, 2);
  assert.deepEqual(h.controllers.map((controller, index) => controller.refreshed - before[index]), [1, 1, 1]);
});

test("opening history performs one explicit read while initialization remains an automatic poll", async () => {
  const h = harness();
  await h.manager.newConversation();
  await settleUntil(() => h.index.snapshot().revision === 1);
  assert.equal(h.list.pollCalls, 1);
  assert.equal(h.list.historyCalls, 0);
  await h.manager.showHistory();
  assert.equal(h.list.pollCalls, 1);
  assert.equal(h.list.historyCalls, 1);
});

test("persisted accepted identity binds immediately and refreshes past a raced stale index", async () => {
  const h = harness();
  const conversationId = await h.manager.newConversation();
  await settleUntil(() => h.index.snapshot().revision === 1);
  const callsBeforeAcceptance = h.list.calls;
  h.list.responses.push(
    { status: "OK", sessions: [] },
    {
      status: "OK",
      sessions: [{
        session_id: "session-accepted",
        latest_run_id: "run-accepted",
        latest_run_state: "terminal",
        latest_terminal_state: "failure",
      }],
    },
  );

  await h.controllers[0].memento.update("kaizen.runCursors", {
    session_id: "session-accepted",
    agent_run_id: "run-accepted",
  });

  assert.deepEqual(h.bindings, [{ conversationId, sessionId: "session-accepted", agentRunId: "run-accepted" }]);
  await settleUntil(() => (h.index.current()?.sessions as Array<Record<string, unknown>> | undefined)?.[0]?.session_id === "session-accepted");
  assert.equal(h.list.calls, callsBeforeAcceptance + 2, "one fresh poll follows a raced pre-acceptance result");
  await h.controllers[0].memento.update("kaizen.runCursors", {
    session_id: "session-accepted",
    agent_run_id: "run-accepted",
  });
  assert.equal(h.bindings.length, 1, "cursor and terminal-state writes cannot duplicate or erase the binding");
});

test("one runtime readiness event force-refreshes the active chat and rehydrates inactive chats", async () => {
  const h = harness();
  await h.manager.newConversation();
  await h.manager.newConversation();
  await h.manager.refreshActiveCapabilities();
  assert.deepEqual(h.controllers.map((controller) => controller.handled.map((message) => message.type)), [
    [],
    ["refreshCapabilities"],
  ]);
  assert.deepEqual(h.controllers.map((controller) => controller.sharedCapabilityReloads), [1, 0]);
});

test("one completed background catalog check rehydrates every open chat without probing", async () => {
  const h = harness();
  await h.manager.newConversation();
  await h.manager.newConversation();
  await h.manager.reloadCapabilitySnapshots();
  assert.deepEqual(h.controllers.map((controller) => controller.handled), [[], []]);
  assert.deepEqual(h.controllers.map((controller) => controller.sharedCapabilityReloads), [1, 1]);
});

test("UIX-021: runtime-start discovery probes once through the active chat and rehydrates inactive chats", async () => {
  const h = harness();
  await h.manager.newConversation();
  await h.manager.newConversation();
  const discovered = await h.manager.discoverActiveCapabilities();
  assert.equal(discovered, true, "an active chat took the discovery");
  // The engine-ensuring discovery (not the bare refresh) lands on the active chat only.
  assert.deepEqual(h.controllers.map((controller) => controller.handled.map((message) => message.type)), [
    [],
    ["discoverEngine"],
  ]);
  assert.deepEqual(h.controllers.map((controller) => controller.sharedCapabilityReloads), [1, 0]);
});

test("UIX-021: runtime-start discovery reports no active chat so the caller can ensure the engine directly", async () => {
  const h = harness();
  const discovered = await h.manager.discoverActiveCapabilities();
  assert.equal(discovered, false, "with no open chat there is nothing to discover into");
});

test("a panel opened during a stale session index receives the poll error instead of stale identity refresh", async () => {
  const h = harness({ listResponse: { status: "OK", sessions: [{ session_id: "stale", controller: "driven", latest_run_id: "old-run" }] } });
  await h.manager.initialize();
  await settleUntil(() => h.index.snapshot().revision === 1);
  h.list.response = new Error("current poll failed");
  await h.manager.refreshSessions();
  await h.manager.newConversation();
  assert.deepEqual(h.controllers[0].failures, ["current poll failed"]);
  assert.equal(h.controllers[0].refreshed, 0);
});

test("a transient manager initialization failure remains retryable", async () => {
  const h = harness();
  const initializeState = h.state.initialize.bind(h.state);
  let attempts = 0;
  h.state.initialize = async () => {
    attempts += 1;
    if (attempts === 1) throw new Error("transient workspace state failure");
    await initializeState();
  };
  await assert.rejects(h.manager.initialize(), /transient workspace state failure/);
  await assert.doesNotReject(h.manager.initialize());
  assert.equal(attempts, 2);
  assert.equal(h.list.calls, 1);
});

test("serializer revival restores metadata during daemon-down degradation", async () => {
  const h = harness({ listResponse: new Error("daemon down") });
  await h.state.initialize();
  const record = h.state.create("persisted-panel");
  await h.state.scopedMemento(record.conversationId).update("kaizen.runCursors", {
    session_id: "session-1",
    agent_run_id: "run-1",
    profile_hash: "hash-1",
  });
  const supplied = new FakePanel();
  const revived = await h.manager.revive(supplied, { conversationId: record.conversationId });
  assert.equal(revived, record.conversationId);
  assert.equal(h.manager.openConversationIds()[0], record.conversationId);
  assert.match(h.controllers[0].failures[0], /daemon down/);
  assert.deepEqual(h.controllers[0].memento.get("kaizen.runCursors"), {
    session_id: "session-1",
    agent_run_id: "run-1",
    profile_hash: "hash-1",
  });
});

test("dispose records recently closed; reopen creates a fresh controller for the same metadata", async () => {
  const h = harness();
  const conversationId = await h.manager.newConversation();
  const firstController = h.controllers[0];
  const firstRenderer = h.renderers[0];
  h.panels[0].dispose();
  assert.deepEqual(h.manager.openConversationIds(), []);
  assert.equal(firstController.disposed, true);
  assert.equal(firstRenderer.disposed, true);
  assert.equal(h.state.recentlyClosed()[0].conversationId, conversationId);
  assert.equal(await h.manager.reopenClosed(), conversationId);
  assert.equal(h.controllers.length, 2);
  assert.notEqual(h.controllers[1], firstController);
  assert.equal(h.state.get(conversationId)?.closedAt, undefined);
});

test("controlled close cancellation preserves draft, queue, panel, and controller", async () => {
  const h = harness();
  const conversationId = await h.manager.newConversation();
  h.renderers[0].draft(true);
  h.controllers[0].queued.push("keep queued");
  h.setAllowLoss(false);
  assert.equal(await h.manager.closePanel(conversationId), false);
  assert.equal(h.panels[0].disposed, false);
  assert.equal(h.controllers[0].disposed, false);
  assert.equal(h.controllers[0].queued.length, 1);
  h.setAllowLoss(true);
  assert.equal(await h.manager.closePanel(conversationId), true);
  assert.equal(h.panels[0].disposed, true);
});

test("manager shutdown disposes runtime objects without falsely marking tabs recently closed", async () => {
  const h = harness();
  const conversationId = await h.manager.newConversation();
  h.manager.dispose();
  assert.equal(h.controllers[0].disposed, true);
  assert.equal(h.renderers[0].disposed, true);
  assert.equal(h.state.get(conversationId)?.closedAt, undefined);
});

test("history selection reuses only a genuinely empty active panel and otherwise opens a new tab", async () => {
  const h = harness({ listResponse: {
    status: "OK",
    sessions: [
      { session_id: "driven-1", controller: "driven", latest_run_id: "run-1", latest_run_state: "terminal", resumable: true,
        created_at: "2026-07-11T10:00:00Z", runs: [{ id: "run-1", terminal: true }] },
      { session_id: "observed-1", controller: "observed", latest_run_id: "run-o", latest_run_state: "terminal",
        created_at: "2026-07-10T10:00:00Z", runs: [{ id: "run-o", terminal: true }] },
    ],
  } });
  const empty = await h.manager.newConversation();
  await h.manager.refreshSessions();
  assert.equal(await h.manager.openHistory("driven-1", "run-1"), empty);
  assert.deepEqual(h.controllers[0].historyOpens, [["driven-1", "run-1", "driven"]]);
  assert.ok(h.renderers[0].messages.some((message) => message.type === "showChat"));

  const second = await h.manager.openHistory("observed-1", "run-o");
  assert.notEqual(second, empty, "a panel with a daemon session is never reused");
  assert.equal(h.controllers.length, 2);
  assert.deepEqual(h.controllers[1].historyOpens, [["observed-1", "run-o", "observed"]]);
});

test("draft, context chips, or queued prompts each prevent history reuse while New remains always-new", async () => {
  const h = harness({ listResponse: {
    status: "OK",
    sessions: [{ session_id: "s", controller: "driven", latest_run_id: "r", latest_run_state: "idle",
      created_at: "2026-07-11T10:00:00Z", runs: [{ id: "r", terminal: false }] }],
  } });
  await h.manager.newConversation();
  await h.manager.refreshSessions();
  h.renderers[0].draft(true);
  const fromDraft = await h.manager.openHistory("s", "r");
  assert.equal(h.controllers.length, 2);
  assert.notEqual(fromDraft, h.controllers[0].conversationId);

  const fresh = await h.manager.newConversation();
  h.controllers.at(-1)!.contexts.push(fileContextForManager("context"));
  const fromContext = await h.manager.openHistory("s", "r");
  assert.notEqual(fromContext, fresh);
  assert.equal(h.controllers.length, 4);

  const queued = await h.manager.newConversation();
  h.controllers.at(-1)!.queued.push("keep me");
  const fromQueue = await h.manager.openHistory("s", "r");
  assert.notEqual(fromQueue, queued);
  assert.equal(h.controllers.length, 6);
});

test("file viewer open reads once and posts the resolved content, and save round-trips through the host", async () => {
  const reads: string[] = [];
  const writes: Array<[string, string]> = [];
  const previewed: string[] = [];
  const store = new Map<string, string>([["docs/README.md", "# Title\nbody"]]);
  const h = harness({
    readFile: async (sourcePath) => { reads.push(sourcePath); return { label: "README.md", content: store.get(sourcePath) ?? "", fsPath: `/ws/${sourcePath}` }; },
    writeFile: async (sourcePath, content) => { writes.push([sourcePath, content]); store.set(sourcePath, content); return { fsPath: `/ws/${sourcePath}` }; },
    // UIX-077 (amended): the manager resolves the loopback preview URL and image base via the preview service.
    previewUrls: async (sourcePath) => { previewed.push(sourcePath); return { previewUri: `http://127.0.0.1:5501/tok/${sourcePath}`, previewBaseUri: "http://127.0.0.1:5501/tok/docs/" }; },
  });
  await h.manager.newConversation();
  const renderer = h.renderers[0];

  renderer.openFile("docs/README.md");
  await settleUntil(() => renderer.messages.some((message) => message.type === "fileContent"));
  assert.deepEqual(reads, ["docs/README.md"], "one open posts exactly one host read");
  const content = renderer.messages.find((message) => message.type === "fileContent");
  // UIX-077 (amended): fileContent carries the token-guarded loopback origin + workspace-relative path.
  assert.deepEqual(content, {
    type: "fileContent", sourcePath: "docs/README.md", label: "README.md", content: "# Title\nbody",
    previewUri: "http://127.0.0.1:5501/tok/docs/README.md", previewBaseUri: "http://127.0.0.1:5501/tok/docs/",
  });
  assert.deepEqual(previewed, ["docs/README.md"], "the preview URL is resolved once per open");

  renderer.saveFile("docs/README.md", "# Title\nedited");
  await settleUntil(() => renderer.messages.filter((message) => message.type === "fileContent").length === 2);
  assert.deepEqual(writes, [["docs/README.md", "# Title\nedited"]]);
  const echoed = renderer.messages.filter((message) => message.type === "fileContent").at(-1);
  assert.equal(echoed && echoed.type === "fileContent" ? echoed.content : undefined, "# Title\nedited");
  assert.equal(store.get("docs/README.md"), "# Title\nedited");
});

test("a preview-service failure leaves the viewer content usable without a loopback URL (fail open, never blank)", async () => {
  const h = harness({
    readFile: async () => ({ label: "README.md", content: "# Title", fsPath: "/ws/docs/README.md" }),
    previewUrls: async () => { throw new Error("preview service is down"); },
  });
  await h.manager.newConversation();
  const renderer = h.renderers[0];
  renderer.openFile("docs/README.md");
  await settleUntil(() => renderer.messages.some((message) => message.type === "fileContent"));
  const content = renderer.messages.find((message) => message.type === "fileContent");
  // The content still arrives; previewUri is simply absent so the HTML view shows an inert notice.
  assert.deepEqual(content, { type: "fileContent", sourcePath: "docs/README.md", label: "README.md", content: "# Title" });
});

test("file viewer open control drives host open-in-editor with the resolved path", async () => {
  const opened: string[] = [];
  const h = harness({ openInEditor: async (sourcePath) => { opened.push(sourcePath); } });
  await h.manager.newConversation();
  h.renderers[0].openInEditor("docs/GUIDE.md");
  await settleUntil(() => opened.length === 1);
  assert.deepEqual(opened, ["docs/GUIDE.md"]);
});

test("the view-selector Open file action drives the native picker once and presents the chosen file", async () => {
  let calls = 0;
  const h = harness({ pickFileForViewer: async () => { calls += 1; return { sourcePath: "docs/README.md", label: "README.md" }; } });
  await h.manager.newConversation();
  const renderer = h.renderers[0];
  renderer.openFilePicker();
  await settleUntil(() => renderer.messages.some((message) => message.type === "openFileInViewer"));
  assert.equal(calls, 1, "one action drives exactly one native dialog");
  const present = renderer.messages.find((message) => message.type === "openFileInViewer");
  assert.deepEqual(present, { type: "openFileInViewer", sourcePath: "docs/README.md", label: "README.md" });
});

test("a cancelled Open file dialog is a silent no-op", async () => {
  let calls = 0;
  const h = harness({ pickFileForViewer: async () => { calls += 1; return undefined; } });
  await h.manager.newConversation();
  const renderer = h.renderers[0];
  renderer.openFilePicker();
  await settleUntil(() => calls === 1);
  await Promise.resolve();
  assert.ok(!renderer.messages.some((message) => message.type === "openFileInViewer"), "cancellation presents nothing");
});

test("a host file read failure fails the viewer closed with one visible message", async () => {
  const h = harness({
    readFile: async () => { throw Object.assign(new Error("The file is outside the workspace"), { code: "DENIED_PATH" }); },
  });
  await h.manager.newConversation();
  const renderer = h.renderers[0];
  renderer.openFile("../secret.env");
  await settleUntil(() => renderer.messages.some((message) => message.type === "fileError"));
  const error = renderer.messages.find((message) => message.type === "fileError");
  assert.deepEqual(error, { type: "fileError", sourcePath: "../secret.env", message: "The file is outside the workspace [DENIED_PATH]" });
  assert.ok(!renderer.messages.some((message) => message.type === "fileContent"), "a failed read posts no content");
});

// --- F1 host side (UIX-012/016): file staging defers to the controller's staging predicate -----------

test("addFile stages through the permissive controller predicate before any provider selection", async () => {
  const errors: Array<{ code?: string }> = [];
  let picks = 0;
  const h = harness({
    pickFile: async () => { picks += 1; return fileContextForManager(`picked-${picks}`); },
    contextError: (error) => errors.push(error as { code?: string }),
  });
  await h.manager.newConversation();
  // The FakeController predicate is permissive pre-selection (the real controller allows staging until a
  // selected discovered capability explicitly advertises governed_context === false): the picker runs.
  h.renderers[0].actions.addFile();
  await settleUntil(() => h.controllers[0].contexts.length === 1);
  assert.equal(picks, 1, "the native picker opened once");
  assert.deepEqual(errors, [], "no denial fires for pre-selection staging");
});

test("addFile denies with DENIED_CONTEXT_UNSUPPORTED without opening the picker only when the controller refuses", async () => {
  const errors: Array<{ code?: string }> = [];
  let picks = 0;
  const h = harness({
    claudeOnlyAttachments: true, // supportsGovernedContext() === false while local_llm stays selected
    pickFile: async () => { picks += 1; return fileContextForManager("never"); },
    contextError: (error) => errors.push(error as { code?: string }),
  });
  await h.manager.newConversation();
  h.renderers[0].actions.addFile();
  await settleUntil(() => errors.length === 1);
  assert.equal(picks, 0, "the native picker never opens on a refused predicate");
  assert.equal(errors[0]?.code, "DENIED_CONTEXT_UNSUPPORTED");
  assert.equal(h.controllers[0].contexts.length, 0);
});
