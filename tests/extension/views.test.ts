/**
 * Fleet & Engines tree assertions (UIX-021): a running local runtime row exposes an inline Stop keyed on a
 * live runtime terminal, and a stopped-but-selected row exposes Start. views.ts depends on vscode, so the
 * compiled CommonJS module is loaded with an injected require that stubs vscode and delegates sibling
 * requires (./state, ./localRuntimeProfiles) to the real compiled modules.
 */
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import * as fs from "node:fs";
import * as path from "node:path";
import { test } from "node:test";
import * as vm from "node:vm";

import type { LocalRuntimeCatalog, LocalRuntimePlatform } from "../../extension/src/localRuntimeProfiles";
import type { RuntimeRunState } from "../../extension/src/state";

// run-tests.mjs pins cwd to extension/, so production compiled modules resolve from there (like chatAssets).
const OUT = path.resolve(process.cwd(), "out", "src");

/** Minimal vscode surface the tree renderer touches; TreeItem records label/state and mutable properties. */
class FakeTreeItem {
  description?: string;
  contextValue?: string;
  iconPath?: unknown;
  tooltip?: string;
  id?: string;
  command?: unknown;
  constructor(readonly label: string, readonly collapsibleState: number) {}
}
const fakeVscode = {
  TreeItem: FakeTreeItem,
  ThemeIcon: class { constructor(readonly id: string) {} },
  TreeItemCollapsibleState: { None: 0, Collapsed: 1, Expanded: 2 },
  EventEmitter: class { readonly event = (): void => undefined; fire(): void {} },
};

/** Load the compiled views.js with vscode stubbed and sibling requires delegated to the real out modules. */
function loadViews(): { FleetProvider: new (store: unknown) => { getChildren(parent?: unknown): FakeTreeItem[] } } {
  const file = path.join(OUT, "views.js");
  const source = fs.readFileSync(file, "utf8");
  const realRequire = createRequire(file);
  const shimRequire = (specifier: string): unknown => (specifier === "vscode" ? fakeVscode : realRequire(specifier));
  const module = { exports: {} as Record<string, unknown> };
  const wrapper = vm.compileFunction(source, ["require", "module", "exports", "__dirname", "__filename"], { filename: file });
  wrapper(shimRequire, module, module.exports, OUT, file);
  return module.exports as { FleetProvider: new (store: unknown) => { getChildren(parent?: unknown): FakeTreeItem[] } };
}

function profile(platform: LocalRuntimePlatform): Record<string, unknown> {
  return {
    schemaVersion: 1, platform, runtime: platform, selectionId: `fork@v1+win`, fork: "fork/name",
    sourceRepository: "https://example.test/fork", version: "v1", tag: "v1", variant: "win",
    runtimeDirectory: "D:\\dev\\runtime", executable: "D:\\dev\\runtime\\bin.exe", sha256: "0".repeat(64),
    protocol: platform === "ollama" ? "ollama-http" : "openai-compatible-http",
    baseUrl: platform === "ollama" ? "http://127.0.0.1:11434/v1" : "http://127.0.0.1:8080/v1",
    installedAt: "2026-07-20T00:00:00Z", manifestPath: "D:\\dev\\runtime\\manifest.json",
  };
}

function store(overrides: Partial<{ catalog: LocalRuntimeCatalog; running: Partial<Record<LocalRuntimePlatform, RuntimeRunState>> }> = {}): unknown {
  const active = profile("ollama");
  const catalog = overrides.catalog ?? ({ profiles: [active], active: { ollama: active }, issues: [] } as unknown as LocalRuntimeCatalog);
  return {
    status: null, digest: null, timelines: new Map(), bindings: { sessions: [], observed: [] }, newEvents: new Map(),
    runtimeCatalog: catalog, runtimeRunning: overrides.running ?? {},
  };
}

const platformRow = (rows: FakeTreeItem[], platform: LocalRuntimePlatform): FakeTreeItem | undefined =>
  rows.find((row) => row.id === `local-runtime:${platform}`);

