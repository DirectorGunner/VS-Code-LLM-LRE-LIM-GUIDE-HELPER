import assert from "node:assert/strict";
import { test } from "node:test";
import * as crypto from "node:crypto";

import { ConversationController, RUN_CURSORS_KEY } from "../../extension/src/conversationController";
import { SessionReadClient } from "../../extension/src/sessionReadClient";
import { Backend, chat, claudeCapability, localCapability, MemoryMemento, prompts, Renderer, settleUntil } from "./conversationControllerHelpers";

function addModelIo(
  backend: Backend,
  runId: string,
  id: string,
  boundaryKind: "user_message" | "sdk_message" | "query_configuration" | "callback_input" | "revision",
  body: unknown,
  deliveryState = "committed",
): Record<string, unknown> {
  const payload = Buffer.from(JSON.stringify(body), "utf-8");
  return addRawModelIo(backend, runId, id, boundaryKind, payload, deliveryState);
}

function addRawModelIo(
  backend: Backend,
  runId: string,
  id: string,
  boundaryKind: "user_message" | "sdk_message" | "query_configuration" | "callback_input" | "revision",
  payload: Buffer,
  deliveryState = "committed",
): Record<string, unknown> {
  const entry = {
    id, created_at: `2026-07-18T00:00:${String((backend.modelIoRows.get(runId) ?? []).length).padStart(2, "0")}Z`, session_id: "session-1", agent_run_id: runId,
    direction: boundaryKind === "revision" ? "internal" : boundaryKind === "sdk_message" || boundaryKind === "callback_input" ? "inbound" : "outbound",
    boundary_kind: boundaryKind, payload_format: boundaryKind === "revision" ? "revision-json-v1" : "sdk-json-v1",
    payload_sha256: crypto.createHash("sha256").update(payload).digest("hex"), payload_bytes: payload.byteLength, delivery_state: deliveryState,
  };
  backend.modelIoRows.set(runId, [...(backend.modelIoRows.get(runId) ?? []), entry]);
  backend.modelIoPayloads.set(`${runId}\0${id}`, payload);
  return entry;
}

test("model-I/O refresh observes prepared-to-committed delivery transitions without re-downloading unchanged bytes", async () => {
  const backend = new Backend();
  backend.modelIoSupported = true;
  const row = addModelIo(backend, "run-1", "io-user", "user_message", { prompt: "hello" }, "prepared");
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  const renderer = new Renderer("model-io-transition");
  await controller.initialize();
  controller.attach(renderer);
  await controller.handle({ type: "userPrompt", prompt: "hello" });
  await settleUntil(() => renderer.snapshot?.history.modelIoAuthority === "available" && backend.modelIoCalls.length === 1);
  assert.equal(renderer.snapshot?.transcriptAuthority, "model-io");
  assert.equal(backend.modelIoChunkCalls.length, 0, "prepared metadata is current without loading payload bytes");

  row.delivery_state = "committed";
  backend.emit([{ sequence_no: 1, event_kind: "model_io", marker: "point" }], "idle");
  await settleUntil(() => backend.modelIoCalls.length >= 2 && backend.modelIoChunkCalls.length === 1 && renderer.snapshot?.transcriptAuthority === "model-io");
  assert.deepEqual(renderer.snapshot?.transcript.map(({ role, text }) => ({ role, text })), [{ role: "user", text: "hello" }]);
  assert.equal(backend.modelIoCalls.at(-1)?.afterId, undefined, "mutable delivery state requires a bounded refetch from the start");
  backend.emit([{ sequence_no: 2, event_kind: "model_io", marker: "point" }], "idle");
  await settleUntil(() => backend.modelIoCalls.length >= 3);
  assert.equal(backend.modelIoChunkCalls.length, 1, "unchanged committed rows reuse only their bounded payload-free projection");
  controller.dispose();
});

