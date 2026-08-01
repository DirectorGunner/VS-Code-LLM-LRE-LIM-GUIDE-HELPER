import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import * as fs from "node:fs";
import * as path from "node:path";
import { test } from "node:test";

import {
  daemonEnvironment,
  discoverLocalRuntimeProfiles,
  LocalRuntimePlatform,
  selectLocalRuntimeProfile,
  validateDevrootGguf,
} from "../../extension/src/localRuntimeProfiles";
import { extensionSource } from "./chatAssetsHelpers";
import { makeTestTempDir } from "./tempRoot";

function sha256(value: Buffer): string {
  return createHash("sha256").update(value).digest("hex");
}

function installProfile(
  devroot: string,
  platform: LocalRuntimePlatform,
  options: { tag?: string; variant?: string; commit?: string | null; baseUrl?: string; hash?: string; sourceRepository?: string } = {},
): { manifestPath: string; selectionId: string; executable: string } {
  const platformDirectory = platform === "ollama" ? "Ollama" : "llama.cpp";
  const fork = platform === "ollama" ? "ollama/ollama" : "ggml-org/llama.cpp";
  const tag = options.tag ?? (platform === "ollama" ? "v1.2.3" : "b1234");
  const variant = options.variant ?? "windows-amd64";
  const runtimeDirectory = path.join(devroot, platformDirectory, "runtimes", ...fork.split("/"), tag, variant);
  fs.mkdirSync(runtimeDirectory, { recursive: true });
  const executable = path.join(runtimeDirectory, platform === "ollama" ? "ollama.exe" : "llama-server.exe");
  const bytes = Buffer.from(`${platform}-${tag}-${variant}`);
  fs.writeFileSync(executable, bytes);
  const selectionId = `${fork}@${tag}+${variant}`;
  const manifest = {
    schema_version: 1,
    runtime: platform,
    platform,
    selection_id: selectionId,
    fork,
    source_repository: options.sourceRepository ?? `https://github.com/${fork}`,
    version: tag.replace(/^[vb]/, ""),
    tag,
    ...(options.commit === null ? {} : { commit: options.commit ?? "0123456789abcdef" }),
    variant,
    runtime_directory: runtimeDirectory,
    executable,
    sha256: options.hash ?? sha256(bytes),
    protocol: platform === "ollama" ? "ollama-http" : "openai-compatible-http",
    base_url: options.baseUrl ?? (platform === "ollama" ? "http://127.0.0.1:11434/v1" : "http://127.0.0.1:8080/v1"),
    installed_at: "2026-07-20T00:00:00Z",
  };
  const manifestPath = path.join(runtimeDirectory, "manifest.json");
  fs.writeFileSync(manifestPath, `${JSON.stringify(manifest)}\n`, "utf8");
  return { manifestPath, selectionId, executable };
}

function writeActive(devroot: string, platform: LocalRuntimePlatform, selectionId: string): void {
  const platformDirectory = platform === "ollama" ? "Ollama" : "llama.cpp";
  fs.writeFileSync(path.join(devroot, platformDirectory, "active.json"), `${JSON.stringify({ schema_version: 1, platform, selection_id: selectionId })}\n`, "utf8");
}

test("discovers only validated schema-v1 Ollama and llama.cpp profiles and resolves root active.json", async () => {
  const devroot = makeTestTempDir("runtime-catalog-");
  const ollama = installProfile(devroot, "ollama");
  const llama = installProfile(devroot, "llama.cpp", { commit: null });
  writeActive(devroot, "ollama", ollama.selectionId);
  writeActive(devroot, "llama.cpp", llama.selectionId);

  const catalog = await discoverLocalRuntimeProfiles(devroot);
  assert.equal(catalog.issues.length, 0);
  assert.deepEqual(catalog.profiles.map((profile) => profile.selectionId).sort(), [llama.selectionId, ollama.selectionId].sort());
  assert.equal(catalog.active.ollama?.selectionId, ollama.selectionId);
  assert.equal(catalog.active["llama.cpp"]?.selectionId, llama.selectionId);
  assert.equal(catalog.active["llama.cpp"]?.commit, undefined, "commit is optional when the release does not publish one");
  assert.deepEqual(daemonEnvironment(catalog), {
    KAIZEN_LLM_BASE_URL: "http://127.0.0.1:11434/v1",
    KAIZEN_OPENAI_COMPAT_BASE_URL: "http://127.0.0.1:8080/v1",
  });
});