test("a stopped Fleet daemon reports daemon off and retains the inline Start action", () => {
  const { FleetProvider } = loadViews();
  const provider = new FleetProvider(store());
  const rows = provider.getChildren({ id: "daemon" });
  assert.equal(rows[0]?.label, "daemon off");
  assert.equal(rows[0]?.contextValue, "daemon-down");
  assert.equal((rows[0]?.command as { command?: string } | undefined)?.command, "kaizen.startDaemon");
});

test("UIX-021: an owned running runtime row is marked running and carries the inline Stop context value", () => {
  const { FleetProvider } = loadViews();
  const provider = new FleetProvider(store({ running: { ollama: "owned" } }));
  const roots = provider.getChildren({ id: "local-runtimes" });
  const ollama = platformRow(roots, "ollama");
  assert.ok(ollama, "the ollama platform row renders");
  assert.equal(ollama!.contextValue, "local-runtime-running", "running rows key the inline Stop menu");
  assert.match(ollama!.description ?? "", /running/);
  assert.equal((ollama!.iconPath as { id?: string } | undefined)?.id, "debug-stop");
});

test("UIX-021: a stopped selected runtime row keeps the selected context value, never the running one", () => {
  const { FleetProvider } = loadViews();
  const provider = new FleetProvider(store({ running: { ollama: false } }));
  const roots = provider.getChildren({ id: "local-runtimes" });
  const ollama = platformRow(roots, "ollama");
  assert.equal(ollama!.contextValue, "local-runtime-selected");
  assert.doesNotMatch(ollama!.description ?? "", /running/);
});

test("UIX-021: expanded rows expose Stop only when owned-running and Start only when stopped", () => {
  const { FleetProvider } = loadViews();
  const running = new FleetProvider(store({ running: { ollama: "owned" } }));
  const runningRows = running.getChildren({ id: "local-runtime:ollama" });
  const stopRow = runningRows.find((row) => row.id === "local-runtime:ollama:stop");
  const startWhenRunning = runningRows.find((row) => row.id === "local-runtime:ollama:start");
  assert.ok(stopRow, "a running runtime exposes an inline Stop row");
  assert.equal((stopRow!.command as { command?: string } | undefined)?.command, "kaizen.stopLocalRuntime");
  assert.deepEqual((stopRow!.command as { arguments?: unknown[] }).arguments, ["ollama"]);
  assert.equal(stopRow!.contextValue, "local-runtime-stop");
  assert.equal(startWhenRunning, undefined, "a running runtime does not also offer Start");

  const stopped = new FleetProvider(store({ running: { ollama: false } }));
  const stoppedRows = stopped.getChildren({ id: "local-runtime:ollama" });
  const startRow = stoppedRows.find((row) => row.id === "local-runtime:ollama:start");
  const stopWhenStopped = stoppedRows.find((row) => row.id === "local-runtime:ollama:stop");
  assert.ok(startRow, "a stopped selected runtime exposes Start");
  assert.equal((startRow!.command as { command?: string } | undefined)?.command, "kaizen.startLocalRuntime");
  assert.equal(stopWhenStopped, undefined, "a stopped runtime does not offer Stop");
});

test("fix F2: an external endpoint row is distinct from stopped and owned-running, and offers no Stop", () => {
  const { FleetProvider } = loadViews();
  const provider = new FleetProvider(store({ running: { ollama: "external" } }));
  const roots = provider.getChildren({ id: "local-runtimes" });
  const externalRow = platformRow(roots, "ollama");
  assert.ok(externalRow, "the ollama platform row renders");
  assert.equal(externalRow!.contextValue, "local-runtime-external", "external rows carry their own context, never running or selected");
  assert.doesNotMatch(externalRow!.description ?? "", /running/i, "an external endpoint is never described as running");
  assert.match(externalRow!.description ?? "", /does not manage/, "the external row states Agent Kaizen does not manage the endpoint");
  const stoppedRoots = new FleetProvider(store({ running: { ollama: false } })).getChildren({ id: "local-runtimes" });
  const stoppedRow = platformRow(stoppedRoots, "ollama")!;
  assert.notEqual(externalRow!.contextValue, stoppedRow.contextValue, "external and stopped rows are visibly distinct states");
  assert.notEqual(externalRow!.description, stoppedRow.description);
  // Stop is keyed to owned only: the external platform's expanded rows never offer a Stop action.
  const expanded = provider.getChildren({ id: "local-runtime:ollama" });
  assert.equal(expanded.find((row) => row.id === "local-runtime:ollama:stop"), undefined, "no Stop for an endpoint Agent Kaizen does not own");
  assert.ok(expanded.find((row) => row.id === "local-runtime:ollama:start"), "the explicit Start action remains available");
});

