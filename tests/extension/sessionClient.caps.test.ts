/** SessionClient capability wire + normalization tests: injected RequestFn, no sockets (see sessionClientHelpers.ts). */

import assert from "node:assert/strict";
import { test } from "node:test";

import { LoopbackResponse } from "../../extension/src/protocol";
import { RequestFn, SessionClient, normalizeEngineCapability, normalizeFeatures, normalizeProviderTargetCapabilities, normalizeWorkflowCapabilities, normalizeWorkspaceTargeting } from "../../extension/src/sessionClient";
import { WORKSPACE_ROOT, startOk, startRequest, tick } from "./sessionClientHelpers";

test("capabilities, turn, and close use the frozen H2 wire without opening a second client", async () => {
  const calls: Array<{ op: string; args: Record<string, unknown>; timeoutMs?: number }> = [];
  const req: RequestFn = (op, args, timeoutMs) => {
    calls.push({ op, args, timeoutMs });
    if (op === "session/capabilities") return Promise.resolve({ status: "OK", engines: [] });
    if (op === "session/start") return Promise.resolve(startOk());
    if (op === "session/events") return Promise.resolve({ status: "OK", events: [], cursor: 0, terminal: true, terminal_state: "success" });
    return Promise.resolve({ status: "OK" });
  };
  const client = new SessionClient(req, {});
  await client.capabilities(false);
  await client.capabilities(true);
  await client.start(startRequest());
  await client.turn("second");
  await client.close();
  assert.deepEqual(calls.filter((call) => call.op === "session/capabilities"), [
    { op: "session/capabilities", args: { refresh: false }, timeoutMs: 10_000 },
    { op: "session/capabilities", args: { refresh: true }, timeoutMs: 210_000 },
  ]);
  assert.deepEqual(calls.find((call) => call.op === "session/turn")?.args, { agent_run_id: "run1", prompt: "second" });
  assert.deepEqual(calls.find((call) => call.op === "session/close")?.args, { agent_run_id: "run1" });
});

test("capabilities force flag rides the wire ONLY with refresh:true (fix glue-shutdown / PART A #1)", async () => {
  const calls: Array<{ args: Record<string, unknown>; timeoutMs?: number }> = [];
  const req: RequestFn = (op, args, timeoutMs) => {
    if (op === "session/capabilities") calls.push({ args, timeoutMs });
    return Promise.resolve({ status: "OK", engines: [] });
  };
  const client = new SessionClient(req, {});
  await client.capabilities(true, true); // explicit forced discovery -> force bypasses the daemon TTL gate
  await client.capabilities(false, true); // force is meaningless on a plain read -> never sent
  await client.capabilities(true, false); // ordinary heavy refresh -> no force
  assert.deepEqual(calls, [
    { args: { refresh: true, force: true }, timeoutMs: 210_000 },
    { args: { refresh: false }, timeoutMs: 10_000 },
    { args: { refresh: true }, timeoutMs: 210_000 },
  ]);
});

