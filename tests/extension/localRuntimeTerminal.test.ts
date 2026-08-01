import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import * as fs from "node:fs";
import * as path from "node:path";
import { test } from "node:test";

import { LocalRuntimeProfile } from "../../extension/src/localRuntimeProfiles";
import {
  LOCAL_RUNTIME_CATALOG_PROBE_TIMEOUT_MS,
  LOCAL_RUNTIME_PORT_PROBE_TIMEOUT_MS,
  LocalRuntimeConflictError,
  LoopbackPortProbeResult,
  disposeLocalRuntimeTerminal,
  isLocalRuntimeRunning,
  localRuntimeCatalogReady,
  localRuntimeTerminalName,
  localRuntimeCatalogUrl,
  localRuntimeTerminalOptions,
  revealLocalRuntimeTerminal,
  startLocalRuntimeTerminal,
  runtimeCatalogPayloadReady,
  waitForLocalRuntimeReady,
} from "../../extension/src/localRuntimeTerminal";
import { DisposableTerminalPort, TerminalOptionsShape, TerminalPort, WindowPort } from "../../extension/src/startDaemon";
import { profile } from "./localRuntimeTerminalHelpers";
import { makeTestTempDir } from "./tempRoot";

class FakeTerminal implements DisposableTerminalPort {
  shown = 0;
  disposed = 0;
  constructor(readonly name: string, public exitStatus: unknown = undefined) {}
  show(): void { this.shown += 1; }
  // VS Code disposal kills the terminal's process tree; the mock records it and marks the terminal dead.
  dispose(): void { this.disposed += 1; this.exitStatus = { code: 0 }; }
}

class FakeWindow implements WindowPort<FakeTerminal> {
  created: TerminalOptionsShape[] = [];
  constructor(public terminals: FakeTerminal[] = []) {}
  createTerminal(options: TerminalOptionsShape): FakeTerminal {
    this.created.push(options);
    const terminal = new FakeTerminal(options.name);
    this.terminals.push(terminal);
    return terminal;
  }
}

function verifiedProfile(): { devroot: string; selected: LocalRuntimeProfile } {
  const devroot = makeTestTempDir("runtime-probe-");
  const runtimeDirectory = path.join(devroot, "Ollama", "runtime");
  fs.mkdirSync(runtimeDirectory, { recursive: true });
  const executable = path.join(runtimeDirectory, "ollama.exe");
  fs.writeFileSync(executable, "verified", "utf8");
  const selected = profile("ollama", "v-probe");
  selected.runtimeDirectory = runtimeDirectory;
  selected.executable = executable;
  selected.sha256 = createHash("sha256").update("verified").digest("hex");
  selected.manifestPath = path.join(runtimeDirectory, "manifest.json");
  return { devroot, selected };
}

test("Ollama terminal is direct, visible-owned, loopback-only, and uses the DEVROOT model store", () => {
  const selected = profile("ollama");
  const options = localRuntimeTerminalOptions(selected, "D:\\dev");
  assert.equal(options.shellPath, selected.executable);
  assert.deepEqual(options.shellArgs, ["serve"]);
  assert.deepEqual(options.env, { OLLAMA_HOST: "127.0.0.1:11434", OLLAMA_MODELS: path.join("D:\\dev", "Ollama", "models") });
  assert.match(options.message, /visible terminal owns the process/);
  assert.match(options.message, /not proof.*live/);
});

test("llama.cpp terminal passes one model and explicit loopback host/port directly", () => {
  const selected = profile("llama.cpp", "b1");
  const model = "D:\\dev\\models\\one.gguf";
  const options = localRuntimeTerminalOptions(selected, "D:\\dev", model);
  assert.equal(options.shellPath, selected.executable);
  assert.deepEqual(options.shellArgs, ["--model", model, "--host", "127.0.0.1", "--port", "8080"]);
  assert.equal(options.env, undefined);
});

test("exact live selected terminal is revealed and reused", async () => {
  const selected = profile("llama.cpp", "b1");
  const live = new FakeTerminal(localRuntimeTerminalName(selected));
  const window = new FakeWindow([live]);
  assert.equal(revealLocalRuntimeTerminal(window, selected), live);
  const result = await startLocalRuntimeTerminal(window, selected, "D:\\dev", "D:\\dev\\models\\one.gguf");
  assert.equal(result.created, false);
  assert.equal(result.terminal, live);
  assert.equal(window.created.length, 0);
  assert.equal(live.shown, 2);
});