/**
 * Task 3.8 — ARC-055 requires the vector funnel's status to be visible in Fleet & Engines, and
 * ARC-063 forbids a status read from starting or prolonging one. Both hold only if the row renders a
 * fact the engine already computed: the `derived_vectors` block of the partitioned integrity report,
 * which arrives on the daemon status payload the poll loop reads. The provider is a renderer; it
 * performs no read of its own.
 */
function statusStore(derived?: Record<string, unknown>, integrity: Record<string, unknown> = {}): unknown {
  const base = store() as Record<string, unknown>;
  return {
    ...base,
    status: {
      status: "OK", pid: 1, transport: "unix", owner: "extension-silent", node_id: null, engines: [],
      integrity: { mode: "startup-safe", checked_at: "2026-07-31T00:00:00Z", evaluated: true, ...integrity, domains: derived ? { derived_vectors: derived } : {} },
    },
  };
}

const VECTOR_ROOT = "vector-data";

test("ARC-055: Fleet & Engines carries a vector-data root fed from the daemon status payload", () => {
  const { FleetProvider } = loadViews();
  const roots = new FleetProvider(statusStore({
    domain: "derived_vectors", state: "not_evaluated", evaluated: false, evaluated_at: null,
    ready: null, retryable: true, checks: 0, violations: 0, failures: [],
  })).getChildren();
  const vector = roots.find((row) => row.id === VECTOR_ROOT);
  assert.ok(vector, "the vector-data root renders alongside Daemon, Engines, Local runtimes and Fleet");
});

test("ARC-063: an unread vector plane renders as not evaluated and claims neither clean nor degraded", () => {
  const { FleetProvider } = loadViews();
  const provider = new FleetProvider(statusStore({
    domain: "derived_vectors", state: "not_evaluated", evaluated: false, evaluated_at: null,
    ready: null, retryable: true, checks: 0, violations: 0, failures: [],
  }));
  const rows = provider.getChildren({ id: VECTOR_ROOT });
  const text = `${rows[0]?.label ?? ""} ${rows[0]?.description ?? ""} ${rows[0]?.tooltip ?? ""}`;
  assert.match(text, /not evaluated/i, "the row states that nothing was read");
  assert.doesNotMatch(text, /\bdegraded\b/i, "an unread plane is never described as degraded");
  assert.doesNotMatch(rows[0]?.label ?? "", /\bhealthy\b|\bready\b/i, "nor as clean");
});

test("a stopped daemon leaves the vector row unevaluated rather than inventing a verdict", () => {
  const { FleetProvider } = loadViews();
  const rows = new FleetProvider(store()).getChildren({ id: VECTOR_ROOT });
  assert.ok(rows.length > 0, "the row still renders when no daemon answers");
  assert.match(`${rows[0]?.label} ${rows[0]?.description ?? ""}`, /not evaluated/i);
});

test("a scanned and violating shard renders as degraded and names its failing checks", () => {
  const { FleetProvider } = loadViews();
  const provider = new FleetProvider(statusStore({
    domain: "derived_vectors", state: "degraded", evaluated: true, evaluated_at: "2026-07-31T00:00:03Z",
    ready: false, retryable: false, checks: 7, violations: 3,
    failures: [{ invariant: "code_vector_native_shape", violations: 3 }],
  }, { mode: "operator-full" }));
  const rows = provider.getChildren({ id: VECTOR_ROOT });
  const joined = rows.map((row) => `${row.label} ${row.description ?? ""} ${row.tooltip ?? ""}`).join("\n");
  assert.match(joined, /degraded/i);
  assert.match(joined, /code_vector_native_shape/, "the failing check is named, not just counted");
  assert.match(joined, /2026-07-31T00:00:03Z/, "the verdict carries the time it was reached");
});