test("provider targets preserve seven daemon-truthed surface identities and exact model evidence", async () => {
  const rows = [
    ["codex_extension", "Codex Extension", "codex", "codex", "codex-vscode", true, "available"],
    ["claude_code_extension", "Claude Code Extension", "claude", "claude", "claude-vscode", true, "partial"],
    ["codex_cli", "Codex CLI", "codex", "codex", "codex-cli", true, "available"],
    ["claude_cli", "Claude CLI", "claude", "claude", "claude-cli", false, "available"],
    ["ollama", "Ollama (DEVROOT managed)", "local_llm", "local", "ollama", true, "unavailable"],
    ["llama_cpp", "llama.cpp (DEVROOT managed)", "local_llm", "local", "llama-cpp", true, "unavailable"],
    ["transformers", "Transformers (DEVROOT models)", "local_llm", "local", "transformers", false, "unavailable"],
  ].map(([id, label, engine_id, provider_id, transport_id, drivable, observation]) => ({
    id, label, engine_id, provider_id, transport_id, detected: id !== "llama_cpp", drivable,
    ...(id === "codex_cli" ? { provider_default_preflight: true } : {}),
    availability: { state: drivable ? "available" : "unavailable" },
    observation: { state: observation },
    models: id === "ollama" ? [{ id: "hf.co/unsloth/Qwen3.5-9B-GGUF:Q4_K_M", label: "Qwen3.5 9B Q4_K_M" }]
      : id === "transformers" ? [{
        id: "owner/chat", label: "Owner Chat", storage_kind: "huggingface_snapshot", runtime_ids: ["transformers"],
        locations: ["D:/dev/models/hub/models--owner--chat/snapshots/fixture"], source_ref: "owner/chat",
        checked_at: "2026-07-24T00:00:00+00:00", compatibility: "chat",
        availability: { state: "unavailable", code: "DENIED_MODEL_ASSET_MISSING", message: "snapshot missing" },
      }] : [],
    ...(id === "ollama" ? { default_model: "hf.co/unsloth/Qwen3.5-9B-GGUF:Q4_K_M" } : {}),
    ...(id === "codex_extension" ? { extension_root: "C:\\must-not-cross", executable_path: "C:\\must-not-cross\\codex.exe" } : {}),
  }));
  const client = new SessionClient(() => Promise.resolve({ status: "OK", engines: [], provider_targets: rows }) as Promise<LoopbackResponse>);
  const result = await client.capabilities();
  assert.deepEqual(result.provider_targets?.map(({ id, label, transport_id }) => ({ id, label, transport_id })), [
    { id: "codex_extension", label: "Codex Extension", transport_id: "codex-vscode" },
    { id: "claude_code_extension", label: "Claude Code Extension", transport_id: "claude-vscode" },
    { id: "codex_cli", label: "Codex CLI", transport_id: "codex-cli" },
    { id: "claude_cli", label: "Claude CLI", transport_id: "claude-cli" },
    { id: "ollama", label: "Ollama (DEVROOT managed)", transport_id: "ollama" },
    { id: "llama_cpp", label: "llama.cpp (DEVROOT managed)", transport_id: "llama-cpp" },
    { id: "transformers", label: "Transformers (DEVROOT models)", transport_id: "transformers" },
  ]);
  assert.deepEqual(result.provider_targets?.[4].models.map(({ id }) => id), ["hf.co/unsloth/Qwen3.5-9B-GGUF:Q4_K_M"]);
  assert.equal(result.provider_targets?.[4].default_model, "hf.co/unsloth/Qwen3.5-9B-GGUF:Q4_K_M");
  assert.equal(result.provider_targets?.[5].detected, false);
  assert.deepEqual(result.provider_targets?.[6].models[0], {
    id: "owner/chat", label: "Owner Chat", reasoning_efforts: [], supports_adaptive_thinking: false, supports_fast_mode: false,
    storage_kind: "huggingface_snapshot", runtime_ids: ["transformers"],
    locations: ["D:/dev/models/hub/models--owner--chat/snapshots/fixture"], source_ref: "owner/chat",
    checked_at: "2026-07-24T00:00:00+00:00", compatibility: "chat",
    availability: { state: "unavailable", code: "DENIED_MODEL_ASSET_MISSING", message: "snapshot missing" },
  });
  assert.equal(result.provider_targets?.[2].provider_default_preflight, true);
  assert.equal(Object.hasOwn(result.provider_targets?.[0] ?? {}, "extension_root"), false);
  assert.equal(Object.hasOwn(result.provider_targets?.[0] ?? {}, "executable_path"), false);
});