test("UIX-021: running state derives from a live platform terminal and ignores an exited one", () => {
  const selected = profile("ollama", "v1");
  const live = new FakeTerminal(localRuntimeTerminalName(selected));
  const runningWindow = new FakeWindow([live]);
  assert.equal(isLocalRuntimeRunning(runningWindow, "ollama"), true);
  assert.equal(isLocalRuntimeRunning(runningWindow, "llama.cpp"), false, "a different platform is not running");
  // An exited runtime terminal is not running even though its name still matches the platform prefix.
  const exited = new FakeTerminal(localRuntimeTerminalName(selected), { code: 1 });
  assert.equal(isLocalRuntimeRunning(new FakeWindow([exited]), "ollama"), false);
  // An unrelated terminal does not count as a running runtime.
  assert.equal(isLocalRuntimeRunning(new FakeWindow([new FakeTerminal("Some other terminal")]), "ollama"), false);
});

test("UIX-021: Stop disposes exactly the platform's live terminal(s) and reports the count", () => {
  const ollama = new FakeTerminal(localRuntimeTerminalName(profile("ollama", "v1")));
  const llama = new FakeTerminal(localRuntimeTerminalName(profile("llama.cpp", "b1")));
  const window = new FakeWindow([ollama, llama]);
  const disposed = disposeLocalRuntimeTerminal(window, "ollama");
  assert.equal(disposed, 1, "exactly the ollama runtime terminal is disposed");
  assert.equal(ollama.disposed, 1, "the ollama terminal's process tree was killed");
  assert.equal(llama.disposed, 0, "the llama.cpp terminal is untouched");
  // The disposed terminal is now dead, so the platform reads as stopped and a second Stop is a no-op.
  assert.equal(isLocalRuntimeRunning(window, "ollama"), false);
  assert.equal(disposeLocalRuntimeTerminal(window, "ollama"), 0, "no live terminal remains to stop");
  // llama.cpp remains live and stoppable independently.
  assert.equal(isLocalRuntimeRunning(window, "llama.cpp"), true);
  assert.equal(disposeLocalRuntimeTerminal(window, "llama.cpp"), 1);
  assert.equal(llama.disposed, 1);
});

test("different live profile on the same platform blocks a conflicting port launch", async () => {
  const running = profile("ollama", "v1");
  const selected = profile("ollama", "v2");
  const window = new FakeWindow([new FakeTerminal(localRuntimeTerminalName(running))]);
  await assert.rejects(startLocalRuntimeTerminal(window, selected, "D:\\dev"), /Another ollama profile.*Stop it there with Ctrl\+C/);
  assert.equal(window.created.length, 0);
});

test("terminal identity includes immutable manifest, hash, executable path, and endpoint", async () => {
  const running = profile("ollama", "v1");
  const changedEndpoint = { ...running, baseUrl: "http://127.0.0.1:11435/v1" };
  const changedExecutable = { ...running, executable: `${running.executable}.other` };
  assert.notEqual(localRuntimeTerminalName(running), localRuntimeTerminalName(changedEndpoint));
  assert.notEqual(localRuntimeTerminalName(running), localRuntimeTerminalName(changedExecutable));
  const window = new FakeWindow([new FakeTerminal(localRuntimeTerminalName(running))]);
  assert.equal(revealLocalRuntimeTerminal(window, changedEndpoint), undefined);
  assert.equal(revealLocalRuntimeTerminal(window, changedExecutable), undefined);
  await assert.rejects(startLocalRuntimeTerminal(window, changedEndpoint, "D:\\dev"), /Another ollama profile/);
  assert.equal(window.created.length, 0);
});

test("new launch re-hashes the selected executable and refuses tampering", async () => {
  const runtimeDirectory = makeTestTempDir("runtime-terminal-");
  const executable = path.join(runtimeDirectory, "ollama.exe");
  fs.writeFileSync(executable, "verified", "utf8");
  const selected = profile("ollama", "v3");
  selected.runtimeDirectory = runtimeDirectory;
  selected.executable = executable;
  selected.sha256 = createHash("sha256").update("verified").digest("hex");
  fs.writeFileSync(executable, "tampered", "utf8");
  const window = new FakeWindow();
  await assert.rejects(startLocalRuntimeTerminal(window, selected, path.dirname(runtimeDirectory)), /failed SHA-256 verification/);
  assert.equal(window.created.length, 0);
});