test("linked model-I/O legs compose oldest-first across continuation runs", async () => {
  const memory = new MemoryMemento();
  await memory.update(RUN_CURSORS_KEY, { session_id: "session-1", agent_run_id: "run-new" });
  const backend = new Backend();
  backend.modelIoSupported = true;
  backend.listResponse = {
    status: "OK",
    sessions: [{
      session_id: "session-1", controller: "driven", engine: "claude", latest_run_id: "run-new", latest_run_state: "idle", resumable: true,
      runs: [
        { id: "run-old", engine: "local_llm", terminal: true, terminal_state: "success", turn_state: "terminal", profile: { platform: "ollama", model: "qwen-old", permission_mode: "plan", auth_mode: "none" } },
        { id: "run-new", engine: "claude", terminal: false, turn_state: "idle", profile: { model: "account-model-a", permission_mode: "plan", auth_mode: "subscription" } },
      ],
    }],
  };
  addModelIo(backend, "run-old", "io-old", "sdk_message", { role: "assistant", text: "old leg" });
  addModelIo(backend, "run-new", "io-new", "sdk_message", { role: "assistant", text: "new leg" });
  const controller = new ConversationController(memory, backend.factory, prompts());
  const renderer = new Renderer("model-io-linked");
  await controller.initialize();
  controller.attach(renderer);
  await settleUntil(() => renderer.snapshot?.transcriptAuthority === "model-io" && renderer.snapshot.transcript.length === 2);
  assert.deepEqual(renderer.snapshot?.transcript.map(({ role, text, provider, model }) => ({ role, text, provider, model })), [
    { role: "assistant", text: "old leg", provider: "ollama", model: "qwen-old" },
    { role: "assistant", text: "new leg", provider: "claude", model: "account-model-a" },
  ]);
  assert.deepEqual(backend.modelIoCalls.slice(0, 2).map(({ runId, afterId, limit }) => ({ runId, afterId, limit })), [
    { runId: "run-old", afterId: undefined, limit: 100 }, { runId: "run-new", afterId: undefined, limit: 100 },
  ]);
  controller.dispose();
});

test("model-I/O transcript and Audit Output use the injected zero-process read client instead of the live session transport", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = { status: "OK", engines: [claudeCapability({ features: { audit_output: true } })] };
  const coldList = {
    status: "OK",
    sessions: [{
      session_id: "session-1", controller: "driven", engine: "claude", latest_run_id: "run-1", latest_run_state: "idle", resumable: true,
      runs: [
        { id: "run-old", engine: "codex", terminal: true, terminal_state: "success", turn_state: "terminal", profile: { model: "codex-old", permission_mode: "plan", auth_mode: "none" } },
        { id: "run-1", engine: "claude", terminal: false, turn_state: "idle", profile: { model: "account-model-a", permission_mode: "plan", auth_mode: "subscription" } },
      ],
    }],
  };
  const readBackend = new Backend();
  readBackend.listResponses.set("driven", coldList);
  readBackend.events.set("run-old", [chat(1, "assistant", "old durable leg")]);
  readBackend.modelIoSupported = true;
  addModelIo(readBackend, "run-1", "io-assistant", "sdk_message", { role: "assistant", text: "cold replay" });
  addModelIo(readBackend, "run-1", "io-callback", "callback_input", { callback: "tool", call_id: "call-1", input: { path: "safe.txt" } });
  const readSession = readBackend.factory({});
  const cliCalls: string[][] = [];
  const sessionReads = new SessionReadClient({
    kaizenRoot: "D:/repo",
    python: () => "D:/venv/python.exe",
    hasToken: () => false,
    cliRead: (args) => {
      cliCalls.push(args);
      const value = (flag: string) => args[args.indexOf(flag) + 1];
      if (args[0] === "session-list") {
        return readSession.list({ controller: value("--controller") as "driven", limit: Number(value("--limit")) });
      }
      if (args[0] === "session-events-read") {
        return readSession.eventsOnce(value("--agent-run-id"), Number(value("--since")), Number(value("--limit")));
      }
      const modelIoId = args.includes("--model-io-id") ? value("--model-io-id") : undefined;
      return modelIoId
        ? readSession.modelIoChunk!(value("--agent-run-id"), modelIoId, Number(value("--index")))
        : readSession.modelIo!(value("--agent-run-id"), args.includes("--after-id") ? value("--after-id") : undefined, Number(value("--limit")));
    },
  });
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts(), undefined, undefined, undefined, undefined, undefined, sessionReads);
  const renderer = new Renderer("model-io-zero-process");
  await controller.initialize();
  controller.attach(renderer);
  await controller.openHistoryConversation("session-1", "run-1", "driven");
  await settleUntil(() => renderer.snapshot?.history.modelIoAuthority === "available" && renderer.snapshot.transcript.length === 1 && renderer.snapshot.auditOutput.items.length === 2);
  assert.deepEqual(renderer.snapshot?.transcript[0], { role: "assistant", text: "cold replay", source: "driven", provider: "claude", model: "account-model-a" });
  assert.equal(backend.modelIoCalls.length, 0, "the live SessionClient model-I/O path remains unused");
  assert.equal(backend.eventCalls.length, 0, "linked-leg replay never touches the live SessionClient");
  assert.deepEqual(new Set(cliCalls.map((args) => args[0])), new Set(["session-list", "session-events-read", "session-model-io"]));
  await controller.handle({ type: "auditSelect", modelIoId: "io-callback" });
  const callback = renderer.snapshot?.auditOutput.items.find(({ id }) => id === "io-callback");
  assert.equal(callback?.loaded, true);
  assert.match(callback?.payload ?? "", /safe\.txt/);
  assert.equal(backend.modelIoChunkCalls.length, 0, "Audit Output chunk replay also bypasses the live SessionClient");
  controller.dispose();
});