test("rejects hash mismatch, non-loopback endpoint, and executable escape", async () => {
  const devroot = makeTestTempDir("runtime-reject-");
  installProfile(devroot, "ollama", { hash: "0".repeat(64) });
  installProfile(devroot, "llama.cpp", { tag: "b1234", baseUrl: "http://localhost:8080/v1" });
  const escapedProfile = installProfile(devroot, "llama.cpp", { tag: "b1235" });
  const manifest = JSON.parse(fs.readFileSync(escapedProfile.manifestPath, "utf8")) as Record<string, unknown>;
  const escaped = path.join(devroot, "outside.exe");
  fs.writeFileSync(escaped, "outside", "utf8");
  manifest.executable = escaped;
  manifest.sha256 = sha256(Buffer.from("outside"));
  fs.writeFileSync(escapedProfile.manifestPath, JSON.stringify(manifest), "utf8");

  const catalog = await discoverLocalRuntimeProfiles(devroot);
  assert.equal(catalog.profiles.length, 0);
  assert.equal(catalog.issues.length, 3);
  assert.ok(catalog.issues.some((issue) => /SHA-256 mismatch/.test(issue.reason)));
  assert.ok(catalog.issues.some((issue) => /loopback HTTP/.test(issue.reason)));
  assert.ok(catalog.issues.some((issue) => /escaped runtime_directory/.test(issue.reason)));
});

