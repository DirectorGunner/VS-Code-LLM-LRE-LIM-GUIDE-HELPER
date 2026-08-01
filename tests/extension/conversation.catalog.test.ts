import assert from "node:assert/strict";
import { test } from "node:test";

import { ConversationController, SessionPort } from "../../extension/src/conversationController";
import type { CapabilitiesResult, SessionClientCallbacks } from "../../extension/src/sessionClient";
import { Backend, claudeCapability, completedCatalog, deferred, localCapability, MemoryMemento, progressiveCatalog, prompts, Renderer, settleUntil } from "./conversationControllerHelpers";
import { durableRequestReceipt } from "../../extension/src/conversation-contracts";
import { RECEIPT_CONFLICT_CODES } from "../../extension/src/conversation-submission";

test("Claude uses only the dynamic catalog, requires subscription, and stages next-turn model effort and max turns", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = { status: "OK", engines: [claudeCapability()] };
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  assert.deepEqual(controller.snapshot().selectedProfile, {
    max_turns: 8,
    permission_mode: "plan",
    auth_mode: "subscription",
  });

  await controller.handle({
    type: "profileChange",
    engine: "claude",
    profile: {
      model: "account-model-b", reasoning_effort: "max", max_turns: 32,
      permission_mode: "ask", auth_mode: "api-key",
    },
  });
  assert.equal(controller.snapshot().selectedProfile.auth_mode, "subscription");
  await controller.handle({ type: "userPrompt", prompt: "bounded" });
  const { client_request_id: boundedRequestId, ...boundedStart } = backend.starts[0];
  assert.match(String(boundedRequestId), /^chat:[0-9a-f-]{36}$/, "start carries the durable-acceptance correlation id");
  assert.deepEqual(boundedStart, {
    engine: "claude",
    prompt: "bounded",
    workspace_root: process.cwd(),
    profile: {
      model: "account-model-b", reasoning_effort: "max", permission_mode: "ask", auth_mode: "subscription",
    },
    max_turns: 32,
    client_features: { diff_snapshots: true },
  });
  assert.equal(controller.snapshot().selectorsLocked, false);
  await controller.handle({
    type: "profileChange",
    engine: "claude",
    profile: {
      model: "account-model-a", reasoning_effort: "high", max_turns: 1,
      permission_mode: "plan", auth_mode: "subscription",
    },
  });
  assert.equal(controller.snapshot().selectedProfile.model, "account-model-a");
  assert.equal(controller.snapshot().selectedProfile.max_turns, 1);
});

test("Claude models with no advertised effort choices start without an invented effort", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = {
    status: "OK",
    engines: [claudeCapability({
      models: [{ id: "account-model-no-effort", label: "Account Model", reasoning_efforts: [] }],
      default_model: "account-model-no-effort",
      default_reasoning_effort: undefined,
    })],
  };
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();

  assert.deepEqual(controller.snapshot().selectedProfile, {
    model: "account-model-no-effort",
    max_turns: 8,
    permission_mode: "plan",
    auth_mode: "subscription",
  });
  assert.equal(controller.snapshot().banner, undefined);

  await controller.handle({ type: "userPrompt", prompt: "no effort profile" });
  const { client_request_id: noEffortRequestId, ...noEffortStart } = backend.starts[0];
  assert.match(String(noEffortRequestId), /^chat:[0-9a-f-]{36}$/, "start carries the durable-acceptance correlation id");
  assert.deepEqual(noEffortStart, {
    engine: "claude",
    prompt: "no effort profile",
    workspace_root: process.cwd(),
    profile: {
      model: "account-model-no-effort", permission_mode: "plan", auth_mode: "subscription",
    },
    max_turns: 8,
    client_features: { diff_snapshots: true },
  });
});

test("Claude capability refresh preserves an unavailable exact model and surfaces its denial", async () => {
  const backend = new Backend();
  backend.capabilitiesResponse = { status: "OK", engines: [claudeCapability()] };
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  await controller.handle({
    type: "profileChange",
    engine: "claude",
    profile: {
      model: "account-model-b", reasoning_effort: "max", max_turns: 12,
      permission_mode: "ask", auth_mode: "subscription",
    },
  });

  backend.capabilitiesResponse = {
    status: "OK",
    engines: [claudeCapability({
      models: [{ id: "account-model-a", label: "Account A", reasoning_efforts: ["low", "high"] }],
    })],
  };
  await controller.handle({ type: "refreshCapabilities" });
  assert.deepEqual(controller.snapshot().selectedProfile, {
    model: "account-model-b", reasoning_effort: "max", max_turns: 12,
    permission_mode: "ask", auth_mode: "subscription",
  });
  assert.equal(controller.snapshot().banner?.code, "DENIED_MODEL_UNAVAILABLE");

  await controller.handle({ type: "userPrompt", prompt: "must not silently switch models" });
  assert.equal(backend.starts.length, 0);
  assert.equal(controller.snapshot().banner?.code, "DENIED_MODEL_UNAVAILABLE");

  backend.capabilitiesResponse = { status: "OK", engines: [claudeCapability()] };
  await controller.handle({ type: "refreshCapabilities" });
  assert.equal(controller.snapshot().selectedProfile.model, "account-model-b");
  assert.equal(controller.snapshot().selectedProfile.reasoning_effort, "max");
  assert.equal(controller.snapshot().banner, undefined);

  await controller.handle({
    type: "profileChange",
    engine: "claude",
    profile: {
      model: "unknown-account-model", reasoning_effort: "high", max_turns: 12,
      permission_mode: "ask", auth_mode: "subscription",
    },
  });
  assert.equal(controller.snapshot().selectedProfile.model, "unknown-account-model");
  assert.equal(controller.snapshot().banner?.code, "DENIED_MODEL_UNAVAILABLE");
});