test("provider target normalization rejects malformed or duplicate identities instead of synthesizing rows", () => {
  const valid = {
    id: "codex_cli", label: "Codex CLI", engine_id: "codex", provider_id: "codex", transport_id: "codex-cli",
    detected: true, availability: { state: "available" }, observation: { state: "available" }, drivable: true, models: [],
  };
  assert.equal(normalizeProviderTargetCapabilities([valid, { ...valid }]).length, 0);
  assert.equal(normalizeProviderTargetCapabilities([{ ...valid, observation: { state: "hidden" } }]).length, 0);
  assert.equal(normalizeProviderTargetCapabilities([{ ...valid, models: [{ id: "x" }] }]).length, 0);
  assert.equal(normalizeProviderTargetCapabilities([{ ...valid, provider_default_preflight: "yes" }]).length, 0);
});

test("old or malformed feature maps fail closed; governed_context preserves absence (UIX-012 tri-state)", () => {
  const values = [undefined, null, [], { streaming: 1, image_attachments: "true", governed_context: true }, { governed_context: false }, { governed_context: "yes" }];
  const dark = {
    streaming: false, image_attachments: false, governed_context: undefined, diff_snapshots: false,
    writer_leasing: false, subscription_auth: false, controlled_tools: false,
    process_execution: false, workflows: false, audit_output: false,
  };
  assert.deepEqual(values.map(normalizeFeatures), [
    dark,
    dark,
    dark,
    { ...dark, governed_context: true },
    { ...dark, governed_context: false }, // only an explicit false survives as false (staging denial)
    dark, // a malformed governed_context value is absence, never permission and never an explicit denial
  ]);
});

test("workspace targeting accepts only the exact absolute attestation shape", () => {
  assert.deepEqual(normalizeWorkspaceTargeting({ available: true, workspace_root: WORKSPACE_ROOT }), { available: true, workspace_root: WORKSPACE_ROOT });
  for (const value of [undefined, { available: false, workspace_root: WORKSPACE_ROOT }, { available: true, workspace_root: "relative" }, { available: true, workspace_root: WORKSPACE_ROOT, extra: true }]) {
    assert.equal(normalizeWorkspaceTargeting(value), undefined);
  }
});

test("start rejects missing or mismatched workspace echoes before binding a pump and permits only the explicit legacy exception", async () => {
  for (const response of [
    { status: "OK", session_id: "s1", agent_run_id: "missing" },
    { status: "OK", session_id: "s1", agent_run_id: "mismatch", workspace_root: `${WORKSPACE_ROOT}-other` },
  ]) {
    let polls = 0;
    const client = new SessionClient((op) => {
      if (op === "session/start") return Promise.resolve(response);
      polls += 1;
      return Promise.resolve({ status: "OK", events: [], cursor: 0, terminal: true });
    });
    const result = await client.start(startRequest());
    assert.equal(result.status, "DENIED");
    assert.equal(client.runId, null);
    await tick();
    assert.equal(polls, 0);
    client.dispose();
  }

  const legacy = new SessionClient((op) => op === "session/start"
    ? Promise.resolve({ status: "OK", session_id: "s1", agent_run_id: "legacy" })
    : Promise.resolve({ status: "OK", events: [], cursor: 0, terminal: true }));
  const accepted = await legacy.start(startRequest(), { allowMissingWorkspaceEcho: true });
  assert.equal(accepted.status, "OK");
  assert.equal(legacy.runId, "legacy");
  legacy.dispose();
});

test("workflow route normalization retains all four bounded diagnostics and materializes missing routes dark", () => {
  const routes = normalizeWorkflowCapabilities({
    resume: {
      available: false,
      authority: "model_mediated_workflow",
      code: "DENIED_WORKFLOW_RESUME_MODEL_MEDIATION_REQUIRED",
      reason: "exact model-mediated relaunch proof required",
      ignored: "private provider detail",
    },
  });
  assert.deepEqual(routes.resume, {
    available: false,
    authority: "model_mediated_workflow",
    code: "DENIED_WORKFLOW_RESUME_MODEL_MEDIATION_REQUIRED",
    reason: "exact model-mediated relaunch proof required",
  });
  assert.deepEqual(routes.pause, { available: false, authority: "unavailable" });
  assert.equal(Object.keys(routes).length, 11);
});

