/** Native node:test checks with injected transport; no runtime or network access. */
import assert from "node:assert/strict";
import { test, mock } from "node:test";
import { createRequire } from "node:module";
import path from "node:path";
import http from "node:http";

const require = createRequire(import.meta.url);
const output = process.env.KAIZEN_RUNTIME_TEST_OUTPUT;
assert.ok(output, "KAIZEN_RUNTIME_TEST_OUTPUT must name the fresh TypeScript output");
const { processFirstRuntimeCatalog } = require(path.join(output, "src/runtimeAvailability.js"));
const { probeLocalRuntimeCatalog, localRuntimeCatalogReady, waitForLocalRuntimeReady } = require(path.join(output, "src/localRuntimeTerminal.js"));
const profile = { platform: "llama.cpp", selectionId: "selected", baseUrl: "http://127.0.0.1:8080/v1", sha256: "0".repeat(64) };

test("default llama.cpp catalog probe refuses without touching HTTP", async () => {
  const called = mock.method(http, "get", () => { throw new Error("unexpected HTTP"); });
  try {
    assert.equal(await probeLocalRuntimeCatalog(profile, 100), false);
    assert.equal(await localRuntimeCatalogReady(profile), false);
    assert.equal(await waitForLocalRuntimeReady(profile, { attempts: 1 }), false);
    assert.equal(called.mock.callCount(), 0);
  } finally { called.mock.restore(); }
});

test("injected process-first bridge preserves stopped, unknown, and missing-model refusal", async () => {
  const calls = [];
  for (const state of ["stopped", "unknown", "not_ready", "model_missing", "ready"]) {
    const read = async (...args) => { calls.push(args); return { status: "OK", state, selection_id: "selected" }; };
    const probe = processFirstRuntimeCatalog("repo", () => "trusted-python", read);
    assert.equal(await probe(profile, 100), state === "ready");
  }
  assert.deepEqual(calls[0].slice(0, 3), ["repo", "trusted-python", "runtime-availability"]);
  assert.deepEqual(calls[0][3], { selection_id: "selected", base_url: profile.baseUrl, executable_sha256: profile.sha256 });
});

test("trust is checked for each probe and blocks transport after revocation", async () => {
  let trusted = true;
  let calls = 0;
  const probe = processFirstRuntimeCatalog("repo", () => {
    if (!trusted) throw new Error("untrusted workspace");
    return "trusted-python";
  }, async () => { calls++; return { status: "OK", state: "ready", selection_id: "selected" }; });
  assert.equal(await probe(profile, 100), true);
  trusted = false;
  await assert.rejects(probe(profile, 100), /untrusted/);
  assert.equal(calls, 1);
});

test("catalog readiness rejects a different selection and supports injected launch wait", async () => {
  const wrong = processFirstRuntimeCatalog("repo", () => "trusted-python", async () => ({ status: "OK", state: "ready", selection_id: "other" }));
  assert.equal(await localRuntimeCatalogReady(profile, wrong), false);
  const matching = processFirstRuntimeCatalog("repo", () => "trusted-python", async () => ({ status: "OK", state: "ready", selection_id: "selected" }));
  assert.equal(await waitForLocalRuntimeReady(profile, { attempts: 1, catalogProbe: matching }), true);
});
