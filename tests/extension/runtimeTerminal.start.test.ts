import assert from "node:assert/strict";
import { test } from "node:test";

import { LocalRuntimeProfile } from "../../extension/src/localRuntimeProfiles";
import { LocalRuntimeConflictError } from "../../extension/src/localRuntimeTerminal";
import { ModelSelection, RuntimeStartPorts, runStartLocalRuntime, runtimePlatformLabel } from "../../extension/src/runtimeStartCommand";
import { UI_TEXT } from "../../extension/src/uiText";
import { profile } from "./localRuntimeTerminalHelpers";

// ---------------------------------------------------------------------------------------------------
// runStartLocalRuntime seam (fix F2 runtime truth + F4 fleet refresh): the four-state endpointReady x
// owned contract, wording via the host text map only, and refresh emissions at every transition with
// zero reliance on any polling interval (pollSeconds=0 equivalent: nothing here ever ticks a timer).
// ---------------------------------------------------------------------------------------------------

const startText = UI_TEXT.localRuntime;

interface SeamOptions {
  devroot?: boolean;
  profile?: LocalRuntimeProfile | undefined;
  endpointReady?: boolean;
  owned?: boolean;
  model?: ModelSelection;
  launchError?: Error;
  ready?: boolean;
  cancelled?: boolean;
  ensureOk?: boolean;
  refreshOk?: boolean;
}

function seamHarness(options: SeamOptions = {}): {
  ports: RuntimeStartPorts<{ terminal: string }>;
  events: string[];
  infos: string[];
  warns: string[];
  external: Array<[string, boolean]>;
  activities: Array<[string, string]>;
} {
  const events: string[] = [];
  const infos: string[] = [];
  const warns: string[] = [];
  const external: Array<[string, boolean]> = [];
  const activities: Array<[string, string]> = [];
  const resolved = "profile" in options ? options.profile : profile("ollama", "v1");
  const ports: RuntimeStartPorts<{ terminal: string }> = {
    devrootAvailable: () => options.devroot !== false,
    discoverCatalog: async () => { events.push("discover"); },
    resolveProfile: async () => resolved,
    endpointReady: async () => { events.push("probe"); return options.endpointReady === true; },
    revealOwnedTerminal: () => { events.push("reveal"); return options.owned === true; },
    selectModel: async () => options.model ?? { outcome: "selected", modelPath: "D:\\dev\\models\\one.gguf" },
    launchTerminal: async () => {
      events.push("launch");
      if (options.launchError) throw options.launchError;
      return { created: true, handle: { terminal: "spawned" } };
    },
    waitForReady: async () => {
      events.push("wait");
      return { ready: options.ready !== false, cancelled: options.cancelled === true };
    },
    ensureEngine: async () => {
      events.push("ensure");
      return options.ensureOk === false ? { ok: false, code: "DAEMON_SPAWN_FAILED" } : { ok: true };
    },
    refreshCapabilities: async () => { events.push("capabilities"); return options.refreshOk !== false; },
    markExternal: (platform, isExternal) => { external.push([platform, isExternal]); },
    runtimeActivity: (platform, state) => { activities.push([platform, state]); },
    syncFleet: () => { events.push("syncFleet"); },
    completeRefresh: async () => { events.push("completeRefresh"); },
    info: (message) => { infos.push(message); },
    warn: (message) => { warns.push(message); },
    log: () => undefined,
  };
  return { ports, events, infos, warns, external, activities };
}

test("state (a): owned terminal + ready endpoint reveals the terminal and says the managed runtime is running", async () => {
  const harness = seamHarness({ endpointReady: true, owned: true });
  assert.equal(await runStartLocalRuntime(harness.ports, startText), true);
  assert.deepEqual(harness.infos, [startText.ownedRunning("Ollama")]);
  assert.deepEqual(harness.warns, []);
  assert.ok(harness.events.includes("reveal"), "the owned terminal is revealed");
  assert.ok(!harness.events.includes("launch"), "no second terminal is launched");
  assert.deepEqual(harness.external, [["ollama", false]], "an owned runtime clears any external mark");
  assert.deepEqual(harness.activities, [["ollama", "owned"]], "Chat sees the same owned state immediately");
  // Emissions: pre-decision, post-decision, post-ensure, then the completion refresh (startDaemon pattern).
  assert.equal(harness.events.filter((event) => event === "syncFleet").length, 3);
  assert.equal(harness.events.filter((event) => event === "completeRefresh").length, 1);
});