test("workflow route normalization accepts real bright wire tuples and rejects malformed authority tuples and Pause", () => {
  assert.deepEqual(normalizeWorkflowCapabilities({
    launch: { available: true, authority: "sdk_workflow", code: null, reason: "" },
  }).launch, { available: true, authority: "sdk_workflow" });
  assert.deepEqual(normalizeWorkflowCapabilities({
    resume: { available: false, authority: "none", code: "DENIED_WORKFLOW_VERSION_UNSUPPORTED", reason: "runtime mismatch" },
  }).resume, { available: false, authority: "none", code: "DENIED_WORKFLOW_VERSION_UNSUPPORTED", reason: "runtime mismatch" });
  for (const descriptor of [
    { available: true, authority: "query.stopTask", code: null },
    { available: true, authority: "sdk_workflow", code: "DENIED_STALE" },
    { available: false, authority: "sdk_workflow" },
  ]) {
    assert.deepEqual(normalizeWorkflowCapabilities({ launch: descriptor }).launch, { available: false, authority: "unavailable" });
  }
  assert.deepEqual(normalizeWorkflowCapabilities({
    pause: { available: true, authority: "none", code: null },
  }).pause, { available: false, authority: "unavailable" });
});

test("Claude runtime, dynamic models, and workload bounds normalize fail closed", () => {
  const [capability] = normalizeEngineCapability({
    id: "claude", label: "Claude", drivable: true, availability: { state: "available", raw_error: "secret" },
    models: [
      { id: "account-model-new", label: "New", description: "Dynamic", reasoning_efforts: ["low", "high"], supports_adaptive_thinking: true },
      { id: "bad", label: "Bad", reasoning_efforts: "high" },
    ],
    default_model: "removed-account-model",
    auth_modes: ["subscription", "unknown"], permission_modes: ["plan", "ask"], warnings: [],
    runtime: { kind: "claude-agent-sdk", version: "0.3.207", status: "ready", account: "must-not-cross" },
    max_turns: { min: 1, default: 8, max: 32 },
    features: { subscription_auth: true, controlled_tools: true, process_execution: true },
  });
  assert.equal(capability.models[0].id, "account-model-new");
  assert.equal(capability.models.length, 2);
  assert.deepEqual(capability.models[1].reasoning_efforts, []);
  assert.equal(capability.default_model, undefined, "a disappeared default never becomes an implicit selection");
  assert.deepEqual(capability.auth_modes, ["subscription"]);
  assert.deepEqual(capability.runtime, { kind: "claude-agent-sdk", version: "0.3.207", status: "ready" });
  assert.deepEqual(capability.max_turns, { min: 1, default: 8, max: 32 });
  assert.equal(capability.features.subscription_auth, true);
  assert.equal("account" in (capability.runtime as unknown as Record<string, unknown>), false);
  assert.equal(normalizeEngineCapability({ ...capability, max_turns: { min: 0, default: 8, max: 99 } })[0].max_turns, undefined);
});

test("probed_at (ARC-039 snapshot stamp) is normalized when present and dropped when malformed", () => {
  const base = {
    id: "local_llm", label: "Local Model", drivable: true, availability: { state: "available" },
    models: [{ id: "m", label: "M" }], auth_modes: ["none"], permission_modes: ["plan"], warnings: [], features: {},
  };
  const [stamped] = normalizeEngineCapability({ ...base, probed_at: "2026-07-22T01:00:00+00:00" });
  assert.equal(stamped.probed_at, "2026-07-22T01:00:00+00:00");
  assert.equal(normalizeEngineCapability({ ...base, probed_at: 12345 })[0].probed_at, undefined);
  assert.equal(normalizeEngineCapability(base)[0].probed_at, undefined, "absent stamp stays absent");
});