test("explicit capability refresh keeps structured and transport failures visible until a successful refresh", async () => {
  const backend = new Backend();
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts());
  await controller.initialize();
  assert.equal(controller.snapshot().capabilities.length, 1);

  backend.capabilitiesResponse = {
    status: "DENIED", code: "DENIED_PROVIDER_CAPACITY", message: "bounded provider refresh refused", engines: [],
  };
  await controller.handle({ type: "refreshCapabilities" });
  assert.equal(controller.snapshot().banner?.code, "DENIED_PROVIDER_CAPACITY");
  assert.equal(controller.snapshot().capabilities.length, 1, "last good catalog remains displayable");

  backend.capabilitiesResponse = new Error("loopback timeout");
  await controller.handle({ type: "refreshCapabilities" });
  assert.equal(controller.snapshot().banner?.code, "DAEMON_UNREACHABLE");
  assert.match(controller.snapshot().banner?.message ?? "", /loopback timeout/);
  assert.equal(controller.snapshot().capabilities.length, 1);

  backend.capabilitiesResponse = { status: "OK", engines: [localCapability()] };
  await controller.handle({ type: "refreshCapabilities" });
  assert.equal(controller.snapshot().banner, undefined, "success clears the prior capability outage");
  assert.equal(controller.snapshot().capabilities[0].id, "local_llm");
  assert.deepEqual(backend.capabilityRequests, [false, true, true, true]);
});

test("progressive capability discovery publishes local engines before one background refresh", async () => {
  const backend = new Backend();
  const gate = deferred<CapabilitiesResult>();
  backend.capabilityResponses.push(progressiveCatalog(), gate.promise);
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts(), { current: () => ({ status: "OK", sessions: [] }) });
  const renderer = new Renderer("progressive");
  controller.attach(renderer);

  const initialized = controller.initialize();
  const outcome = await Promise.race([
    initialized.then(() => "initialized" as const),
    new Promise<"blocked">((resolve) => setImmediate(() => resolve("blocked"))),
  ]);
  assert.equal(outcome, "initialized", "initialization must not await the slow provider refresh");
  await initialized;
  assert.deepEqual(backend.capabilityRequests, [false, true]);
  const pendingSnapshot = renderer.messages.flatMap((message) => message.type === "snapshot" && message.snapshot.banner?.code === "CAPABILITY_DISCOVERY_PENDING" ? [message.snapshot] : []).at(-1);
  assert.ok(pendingSnapshot, "the local-first catalog is broadcast before refresh completion");
  assert.deepEqual(pendingSnapshot.capabilities.map(({ id, availability }) => [id, availability.state]), [
    ["local_llm", "available"],
    ["codex", "discovering"],
    ["claude", "discovering"],
  ]);
  assert.equal(pendingSnapshot.connection.state, "connected");

  await controller.handle({ type: "userPrompt", prompt: "local remains usable" });
  assert.equal(backend.starts.length, 1, "local work starts while provider discovery is unresolved");
  gate.resolve(completedCatalog());
  await settleUntil(() => controller.snapshot().capabilities.every(({ availability }) => availability.state === "available"));
  assert.deepEqual(controller.snapshot().capabilities.map(({ id }) => id), ["local_llm", "codex", "claude"]);
  assert.equal(controller.snapshot().banner, undefined);
  assert.equal(backend.capabilityRequests.filter(Boolean).length, 1);
  controller.dispose();
});