test("observed provider activity replays through C10 with the live event transport unavailable", async () => {
  const backend = new Backend();
  const indexed = {
    status: "OK",
    sessions: [{
      session_id: "observed-1", controller: "observed", engine: "claude", summary: "Observed Claude",
      runs: [{ id: "run-observed", engine: "claude", terminal: true, terminal_state: "success", turn_state: "terminal" }],
    }],
  };
  const readBackend = new Backend();
  readBackend.events.set("run-observed", [
    chat(1, "user", "observed prompt", "observed"),
    {
      sequence_no: 2, event_kind: "provider_activity", marker: "point", body: JSON.stringify({
        provider_io_id: "pio-1", capture_kind: "visible_reasoning_summary",
        visibility: "displayed_to_user", provider_id: "claude", transport_id: "claude-cli",
        display_text: "provider-visible summary",
      }),
    },
    chat(3, "assistant", "observed answer", "observed"),
  ]);
  const readSession = readBackend.factory({});
  const cliCalls: string[][] = [];
  const sessionReads = new SessionReadClient({
    kaizenRoot: "D:/repo",
    python: () => "D:/venv/python.exe",
    hasToken: () => false,
    cliRead: (args) => {
      cliCalls.push(args);
      const value = (flag: string) => args[args.indexOf(flag) + 1];
      assert.equal(args[0], "session-events-read");
      return readSession.eventsOnce(value("--agent-run-id"), Number(value("--since")), Number(value("--limit")));
    },
  });
  const controller = new ConversationController(
    new MemoryMemento(), backend.factory, prompts(), { current: () => indexed },
    undefined, undefined, undefined, undefined, sessionReads,
  );
  await controller.initialize();
  await controller.refreshObserved();
  await controller.handle({ type: "observedSelect", sessionId: "observed-1" });
  assert.deepEqual(controller.snapshot().transcript.map(({ text }) => text), ["observed prompt", "observed answer"]);
  assert.equal(controller.snapshot().timeline.some(({ kind }) => kind === "providerActivity"), true);
  assert.equal(backend.eventCalls.length, 0, "the live SessionClient event transport remains unused");
  assert.ok(cliCalls.length >= 1 && cliCalls.every((args) => args[0] === "session-events-read"));
  controller.dispose();
});