test("a bounded free-port result permits one new visible terminal", async () => {
  const { devroot, selected } = verifiedProfile();
  const calls: Array<{ host: string; port: number; timeoutMs: number }> = [];
  const window = new FakeWindow();
  const result = await startLocalRuntimeTerminal(window, selected, devroot, undefined, async (host, port, timeoutMs) => {
    calls.push({ host, port, timeoutMs });
    return { state: "free" };
  });
  assert.equal(result.created, true);
  assert.equal(window.created.length, 1);
  assert.deepEqual(calls, [{ host: "127.0.0.1", port: 11434, timeoutMs: LOCAL_RUNTIME_PORT_PROBE_TIMEOUT_MS }]);
  assert.ok(LOCAL_RUNTIME_PORT_PROBE_TIMEOUT_MS > 0 && LOCAL_RUNTIME_PORT_PROBE_TIMEOUT_MS <= 1_000);
});

test("readiness polling stops when the selected model catalog becomes usable", async () => {
  const selected = profile("ollama");
  const states = [false, false, true];
  const calls: Array<[string, number]> = [];
  const ready = await waitForLocalRuntimeReady(selected, {
    attempts: 3,
    intervalMs: 0,
    catalogProbe: async (candidate, timeoutMs) => {
      calls.push([candidate.selectionId, timeoutMs]);
      return states.shift()!;
    },
  });
  assert.equal(ready, true);
  assert.deepEqual(calls, [
    [selected.selectionId, LOCAL_RUNTIME_CATALOG_PROBE_TIMEOUT_MS],
    [selected.selectionId, LOCAL_RUNTIME_CATALOG_PROBE_TIMEOUT_MS],
    [selected.selectionId, LOCAL_RUNTIME_CATALOG_PROBE_TIMEOUT_MS],
  ]);
});

test("readiness targets and validates the runtime-specific model catalog", () => {
  const ollama = profile("ollama");
  const llamaCpp = profile("llama.cpp");
  assert.equal(localRuntimeCatalogUrl(ollama).href, "http://127.0.0.1:11434/api/tags");
  assert.equal(localRuntimeCatalogUrl(llamaCpp).href, "http://127.0.0.1:8080/v1/models");
  assert.equal(runtimeCatalogPayloadReady(ollama, 200, '{"models":[]}'), true);
  assert.equal(runtimeCatalogPayloadReady(llamaCpp, 200, '{"data":[]}'), true);
  assert.equal(runtimeCatalogPayloadReady(ollama, 200, '{"data":[]}'), false);
  assert.equal(runtimeCatalogPayloadReady(llamaCpp, 503, '{"data":[]}'), false);
  assert.equal(runtimeCatalogPayloadReady(ollama, 200, "not-json"), false);
});

test("a healthy live catalog is reusable without creating or claiming a terminal", async () => {
  const selected = profile("ollama");
  const calls: Array<[string, number]> = [];
  assert.equal(await localRuntimeCatalogReady(selected, async (candidate, timeoutMs) => {
    calls.push([candidate.selectionId, timeoutMs]);
    return true;
  }), true);
  assert.deepEqual(calls, [[selected.selectionId, LOCAL_RUNTIME_CATALOG_PROBE_TIMEOUT_MS]]);
});

test("a failed live-catalog probe remains unavailable", async () => {
  assert.equal(await localRuntimeCatalogReady(profile("ollama"), async () => {
    throw new Error("probe failed");
  }), false);
});

test("readiness polling is bounded and cancellation fails closed", async () => {
  const selected = profile("llama.cpp");
  let calls = 0;
  assert.equal(await waitForLocalRuntimeReady(selected, {
    attempts: 2,
    intervalMs: 0,
    catalogProbe: async () => { calls += 1; return false; },
  }), false);
  assert.equal(calls, 2);
  const controller = new AbortController();
  controller.abort();
  assert.equal(await waitForLocalRuntimeReady(selected, {
    signal: controller.signal,
    catalogProbe: async () => { throw new Error("must not probe"); },
  }), false);
  const exited = new FakeTerminal("exited", { code: 1 });
  assert.equal(await waitForLocalRuntimeReady(selected, {
    terminal: exited,
    catalogProbe: async () => { throw new Error("exited terminal must not probe"); },
  }), false);
});