test("progressive capability failure retains the local catalog and connection truth", async () => {
  const backend = new Backend();
  const gate = deferred<CapabilitiesResult>();
  backend.capabilityResponses.push(progressiveCatalog(), gate.promise);
  const controller = new ConversationController(new MemoryMemento(), backend.factory, prompts(), { current: () => ({ status: "OK", sessions: [] }) });
  await controller.initialize();

  gate.reject(new Error("catalog probe timeout"));
  await settleUntil(() => controller.snapshot().banner?.code === "CAPABILITY_DISCOVERY_FAILED");
  const failed = controller.snapshot();
  assert.deepEqual(failed.capabilities.map(({ id }) => id), ["local_llm", "codex", "claude"]);
  assert.equal(failed.capabilities[0]?.availability.state, "available");
  assert.equal(failed.connection.state, "connected");
  assert.match(failed.banner?.message ?? "", /catalog probe timeout.*Available engines remain usable.*Refresh/i);
  assert.equal(backend.capabilityRequests.filter(Boolean).length, 1);

  await controller.handle({ type: "userPrompt", prompt: "local after discovery failure" });
  assert.equal(backend.starts.length, 1);
  controller.dispose();
});

test("daemon recovery starts the same single progressive capability refresh", async () => {
  const backend = new Backend();
  let daemonDown = true;
  const factory = (callbacks: SessionClientCallbacks): SessionPort => {
    const session = backend.factory(callbacks);
    const capabilities = session.capabilities.bind(session);
    session.capabilities = (refresh = false) => daemonDown ? Promise.reject(new Error("pipe absent")) : capabilities(refresh);
    return session;
  };
  const controller = new ConversationController(new MemoryMemento(), factory, prompts());
  const renderer = new Renderer("recovery");
  controller.attach(renderer);
  await controller.initialize();
  assert.equal(controller.snapshot().banner?.code, "DAEMON_UNREACHABLE");

  const gate = deferred<CapabilitiesResult>();
  backend.capabilityResponses.push(progressiveCatalog(), gate.promise);
  daemonDown = false;
  await controller.refreshObserved();
  assert.equal(controller.snapshot().banner?.code, "CAPABILITY_DISCOVERY_PENDING");
  assert.equal(controller.snapshot().capabilities.find(({ id }) => id === "local_llm")?.availability.state, "available");
  assert.deepEqual(backend.capabilityRequests, [false, true]);

  await controller.refreshObserved();
  assert.equal(backend.capabilityRequests.filter(Boolean).length, 1, "later polls cannot start another heavy refresh");
  gate.resolve(completedCatalog());
  await settleUntil(() => controller.snapshot().capabilities.find(({ id }) => id === "claude")?.availability.state === "available");
  assert.equal(controller.snapshot().banner, undefined);
  assert.equal(controller.snapshot().connection.state, "connected");
  controller.dispose();
});

// --- ARC-068 durable request receipts (plan task 7.3) --------------------------------------------

test("the C7 receipt reader accepts the row-backed superset, the legacy derived shape, and nothing else", () => {
  const sessions = [{ session_id: "as_1", runs: [{ id: "ar_1" }] }];

  // Row-backed: state and code ride alongside the three keys older clients already parse.
  assert.deepEqual(
    durableRequestReceipt({
      sessions,
      request_receipt: {
        client_request_id: "chat:1", session_id: "as_1", agent_run_id: "ar_1",
        state: "accepted", operation: "session/turn", code: "OK",
      },
    }, "chat:1"),
    { clientRequestId: "chat:1", sessionId: "as_1", agentRunId: "ar_1", state: "accepted", code: "OK" },
  );

  // Legacy derived shape: no state is invented for a conversation that predates the receipt table.
  assert.deepEqual(
    durableRequestReceipt({
      sessions,
      request_receipt: { client_request_id: "chat:1", session_id: "as_1", agent_run_id: "ar_1" },
    }, "chat:1"),
    { clientRequestId: "chat:1", sessionId: "as_1", agentRunId: "ar_1" },
  );

  // A state the daemon never declares is dropped rather than trusted.
  assert.equal(
    durableRequestReceipt({
      sessions,
      request_receipt: {
        client_request_id: "chat:1", session_id: "as_1", agent_run_id: "ar_1", state: "healthy",
      },
    }, "chat:1")?.state,
    undefined,
  );

  // Unchanged refusals: a mismatched id, and a receipt whose session/run row is not in the response.
  assert.equal(
    durableRequestReceipt({
      sessions,
      request_receipt: { client_request_id: "chat:other", session_id: "as_1", agent_run_id: "ar_1" },
    }, "chat:1"),
    undefined,
  );
  assert.equal(
    durableRequestReceipt({
      sessions: [{ session_id: "as_1", runs: [{ id: "ar_other" }] }],
      request_receipt: { client_request_id: "chat:1", session_id: "as_1", agent_run_id: "ar_1", state: "claimed" },
    }, "chat:1"),
    undefined,
  );
});

test("a receipt-conflict refusal is the code set the composer adopts durable identifiers from", () => {
  assert.deepEqual(RECEIPT_CONFLICT_CODES, [
    "DENIED_CLIENT_REQUEST_IN_PROGRESS",
    "DENIED_CLIENT_REQUEST_REPLAYED",
  ]);
});