test("switching from driven C8 history resets model-I/O before observed C10 replay", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = { status: "OK", engines: [claudeCapability({ features: { audit_output: true } })] };
  const driven = {
    session_id: "session-1", controller: "driven", engine: "claude", latest_run_id: "run-driven",
    latest_run_state: "idle", resumable: true,
    runs: [{
      id: "run-driven", engine: "claude", terminal: false, turn_state: "idle",
      profile: { model: "account-model-a", permission_mode: "plan", auth_mode: "subscription" },
    }],
  };
  const observed = {
    session_id: "observed-1", controller: "observed", engine: "claude", summary: "Observed Claude",
    runs: [{ id: "run-observed", engine: "claude", terminal: true, terminal_state: "success", turn_state: "terminal" }],
  };
  const readBackend = new Backend();
  readBackend.listResponses.set("driven", { status: "OK", sessions: [driven] });
  readBackend.events.set("run-observed", [
    chat(1, "user", "observed prompt", "observed"),
    chat(2, "assistant", "observed C10 answer", "observed"),
  ]);
  readBackend.modelIoSupported = true;
  addModelIo(readBackend, "run-driven", "io-driven", "sdk_message", { role: "assistant", text: "driven C8 answer" });
  addModelIo(readBackend, "run-driven", "io-audit", "callback_input", { callback: "tool", call_id: "call-1" });
  const readSession = readBackend.factory({});
  const cliCalls: string[][] = [];
  const sessionReads = new SessionReadClient({
    kaizenRoot: "D:/repo",
    python: () => "D:/venv/python.exe",
    hasToken: () => false,
    cliRead: (args) => {
      cliCalls.push(args);
      const value = (flag: string) => args[args.indexOf(flag) + 1];
      if (args[0] === "session-list") {
        return readSession.list({ controller: value("--controller") as "driven", limit: Number(value("--limit")) });
      }
      if (args[0] === "session-events-read") {
        return readSession.eventsOnce(value("--agent-run-id"), Number(value("--since")), Number(value("--limit")));
      }
      const modelIoId = args.includes("--model-io-id") ? value("--model-io-id") : undefined;
      return modelIoId
        ? readSession.modelIoChunk!(value("--agent-run-id"), modelIoId, Number(value("--index")))
        : readSession.modelIo!(value("--agent-run-id"), args.includes("--after-id") ? value("--after-id") : undefined, Number(value("--limit")));
    },
  });
  const controller = new ConversationController(
    new MemoryMemento(), backend.factory, prompts(), { current: () => ({ status: "OK", sessions: [driven, observed] }) },
    undefined, undefined, undefined, undefined, sessionReads,
  );
  const renderer = new Renderer("driven-to-observed-reset");
  await controller.initialize();
  await controller.refreshObserved();
  controller.attach(renderer);
  await controller.openHistoryConversation("session-1", "run-driven", "driven");
  await settleUntil(() => renderer.snapshot?.history.modelIoAuthority === "available" && renderer.snapshot.auditOutput.items.length === 2);
  assert.deepEqual(renderer.snapshot?.transcript.map(({ text }) => text), ["driven C8 answer"]);

  await controller.handle({ type: "observedSelect", sessionId: "observed-1" });
  assert.deepEqual(renderer.snapshot?.transcript.map(({ text }) => text), ["observed prompt", "observed C10 answer"]);
  assert.equal(renderer.snapshot?.history.modelIoAuthority, "unavailable");
  assert.deepEqual(renderer.snapshot?.auditOutput.items, []);
  assert.ok(cliCalls.some((args) => args[0] === "session-events-read"));
  controller.dispose();
});

test("model-I/O metadata pages beyond 100 entries before publishing one atomic refresh", async () => {
  const backend = new Backend();
  backend.modelIoSupported = true;
  for (let index = 0; index < 101; index += 1) addModelIo(backend, "run-1", `io-${String(index).padStart(3, "0")}`, "query_configuration", { index });
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  const renderer = new Renderer("model-io-pages");
  await controller.initialize();
  controller.attach(renderer);
  await controller.handle({ type: "userPrompt", prompt: "page" });
  await settleUntil(() => renderer.snapshot?.history.modelIoAuthority === "available" && backend.modelIoCalls.length >= 2);
  assert.deepEqual(backend.modelIoCalls.slice(0, 2), [
    { runId: "run-1", limit: 100 },
    { runId: "run-1", afterId: "io-099", limit: 100 },
  ]);
  assert.equal(backend.modelIoChunkCalls.length, 0, "non-transcript metadata pages without retaining exact payloads");
  controller.dispose();
});