test("a catalog response cannot win after cancellation or terminal exit", async () => {
  const selected = profile("ollama");
  const controller = new AbortController();
  let finishCancelled!: (ready: boolean) => void;
  const cancelled = waitForLocalRuntimeReady(selected, {
    attempts: 1,
    signal: controller.signal,
    catalogProbe: async () => await new Promise<boolean>((resolve) => { finishCancelled = resolve; }),
  });
  await Promise.resolve();
  controller.abort();
  finishCancelled(true);
  assert.equal(await cancelled, false);

  const terminal = new FakeTerminal("starting");
  let finishExited!: (ready: boolean) => void;
  const exited = waitForLocalRuntimeReady(selected, {
    attempts: 1,
    terminal,
    catalogProbe: async () => await new Promise<boolean>((resolve) => { finishExited = resolve; }),
  });
  await Promise.resolve();
  terminal.exitStatus = { code: 1 };
  finishExited(true);
  assert.equal(await exited, false);
});

for (const denied of [
  { result: { state: "occupied" } as LoopbackPortProbeResult, pattern: /already in use.*selected fork\/version cannot be proven.*stop the existing server/i },
  { result: { state: "timeout" } as LoopbackPortProbeResult, pattern: /bounded loopback probe.*timed out.*no runtime was started/i },
  { result: { state: "error", code: "EACCES" } as LoopbackPortProbeResult, pattern: /loopback probe.*failed \(EACCES\).*no runtime was started/i },
]) {
  test(`port probe ${denied.result.state} fails closed without creating a terminal`, async () => {
    const { devroot, selected } = verifiedProfile();
    const window = new FakeWindow();
    await assert.rejects(startLocalRuntimeTerminal(window, selected, devroot, undefined, async () => denied.result), denied.pattern);
    assert.equal(window.created.length, 0);
  });
}

test("state (d): occupied-port and same-platform terminal conflicts are typed conflicts, probe failures are not", async () => {
  const running = profile("ollama", "v1");
  const window = new FakeWindow([new FakeTerminal(localRuntimeTerminalName(running))]);
  await assert.rejects(startLocalRuntimeTerminal(window, profile("ollama", "v2"), "D:\\dev"), (error: unknown) => {
    assert.ok(error instanceof LocalRuntimeConflictError, "the same-platform terminal conflict is a typed conflict");
    assert.equal((error as LocalRuntimeConflictError).conflict, "terminal");
    return true;
  });
  const occupied = verifiedProfile();
  await assert.rejects(startLocalRuntimeTerminal(new FakeWindow(), occupied.selected, occupied.devroot, undefined, async () => ({ state: "occupied" })), (error: unknown) => {
    assert.ok(error instanceof LocalRuntimeConflictError, "an occupied port is a typed conflict");
    assert.equal((error as LocalRuntimeConflictError).conflict, "port");
    return true;
  });
  // Timeout and transport errors remain generic launch failures, not conflicts.
  const timedOut = verifiedProfile();
  await assert.rejects(startLocalRuntimeTerminal(new FakeWindow(), timedOut.selected, timedOut.devroot, undefined, async () => ({ state: "timeout" })), (error: unknown) => {
    assert.ok(!(error instanceof LocalRuntimeConflictError), "a timed-out probe is not conflict wording");
    return true;
  });
});

test("win32 GOTCHA: drive/path casing never renames the profile terminal or breaks owned reveal", (t) => {
  const selected = profile("ollama", "v1");
  const recased: LocalRuntimeProfile = {
    ...selected,
    manifestPath: selected.manifestPath.replace(/^D:/, "d:"),
    executable: selected.executable.toUpperCase(),
  };
  if (process.platform !== "win32") {
    // The samePath contract is win32-only; elsewhere paths stay byte-exact and the digest stays stable.
    assert.equal(localRuntimeTerminalName(selected), localRuntimeTerminalName({ ...selected }));
    t.diagnostic("win32 casing invariance skipped off-Windows");
    return;
  }
  assert.equal(localRuntimeTerminalName(recased), localRuntimeTerminalName(selected), "casing differences digest identically (samePath semantics)");
  const live = new FakeTerminal(localRuntimeTerminalName(selected));
  const window = new FakeWindow([live]);
  assert.equal(revealLocalRuntimeTerminal(window, recased), live, "the owned terminal is revealed despite drive-casing drift");
  // A real identity change (different executable file) still renames the terminal.
  assert.notEqual(localRuntimeTerminalName({ ...selected, executable: `${selected.executable}.other` }), localRuntimeTerminalName(selected));
});