test("state (b): ready but unowned endpoint gets truthful external wording, never 'already running'", async () => {
  const harness = seamHarness({ endpointReady: true, owned: false });
  assert.equal(await runStartLocalRuntime(harness.ports, startText), true);
  assert.equal(harness.infos.length, 1);
  const message = harness.infos[0];
  assert.equal(message, startText.externalEndpoint("Ollama", "http://127.0.0.1:11434/v1"));
  assert.doesNotMatch(message, /already running/i, "state (b) never claims the runtime is already running");
  assert.doesNotMatch(message, /is running/i, "state (b) reserves running wording for owned terminals");
  assert.match(message, /does not manage or stop/);
  assert.match(message, /127\.0\.0\.1:11434/, "the reachable external endpoint is named");
  assert.deepEqual(harness.external, [["ollama", true]], "the external observation is recorded for the Fleet row");
  assert.deepEqual(harness.activities, [["ollama", "external"]], "Chat distinguishes an external endpoint");
  assert.ok(!harness.events.includes("launch"));
  assert.equal(harness.events.filter((event) => event === "syncFleet").length, 3);
  assert.equal(harness.events.filter((event) => event === "completeRefresh").length, 1);
});

test("state (c): a cold endpoint launches the visible terminal with Stop exposed immediately after spawn", async () => {
  const harness = seamHarness({ endpointReady: false, ready: true });
  assert.equal(await runStartLocalRuntime(harness.ports, startText), true);
  assert.deepEqual(harness.warns, []);
  // Full emission trace: pre-decision, post-spawn (Stop appears BEFORE the readiness wait), post-readiness,
  // post-ensure, and the awaited completion refresh — never a poll tick.
  assert.deepEqual(harness.events, [
    "discover", "syncFleet", "probe", "launch", "syncFleet", "wait", "syncFleet", "ensure", "syncFleet", "capabilities", "completeRefresh",
  ]);
  assert.ok(harness.events.indexOf("syncFleet", harness.events.indexOf("launch")) < harness.events.indexOf("wait"), "the spawn emission precedes the readiness wait");
  assert.deepEqual(harness.external, [["ollama", false]], "a cold launch clears any stale external mark");
  assert.deepEqual(harness.activities, [["ollama", "starting"], ["ollama", "owned"]]);
});

test("a terminal that dies during the readiness wait re-syncs instead of keeping running/Stop", async () => {
  const harness = seamHarness({ endpointReady: false, ready: false });
  assert.equal(await runStartLocalRuntime(harness.ports, startText), false);
  assert.deepEqual(harness.warns, [startText.notReady("Ollama")]);
  // The failure branch emits its own re-sync (third syncFleet) and never reaches the completion refresh.
  assert.deepEqual(harness.events, ["discover", "syncFleet", "probe", "launch", "syncFleet", "wait", "syncFleet"]);
  assert.deepEqual(harness.activities, [["ollama", "starting"], ["ollama", "failed"]]);
  assert.ok(!harness.events.includes("completeRefresh"));
});

test("a user-cancelled readiness wait keeps the terminal, informs, and still re-syncs", async () => {
  const harness = seamHarness({ endpointReady: false, ready: false, cancelled: true });
  assert.equal(await runStartLocalRuntime(harness.ports, startText), false);
  assert.deepEqual(harness.infos, [startText.waitCancelled("Ollama")]);
  assert.deepEqual(harness.warns, []);
  assert.equal(harness.events.filter((event) => event === "syncFleet").length, 3);
  assert.deepEqual(harness.activities, [["ollama", "starting"], ["ollama", "cancelled"]]);
});