test("a 32 MiB transcript row is verified one occurrence at a time and omitted from the 8 MiB retained projection", async () => {
  const backend = new Backend();
  backend.modelIoSupported = true;
  const payload = Buffer.alloc(32 * 1024 * 1024, 0x78);
  Buffer.from('{"prompt":"', "utf-8").copy(payload, 0);
  Buffer.from('"}', "utf-8").copy(payload, payload.byteLength - 2);
  addRawModelIo(backend, "run-1", "io-max", "user_message", payload);
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  const renderer = new Renderer("model-io-max");
  await controller.initialize();
  controller.attach(renderer);
  await controller.handle({ type: "userPrompt", prompt: "bounded" });
  await settleUntil(() => renderer.snapshot?.history.modelIoAuthority === "available" && backend.modelIoChunkCalls.length === 171);
  assert.equal(renderer.snapshot?.transcript.length, 0);
  assert.equal(renderer.snapshot?.history.modelIoTruncated, true);
  assert.equal(renderer.snapshot?.history.modelIoOmittedRows, 1);
  assert.equal(renderer.snapshot?.history.modelIoRetainedBytes, 0);
  controller.dispose();
});

test("linked transcript projection retains newest rows within the aggregate 8 MiB byte budget", async () => {
  const backend = new Backend();
  backend.modelIoSupported = true;
  for (let index = 0; index < 9; index += 1) addModelIo(backend, "run-1", `io-large-${index}`, "user_message", { prompt: `${index}:${"x".repeat(1_100_000)}` });
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  const renderer = new Renderer("model-io-budget");
  await controller.initialize();
  controller.attach(renderer);
  await controller.handle({ type: "userPrompt", prompt: "bounded" });
  await settleUntil(() => renderer.snapshot?.history.modelIoAuthority === "available" && renderer.snapshot.history.modelIoTruncated === true);
  assert.equal(renderer.snapshot?.history.modelIoRetainedRows, 7);
  assert.equal(renderer.snapshot?.history.modelIoOmittedRows, 2);
  assert.ok((renderer.snapshot?.history.modelIoRetainedBytes ?? Number.MAX_SAFE_INTEGER) <= 8 * 1024 * 1024);
  assert.match(renderer.snapshot?.transcript[0].text ?? "", /^2:/);
  assert.match(renderer.snapshot?.transcript.at(-1)?.text ?? "", /^8:/);
  controller.dispose();
});

test("transcript projection retains at most 2,000 newest rows while metadata pagination remains complete", async () => {
  const backend = new Backend();
  backend.modelIoSupported = true;
  for (let index = 0; index < 2_001; index += 1) addModelIo(backend, "run-1", `io-row-${String(index).padStart(4, "0")}`, "user_message", { prompt: String(index) });
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  const renderer = new Renderer("model-io-row-budget");
  await controller.initialize();
  controller.attach(renderer);
  await controller.handle({ type: "userPrompt", prompt: "bounded" });
  await settleUntil(() => renderer.snapshot?.history.modelIoAuthority === "available" && renderer.snapshot.history.modelIoRetainedRows === 2_000);
  assert.equal(renderer.snapshot?.history.modelIoOmittedRows, 1);
  assert.equal(renderer.snapshot?.transcript.length, 2_000);
  assert.equal(renderer.snapshot?.transcript[0].text, "1");
  assert.equal(renderer.snapshot?.transcript.at(-1)?.text, "2000");
  assert.equal(backend.modelIoCalls.length, 21);
  controller.dispose();
});

test("Audit Output payload bytes remain unloaded until one metadata occurrence is selected", async () => {
  const backend = new Backend();
  backend.modelIoSupported = true;
  backend.capabilitiesResponse = { status: "OK", engines: [localCapability({ features: { audit_output: true } })] };
  addModelIo(backend, "run-1", "io-callback", "callback_input", { callback: "tool", call_id: "call-1", input: { path: "safe.txt" } });
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  const renderer = new Renderer("audit-lazy");
  await controller.initialize();
  controller.attach(renderer);
  await controller.handle({ type: "userPrompt", prompt: "audit" });
  await settleUntil(() => renderer.snapshot?.history.modelIoAuthority === "available" && renderer.snapshot.auditOutput.items.length === 1);
  assert.equal(renderer.snapshot?.auditOutput.items[0].loaded, false);
  assert.equal(renderer.snapshot?.auditOutput.items[0].payload, undefined);
  assert.equal(backend.modelIoChunkCalls.length, 0);
  await controller.handle({ type: "auditSelect", modelIoId: "io-callback" });
  assert.equal(renderer.snapshot?.auditOutput.items[0].loaded, true);
  assert.match(renderer.snapshot?.auditOutput.items[0].payload ?? "", /safe\.txt/);
  assert.equal(backend.modelIoChunkCalls.length, 1);
  controller.dispose();
});
