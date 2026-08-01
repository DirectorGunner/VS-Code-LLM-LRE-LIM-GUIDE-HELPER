import assert from "node:assert/strict";
import { test } from "node:test";
import { createHash } from "node:crypto";
import * as fs from "node:fs";
import * as path from "node:path";

import { discoverExtensionRuntimeRegistrations } from "../../extension/src/extensionRuntimeRegistrations";
import { extensionSource } from "./chatAssetsHelpers";
import { makeTestTempDir } from "./tempRoot";

function fakeExtension(id: string, relativeExecutable: string, bytes: Buffer, version: unknown = "1.2.3") {
  const extensionPath = makeTestTempDir(id.replace(/[^A-Za-z0-9._-]/g, "-"));
  const executable = path.join(extensionPath, ...relativeExecutable.split("/"));
  fs.mkdirSync(path.dirname(executable), { recursive: true });
  fs.writeFileSync(executable, bytes);
  return { id, extensionPath, version };
}

test("extension runtime discovery returns exact allowlisted registrations in stable order without activation", async () => {
  const codexBytes = Buffer.from("codex-extension-binary");
  const claudeBytes = Buffer.from("claude-extension-binary");
  const codex = fakeExtension("OpenAI.ChatGPT", "bin/windows-x86_64/codex.exe", codexBytes, "26.707.71524");
  const claude = fakeExtension("anthropic.claude-code", "resources/native-binary/claude.exe", claudeBytes, "2.1.177");
  const registrations = await discoverExtensionRuntimeRegistrations([claude, codex], "win32");
  assert.deepEqual(registrations.map(({ provider_id, transport_id, extension_id, extension_version, executable_relative_path, executable_sha256 }) => ({
    provider_id, transport_id, extension_id, extension_version, executable_relative_path, executable_sha256,
  })), [
    {
      provider_id: "codex",
      transport_id: "codex-vscode",
      extension_id: "openai.chatgpt",
      extension_version: "26.707.71524",
      executable_relative_path: "bin/windows-x86_64/codex.exe",
      executable_sha256: createHash("sha256").update(codexBytes).digest("hex"),
    },
    {
      provider_id: "claude",
      transport_id: "claude-vscode",
      extension_id: "anthropic.claude-code",
      extension_version: "2.1.177",
      executable_relative_path: "resources/native-binary/claude.exe",
      executable_sha256: createHash("sha256").update(claudeBytes).digest("hex"),
    },
  ]);
  assert.equal(registrations[0].extension_root, fs.realpathSync.native(codex.extensionPath));
  assert.equal(registrations[1].extension_root, fs.realpathSync.native(claude.extensionPath));
});

test("extension runtime discovery rejects missing, malformed, and non-Windows candidates", async () => {
  const missing = { id: "openai.chatgpt", extensionPath: makeTestTempDir("missing-codex-"), version: "1.0.0" };
  const malformed = fakeExtension("anthropic.claude-code", "resources/native-binary/claude.exe", Buffer.from("x"), "\n");
  assert.deepEqual(await discoverExtensionRuntimeRegistrations([missing, malformed], "win32"), []);
  assert.deepEqual(await discoverExtensionRuntimeRegistrations([missing], "linux"), []);
});

test("activation sends registrations only through keepalive and rescans extension changes without waking an engine", () => {
  const extensionRoot = process.env.KAIZEN_EXTENSION_ROOT;
  if (!extensionRoot) throw new Error("KAIZEN_EXTENSION_ROOT is required");
  const source = extensionSource();
  assert.match(source, /vscode\.extensions\.all\.map/);
  assert.doesNotMatch(source, /\.activate\(\)/, "provider discovery must not activate another extension");
  assert.match(source, /"engine\/keepalive", \{ window_id: windowId, runtime_registrations: runtimeRegistrations \}/);
  assert.match(source, /vscode\.extensions\.onDidChange\(\(\) => \{[\s\S]*?engineSupervisor\.connected[\s\S]*?engineSupervisor\.refreshKeepalive\(\)[\s\S]*?: discoverBundledProviderRuntimes\(\)/);
});