test("rejects source repository query and fragment credential surfaces before QuickPick projection", async () => {
  const devroot = makeTestTempDir("runtime-source-url-");
  installProfile(devroot, "ollama", { sourceRepository: "https://github.com/ollama/ollama?token=secret" });
  installProfile(devroot, "llama.cpp", { sourceRepository: "https://github.com/ggml-org/llama.cpp#credential" });
  const catalog = await discoverLocalRuntimeProfiles(devroot);
  assert.equal(catalog.profiles.length, 0);
  assert.equal(catalog.issues.filter((issue) => /credential-free HTTPS/.test(issue.reason)).length, 2);
  assert.doesNotMatch(JSON.stringify(catalog), /token=secret|#credential/);
});

/** Windows realpath can normalize the drive letter differently from the fixture helpers (D: vs d:); compare canonically. */
const canon = (value: string): string => (process.platform === "win32" ? value.toLowerCase() : value);

test("atomic selection revalidates the installed profile and updates only platform active.json", async () => {
  const devroot = makeTestTempDir("runtime-select-");
  const old = installProfile(devroot, "ollama", { tag: "v1.0.0" });
  const next = installProfile(devroot, "ollama", { tag: "v1.1.0" });
  writeActive(devroot, "ollama", old.selectionId);
  const initial = await discoverLocalRuntimeProfiles(devroot);
  const requested = initial.profiles.find((profile) => profile.selectionId === next.selectionId)!;

  const selected = await selectLocalRuntimeProfile(devroot, requested);
  assert.equal(selected.active.ollama?.selectionId, next.selectionId);
  const pointer = JSON.parse(fs.readFileSync(path.join(devroot, "Ollama", "active.json"), "utf8")) as Record<string, unknown>;
  assert.equal(pointer.selection_id, next.selectionId);
  assert.equal(canon(String(pointer.manifest_path)), canon(next.manifestPath));
  assert.equal(pointer.active, true);
  assert.equal(fs.readdirSync(path.join(devroot, "Ollama")).some((entry) => entry.endsWith(".tmp")), false);
});

test("duplicate selection identities are rejected instead of binding an arbitrary physical profile", async () => {
  const devroot = makeTestTempDir("runtime-duplicate-");
  const first = installProfile(devroot, "ollama", { tag: "v2.0.0" });
  const duplicateDirectory = path.join(devroot, "Ollama", "runtimes", "duplicate", "ollama", "v2.0.0", "windows-amd64");
  fs.mkdirSync(duplicateDirectory, { recursive: true });
  const executable = path.join(duplicateDirectory, "ollama.exe");
  const bytes = Buffer.from("duplicate");
  fs.writeFileSync(executable, bytes);
  const duplicate = JSON.parse(fs.readFileSync(first.manifestPath, "utf8")) as Record<string, unknown>;
  duplicate.runtime_directory = duplicateDirectory;
  duplicate.executable = executable;
  duplicate.sha256 = sha256(bytes);
  fs.writeFileSync(path.join(duplicateDirectory, "manifest.json"), JSON.stringify(duplicate), "utf8");

  const catalog = await discoverLocalRuntimeProfiles(devroot);
  assert.equal(catalog.profiles.length, 0);
  assert.equal(catalog.issues.filter((issue) => /duplicate selection_id/.test(issue.reason)).length, 2);
});

test("GGUF validation accepts only a physical DEVROOT-contained .gguf file", async () => {
  const devroot = makeTestTempDir("runtime-gguf-");
  const modelDirectory = path.join(devroot, "models");
  fs.mkdirSync(modelDirectory);
  const model = path.join(modelDirectory, "model.gguf");
  fs.writeFileSync(model, "gguf", "utf8");
  assert.equal(canon(await validateDevrootGguf(devroot, model)), canon(fs.realpathSync(model)));
  await assert.rejects(validateDevrootGguf(devroot, path.join(modelDirectory, "model.bin")), /\.gguf/);

  const otherRoot = makeTestTempDir("runtime-outside-");
  const outside = path.join(otherRoot, "outside.gguf");
  fs.writeFileSync(outside, "gguf", "utf8");
  await assert.rejects(validateDevrootGguf(devroot, outside), /inside DEVROOT/);
});

test("daemon command refreshes active runtime pointers before terminal environment construction", () => {
  const source = extensionSource();
  const commandStart = source.indexOf('registerCommand("kaizen.startDaemon"');
  const commandEnd = source.indexOf('registerCommand("kaizen.stopDaemon"', commandStart);
  assert.ok(commandStart >= 0 && commandEnd > commandStart);
  const command = source.slice(commandStart, commandEnd);
  const refresh = command.indexOf("await discoverLocalRuntimeProfiles(runtimeDevroot)");
  const launch = command.indexOf("startDaemonTerminal(");
  assert.ok(refresh >= 0 && launch > refresh, "active runtime pointers must be read before an immediate daemon launch");
  assert.match(command, /startDaemonTerminal\([^;]+daemonEnvironment\(store\.runtimeCatalog\)\)/s);

  for (const commandId of ["kaizen.selectLocalRuntime", "kaizen.startLocalRuntime"]) {
    const start = source.indexOf(`registerCommand("${commandId}"`);
    const end = source.indexOf("vscode.commands.registerCommand", start + 1);
    assert.ok(start >= 0 && end > start);
    assert.match(source.slice(start, end), /store\.runtimeCatalog = await discoverLocalRuntimeProfiles\(runtimeDevroot\)/, `${commandId} must reject a stale catalog before resolving a profile`);
  }
});

test("Fleet exposes exact local runtime identity and explicit select and visible-start actions", () => {
  const views = fs.readFileSync(path.resolve(process.cwd(), "src", "views.ts"), "utf8");
  // UIX-021: a stopped runtime still describes the selected profile; the running branch precedes it.
  assert.match(views, /: active \? runtimeProfileDescription\(active\) :/);
  assert.match(views, /Selected: \$\{active\.fork\}/);
  assert.match(views, /\$\{active\.version\} · \$\{active\.variant\}/);
  assert.match(views, /Change fork, version, or variant/);
  assert.match(views, /command: \{ command: "kaizen\.selectLocalRuntime"[^}]+arguments: \[platform\]/);
  assert.match(views, /Start selected profile in visible terminal/);
  assert.match(views, /command: \{ command: "kaizen\.startLocalRuntime"[^}]+arguments: \[platform\]/);
  assert.match(views, /Refuses to replace a process already using its configured port/);
  // UIX-021: a running runtime instead exposes an inline Stop keyed on owned live-terminal state.
  assert.match(views, /const running = state === "owned";/);
  assert.match(views, /const running = this\.store\.runtimeRunning\[platform\] === "owned";/);
  assert.match(views, /command: \{ command: "kaizen\.stopLocalRuntime"[^}]+arguments: \[platform\]/);
  assert.match(views, /context: running \? "local-runtime-running"/);
});
