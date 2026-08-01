import assert from "node:assert/strict";
import { test } from "node:test";

import { ComposerProfileStoreClient, type ComposerProfileStoreRunner } from "../../extension/src/composerProfileStoreClient";
import { normalizeComposerState } from "../../extension/src/composerControlChart";

test("composer Profile client routes workspace-isolated state through stdin-only profile-store", async () => {
  const calls: Array<{ root: string; python: string; subcommand: string; request: Record<string, unknown>; timeout: number; environment: Record<string, string> }> = [];
  const persisted = normalizeComposerState({
    profiles: [{ id: "profile:work", serviceValue: "engine:codex", name: "Work", authMode: "subscription" }],
    selectedProfileByService: { "engine:codex": "profile:work" },
  });
  const runner: ComposerProfileStoreRunner = async (root, python, subcommand, request, timeout, environment) => {
    calls.push({ root, python, subcommand, request, timeout: timeout ?? 30000, environment: environment ?? {} });
    return request.action === "load" ? { status: "OK", state: persisted } : { status: "OK", action: request.action };
  };
  const client = new ComposerProfileStoreClient("D:/kaizen", "D:/workspace", () => "D:/venv/python.exe", runner);
  assert.deepEqual(await client.load(), persisted);
  await client.save(persisted);
  assert.deepEqual(calls.map((call) => call.request.action), ["load", "save"]);
  for (const call of calls) {
    assert.equal(call.root, "D:/kaizen");
    assert.equal(call.python, "D:/venv/python.exe");
    assert.equal(call.subcommand, "profile-store");
    assert.equal(call.environment.KAIZEN_REPO_ROOT, "D:/workspace");
    assert.equal(JSON.stringify(call.environment).includes("passphrase"), false);
  }
});

test("composer Profile client keeps passphrase in the stdin request and surfaces only structured denial", async () => {
  const requests: Record<string, unknown>[] = [];
  const runner: ComposerProfileStoreRunner = async (_root, _python, _subcommand, request) => {
    requests.push(request);
    return { status: "DENIED", code: "DENIED_PROFILE_BUNDLE_AUTH", required_action: "enter the exact transfer passphrase" };
  };
  const client = new ComposerProfileStoreClient("D:/kaizen", "D:/workspace", () => "python", runner);
  await assert.rejects(
    client.inspectBundle("E:/transfer/profiles.akprofile", "one-time passphrase"),
    /DENIED_PROFILE_BUNDLE_AUTH: enter the exact transfer passphrase/,
  );
  assert.deepEqual(requests, [{ action: "inspect-import", sourcePath: "E:/transfer/profiles.akprofile", passphrase: "one-time passphrase" }]);
});

test("composer Profile client submits exact per-Profile conflict choices through stdin", async () => {
  const requests: Record<string, unknown>[] = [];
  const runner: ComposerProfileStoreRunner = async (_root, _python, _subcommand, request) => {
    requests.push(request);
    return { status: "OK", state: normalizeComposerState(undefined) };
  };
  const client = new ComposerProfileStoreClient("D:/kaizen", "D:/workspace", () => "python", runner);
  await client.importBundle("E:/transfer/profiles.akprofile", "one-time passphrase", [
    { importedId: "profile:source", choice: "existing", existingId: "profile:workspace" },
  ]);
  assert.deepEqual(requests, [{
    action: "import",
    sourcePath: "E:/transfer/profiles.akprofile",
    passphrase: "one-time passphrase",
    conflictPolicy: "resolve",
    conflictResolutions: [{ importedId: "profile:source", choice: "existing", existingId: "profile:workspace" }],
  }]);
});