test("local platform catalogs are bounded, exact, credential-free, and additive to the legacy Ollama projection", () => {
  const base = {
    id: "local_llm", label: "Local Model", drivable: true, availability: { state: "available" },
    models: [{ id: "ollama-top", label: "Ollama top" }], default_model: "ollama-top",
    auth_modes: ["none"], permission_modes: ["plan"], warnings: [], features: {},
  };
  const [capability] = normalizeEngineCapability({
    ...base,
    default_platform: "ollama",
    platforms: [
      {
        id: "ollama", label: "Ollama", protocol: "ollama", availability: { state: "available" },
        models: [{ id: "ollama-a", label: "Ollama A" }], default_model: null,
        endpoint: "http://secret.invalid", headers: { authorization: "secret" }, api_key: "secret",
      },
      {
        id: "openai_compatible", label: "OpenAI-compatible server", protocol: "openai_compatible",
        availability: { state: "unavailable", code: "DENIED_PLATFORM_UNAVAILABLE", message: "Catalog unavailable", raw_error: "secret" },
        models: [{ id: "generic-a", label: "Generic A", reasoning_efforts: [] }], default_model: "generic-a",
      },
    ],
  });
  assert.deepEqual(capability.models.map(({ id }) => id), ["ollama-top"], "legacy top-level Ollama projection remains unchanged");
  assert.equal(capability.default_model, "ollama-top");
  assert.equal(capability.default_platform, "ollama");
  assert.deepEqual(capability.platforms?.map(({ id, protocol, models, default_model }) => ({ id, protocol, models: models.map((model) => model.id), default_model })), [
    { id: "ollama", protocol: "ollama", models: ["ollama-a"], default_model: undefined },
    { id: "openai_compatible", protocol: "openai_compatible", models: ["generic-a"], default_model: "generic-a" },
  ]);
  assert.deepEqual(capability.platforms?.[1].availability, { state: "unavailable", code: "DENIED_PLATFORM_UNAVAILABLE", message: "Catalog unavailable" });
  assert.equal(Object.hasOwn(capability.platforms?.[1].availability ?? {}, "raw_error"), false);
  for (const row of capability.platforms ?? []) {
    for (const secret of ["endpoint", "headers", "api_key", "raw_error"]) assert.equal(Object.hasOwn(row, secret), false);
  }

  const [legacy] = normalizeEngineCapability(base);
  assert.equal(legacy.platforms, undefined);
  assert.equal(legacy.default_platform, undefined);
  for (const platforms of [
    [{ id: "ollama", label: "Ollama", protocol: "openai_compatible", availability: { state: "available" }, models: [] }],
    [
      { id: "ollama", label: "First", protocol: "ollama", availability: { state: "available" }, models: [] },
      { id: "ollama", label: "Duplicate", protocol: "ollama", availability: { state: "available" }, models: [] },
    ],
  ]) {
    const [malformed] = normalizeEngineCapability({ ...base, default_platform: "ollama", platforms });
    assert.equal(malformed.platforms, undefined);
    assert.equal(malformed.default_platform, undefined);
  }
  const [vendor] = normalizeEngineCapability({ ...base, id: "claude", default_platform: "ollama", platforms: capability.platforms });
  assert.equal(vendor.platforms, undefined, "vendor engines cannot advertise a local platform profile");
});

test("malformed capability entries are isolated without breaking legacy descriptors", async () => {
  const client = new SessionClient(() => Promise.resolve({
    status: "OK",
    engines: [
      null,
      {
        id: "local_llm",
        label: "Local LLM",
        drivable: true,
        availability: { state: "available" },
        models: [],
        auth_modes: ["none"],
        permission_modes: ["plan"],
        warnings: [],
      },
    ],
  }) as Promise<LoopbackResponse>);
  const result = await client.capabilities();
  assert.equal(result.engines?.length, 1);
  assert.deepEqual(result.engines?.[0]?.features, {
    streaming: false,
    image_attachments: false,
    governed_context: undefined, // absent metadata is preserved, not coerced to an explicit denial
    diff_snapshots: false,
    writer_leasing: false,
    subscription_auth: false,
    controlled_tools: false,
    process_execution: false,
    workflows: false,
    audit_output: false,
  });
});