test("state (d): conflicts surface distinct conflict wording, other launch failures stay generic", async () => {
  const conflict = new LocalRuntimeConflictError("Loopback endpoint 127.0.0.1:11434 is already in use by a process not owned by the exact selected Kaizen terminal. The selected fork/version cannot be proven; stop the existing server first.", "port");
  const conflicted = seamHarness({ endpointReady: false, launchError: conflict });
  assert.equal(await runStartLocalRuntime(conflicted.ports, startText), false);
  assert.deepEqual(conflicted.warns, [startText.conflict(conflict.message)]);
  assert.doesNotMatch(conflicted.warns[0], /^Local runtime launch failed/, "conflict wording is distinct from a generic launch failure");
  assert.deepEqual(conflicted.events, ["discover", "syncFleet", "probe", "launch", "syncFleet"], "the catch re-syncs the tree");
  assert.deepEqual(conflicted.activities, [["ollama", "starting"], ["ollama", "failed"]]);

  const generic = seamHarness({ endpointReady: false, launchError: new Error("spawn EACCES") });
  assert.equal(await runStartLocalRuntime(generic.ports, startText), false);
  assert.deepEqual(generic.warns, [startText.launchFailed("spawn EACCES")]);
});

test("engine-ensure failure surfaces its wording, still completes the refresh, and keeps the runtime result", async () => {
  const harness = seamHarness({ endpointReady: false, ready: true, ensureOk: false });
  assert.equal(await runStartLocalRuntime(harness.ports, startText), true);
  assert.deepEqual(harness.warns, [startText.engineEnsureFailed("Ollama")]);
  assert.equal(harness.events.filter((event) => event === "completeRefresh").length, 1);
  // The ensure emission fires on the failure sub-path too.
  assert.ok(harness.events.indexOf("syncFleet", harness.events.indexOf("ensure")) > harness.events.indexOf("ensure"));
});

test("fix F2: a failed post-start capability refresh is surfaced truthfully, never silently swallowed", async () => {
  const harness = seamHarness({ endpointReady: true, owned: true, refreshOk: false });
  assert.equal(await runStartLocalRuntime(harness.ports, startText), true, "the runtime keeps running");
  assert.deepEqual(harness.warns, [startText.capabilityRefreshFailed("Ollama")]);
});

test("missing DEVROOT and missing profile fail closed through the text map with truthful guidance", async () => {
  const noDevroot = seamHarness({ devroot: false });
  assert.equal(await runStartLocalRuntime(noDevroot.ports, startText), false);
  assert.deepEqual(noDevroot.warns, [startText.devrootUnavailable]);
  assert.deepEqual(noDevroot.events, [], "nothing runs without DEVROOT");

  const noProfile = seamHarness({ profile: undefined });
  assert.equal(await runStartLocalRuntime(noProfile.ports, startText), false);
  assert.deepEqual(noProfile.infos, [startText.selectProfileFirst]);
  assert.deepEqual(noProfile.events, ["discover", "syncFleet"], "the pre-decision emission still fires");
});

test("llama.cpp cold start aborts silently on a cancelled model pick and labels its states correctly", async () => {
  const cancelled = seamHarness({ profile: profile("llama.cpp", "b1"), endpointReady: false, model: { outcome: "cancelled" } });
  assert.equal(await runStartLocalRuntime(cancelled.ports, startText), false);
  assert.deepEqual(cancelled.warns, []);
  assert.ok(!cancelled.events.includes("launch"));
  assert.equal(runtimePlatformLabel("llama.cpp"), "llama.cpp");
  assert.equal(runtimePlatformLabel("ollama"), "Ollama");
  const external = seamHarness({ profile: profile("llama.cpp", "b1"), endpointReady: true, owned: false });
  assert.equal(await runStartLocalRuntime(external.ports, startText), true);
  assert.equal(external.infos[0], startText.externalEndpoint("llama.cpp", "http://127.0.0.1:8080/v1"));
});
