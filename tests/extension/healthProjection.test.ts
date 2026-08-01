/**
 * Task 1.10 proof set (CLAUDE F-06, CODEX E-01/E-02).
 *
 * The memo's Stage-1 obligation is exact: "N-panel polling producing exactly one read sequence and zero
 * subprocesses on unchanged state". Each Q11/Q12 reader invocation is one `execFile` of `kaizen.py`
 * (kaizenCli.ts `kaizenCommand`), so a counted reader call IS a counted subprocess here.
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import {
  WorkspaceHealthProjection,
  environmentFingerprint,
  healthInputFingerprint,
} from "../../extension/src/healthProjection";
import { controllerSource, extensionSource, read } from "./chatAssetsHelpers";
import { harness, settleUntil } from "./chatPanelManagerHelpers";
import type { ControllerEnvironment } from "../../extension/src/conversationController";
import type { CodeAuditStatusView, VectorDataWarningView } from "../../extension/src/webviewProtocol";

const ROOT = "/workspace";

function warning(code: VectorDataWarningView["code"] = "vector-coverage-incomplete", checkedAt = "2026-07-30T00:00:00Z"): VectorDataWarningView {
  return { code, state: "warning", scope: "repository", checkedAt };
}

function auditStatus(checkedAt = "2026-07-30T00:00:00Z"): CodeAuditStatusView {
  return { available: true, rows: [], checkedAt };
}

/** Deterministic clock and timer plane; nothing here schedules a real timeout. */
class Clock {
  time = 0;
  private sequence = 0;
  readonly pending = new Map<number, { run: () => void; dueAt: number }>();

  readonly now = (): number => this.time;
  readonly setTimer = (run: () => void, delayMs: number): unknown => {
    const handle = ++this.sequence;
    this.pending.set(handle, { run, dueAt: this.time + delayMs });
    return handle;
  };
  readonly clearTimer = (handle: unknown): void => { this.pending.delete(handle as number); };

  /** Fire every timer whose deadline the advanced clock has reached. */
  advance(ms: number): void {
    this.time += ms;
    for (const [handle, entry] of [...this.pending]) {
      if (entry.dueAt <= this.time) {
        this.pending.delete(handle);
        entry.run();
      }
    }
  }
}

interface Readers {
  vectorCalls: number;
  auditCalls: number;
  readVectorDataWarnings: (workspaceRoot: string) => Promise<VectorDataWarningView[]>;
  readCodeAuditStatus: (workspaceRoot: string) => Promise<CodeAuditStatusView>;
}

function readers(options: { vector?: () => Promise<VectorDataWarningView[]>; audit?: () => Promise<CodeAuditStatusView> } = {}): Readers {
  const state: Readers = {
    vectorCalls: 0,
    auditCalls: 0,
    readVectorDataWarnings: async () => {
      state.vectorCalls += 1;
      return options.vector ? options.vector() : [warning()];
    },
    readCodeAuditStatus: async () => {
      state.auditCalls += 1;
      return options.audit ? options.audit() : auditStatus();
    },
  };
  return state;
}

function projection(clock: Clock, reads: Readers, overrides: Record<string, unknown> = {}): WorkspaceHealthProjection {
  return new WorkspaceHealthProjection({
    workspaceRoot: ROOT,
    readVectorDataWarnings: reads.readVectorDataWarnings,
    readCodeAuditStatus: reads.readCodeAuditStatus,
    now: clock.now,
    setTimer: clock.setTimer,
    clearTimer: clock.clearTimer,
    ...overrides,
  });
}

/** Drain the microtask queue so a fire-and-forget read settles. */
async function settle(): Promise<void> {
  for (let index = 0; index < 50; index += 1) await Promise.resolve();
}

test("N attached consumers share exactly one read sequence and one broadcast", async () => {
  const clock = new Clock();
  const reads = readers();
  const health = projection(clock, reads);
  const views: number[] = [0, 0, 0, 0, 0];
  const detaches = views.map((_, index) => health.attach(() => { views[index] += 1; }));
  await settle();

  assert.equal(reads.vectorCalls, 1, "five consumers must not spawn five Q12 reads");
  assert.equal(reads.auditCalls, 1, "five consumers must not spawn five Q11 reads");
  for (const count of views) assert.ok(count >= 1, "every consumer renders the shared projection");
  assert.deepEqual(health.snapshot().vectorDataWarnings, [warning()]);

  for (const detach of detaches) detach.dispose();
  health.dispose();
});

test("an unchanged input fingerprint performs no subprocess and no broadcast", async () => {
  const clock = new Clock();
  const reads = readers();
  // The fallback tick has its own test; keep it out of this window so the claim under test is isolated.
  const health = projection(clock, reads, { fallbackIntervalMs: 600_000 });
  let broadcasts = 0;
  const detach = health.attach(() => { broadcasts += 1; });
  await settle();
  const fingerprint = healthInputFingerprint({ root: { available: true, source: "seeded" }, connection: { state: "connected", changedAt: 0 } });
  health.observe(fingerprint);
  await settle();
  const baselineVector = reads.vectorCalls;
  const baselineAudit = reads.auditCalls;
  const baselineBroadcasts = broadcasts;

  // Twelve five-second poll ticks over the same connection/runtime state.
  for (let tick = 1; tick <= 12; tick += 1) {
    health.observe(healthInputFingerprint({ root: { available: true, source: "seeded" }, connection: { state: "connected", changedAt: tick } }));
    clock.advance(5_000);
    await settle();
  }

  assert.equal(reads.vectorCalls, baselineVector, "unchanged state must spawn no further Q12 subprocess");
  assert.equal(reads.auditCalls, baselineAudit, "unchanged state must spawn no further Q11 subprocess");
  assert.equal(broadcasts, baselineBroadcasts, "unchanged state must produce no further broadcast");

  detach.dispose();
  health.dispose();
});

test("a changed input fingerprint reads once and concurrent requests join one flight", async () => {
  const clock = new Clock();
  let release: (() => void) | undefined;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  const reads = readers({ vector: async () => { await gate; return [warning()]; } });
  const health = projection(clock, reads);
  const detach = health.attach(() => undefined);

  health.observe("a");
  health.observe("b");
  health.observe("c");
  await settle();
  assert.equal(reads.vectorCalls, 1, "three overlapping fingerprint changes must join one in-flight read");

  release?.();
  await settle();
  health.observe("d");
  await settle();
  assert.equal(reads.vectorCalls, 2, "a fingerprint change after the flight completes reads again");

  detach.dispose();
  health.dispose();
});

test("the fallback timer runs only while a consumer is attached and stops at the last detach", async () => {
  const clock = new Clock();
  const reads = readers();
  const health = projection(clock, reads, { fallbackIntervalMs: 60_000 });

  clock.advance(600_000);
  await settle();
  assert.equal(reads.vectorCalls, 0, "no consumer means no read at all");

  const detach = health.attach(() => undefined);
  await settle();
  assert.equal(reads.vectorCalls, 1);

  clock.advance(60_000);
  await settle();
  assert.equal(reads.vectorCalls, 2, "the fallback tick refreshes an attached surface");

  detach.dispose();
  clock.advance(600_000);
  await settle();
  assert.equal(reads.vectorCalls, 2, "the last detach cancels the fallback timer");
  assert.equal(clock.pending.size, 0, "no timer survives the last detach");

  health.dispose();
});

test("a failed read backs off and does not respawn on the next fallback tick", async () => {
  const clock = new Clock();
  const reads = readers({ vector: async () => { throw new Error("kaizen.py Q12 failed"); } });
  const health = projection(clock, reads, { fallbackIntervalMs: 10_000, backoffMs: [45_000] });
  const detach = health.attach(() => undefined);
  await settle();
  assert.equal(reads.vectorCalls, 1);

  clock.advance(10_000);
  await settle();
  assert.equal(reads.vectorCalls, 1, "the backoff window suppresses the next fallback read");
  health.observe("changed-during-backoff");
  await settle();
  assert.equal(reads.vectorCalls, 1, "the backoff window bounds event-driven reads too");

  clock.advance(40_000);
  await settle();
  assert.equal(reads.vectorCalls, 2, "the read resumes once the backoff window elapses");
  assert.deepEqual(
    health.snapshot().vectorDataWarnings.map((value) => value.code),
    ["vector-status-unavailable"],
    "a failed read is surfaced, never silently dropped",
  );

  detach.dispose();
  health.dispose();
});

test("an in-flight read is cancelled by disposal and never reaches a consumer", async () => {
  const clock = new Clock();
  let release: (() => void) | undefined;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  const reads = readers({ vector: async () => { await gate; return [warning("vector-build-interrupted")]; } });
  const health = projection(clock, reads);
  const seen: VectorDataWarningView[][] = [];
  health.attach((view) => { seen.push([...view.vectorDataWarnings]); });
  await settle();

  health.dispose();
  release?.();
  await settle();

  assert.ok(
    !seen.some((view) => view.some((value) => value.code === "vector-build-interrupted")),
    "a result that lands after disposal must not be published",
  );
  assert.equal(clock.pending.size, 0, "disposal leaves no timer running");
});

/**
 * The two tests below bind `detach()`'s cancellation (healthProjection.ts, "F-06: the fallback timer and
 * any in-flight read exist only for attached consumers").
 *
 * Disposal is the easy half and already has its test above. The last DETACH is the load-bearing half:
 * the projection outlives the panel that opened it, so a closed panel must not leave an `execFile` of
 * `kaizen.py` still owed a landing, nor a fallback tick still on the clock. Detaching cannot be observed
 * through the detached listener — `detach()` removes it from the set before it cancels anything, so it
 * is unreachable by construction — and the fallback timer cannot be observed by advancing the clock,
 * because a fired timer removes itself and then declines to reschedule for zero listeners. Both are
 * therefore measured where the cancellation is actually visible: the shared projection, the pending-timer
 * set read at the instant of detach, and the read the NEXT consumer gets.
 */
test("the last detach cancels the in-flight read, which performs no further work on the shared projection", async () => {
  const clock = new Clock();
  let release: (() => void) | undefined;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  const reads = readers({ vector: async () => { await gate; return [warning("vector-build-interrupted")]; } });
  const health = projection(clock, reads);
  const seen: VectorDataWarningView[][] = [];
  const detach = health.attach((view) => seen.push([...view.vectorDataWarnings]));
  await settle();
  assert.equal(reads.vectorCalls, 1, "the one attached consumer starts the shared read");
  const deliveredBeforeDetach = seen.length;

  // The last panel closes while the read is still out. Read the timer plane at this instant: advancing
  // the clock first would consume the very timer whose survival is the thing under test.
  detach.dispose();
  const timersLeftBehind = clock.pending.size;
  release?.();
  await settle();

  assert.deepEqual(
    health.snapshot().vectorDataWarnings,
    [],
    "a read abandoned at the last detach must not land on the shared projection",
  );
  assert.equal(seen.length, deliveredBeforeDetach, "no result is delivered to a detached consumer");
  assert.equal(timersLeftBehind, 0, "the last detach must leave no fallback tick owed to a closed panel");

  health.dispose();
});

test("a consumer attaching after the last detach starts a fresh read instead of adopting the abandoned one", async () => {
  const clock = new Clock();
  let release: (() => void) | undefined;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  let flights = 0;
  const reads = readers({
    vector: async () => {
      flights += 1;
      if (flights === 1) { await gate; return [warning("vector-build-interrupted")]; }
      return [warning()];
    },
  });
  const health = projection(clock, reads);
  const detach = health.attach(() => undefined);
  await settle();
  assert.equal(reads.vectorCalls, 1, "the first consumer starts the shared read");

  // Close the only panel, then reopen one before the abandoned read has landed.
  detach.dispose();
  const reopened: VectorDataWarningView[][] = [];
  const second = health.attach((view) => reopened.push([...view.vectorDataWarnings]));
  await settle();

  assert.equal(reads.vectorCalls, 2, "the new consumer must get a read of its own, not a cancelled flight");
  release?.();
  await settle();
  assert.ok(
    !reopened.some((view) => view.some((row) => row.code === "vector-build-interrupted")),
    "the abandoned read's result must reach no consumer, including one that attached after it",
  );
  assert.deepEqual(
    health.snapshot().vectorDataWarnings.map((row) => row.code),
    ["vector-coverage-incomplete"],
    "the fresh read, not the abandoned one, is what the reopened panel renders",
  );

  second.dispose();
  health.dispose();
});

test("an ingested status publishes without spawning a second process", async () => {
  const clock = new Clock();
  const reads = readers();
  const health = projection(clock, reads);
  const seen: Array<CodeAuditStatusView | undefined> = [];
  const detach = health.attach((view) => { seen.push(view.codeAuditStatus); });
  await settle();
  const baseline = reads.auditCalls;

  health.ingestCodeAuditStatus(auditStatus("2026-07-30T09:00:00Z"));

  assert.equal(reads.auditCalls, baseline, "an already-read status must not trigger another Q11 subprocess");
  assert.equal(seen.at(-1)?.checkedAt, "2026-07-30T09:00:00Z", "the ingested status reaches every consumer");

  detach.dispose();
  health.dispose();
});

test("the health fingerprint tracks connection and runtime state and ignores transport noise", () => {
  const base: ControllerEnvironment = {
    root: { available: true, source: "seeded" },
    connection: { state: "connected", changedAt: 1 },
    localRuntimeStates: { ollama: "owned" },
  };
  assert.equal(
    healthInputFingerprint(base),
    healthInputFingerprint({ ...base, connection: { state: "connected", changedAt: 999, detail: "noise" }, engineStoppable: true }),
    "a moved timestamp or transport detail is not a health input",
  );
  assert.notEqual(
    healthInputFingerprint(base),
    healthInputFingerprint({ ...base, connection: { state: "stopped", changedAt: 1 } }),
    "a connection state change is a health input",
  );
  assert.notEqual(
    healthInputFingerprint(base),
    healthInputFingerprint({ ...base, localRuntimeStates: { ollama: "stopped" } }),
    "a runtime state change is a health input",
  );
});

test("the environment fingerprint changes on semantic state and not on repeated identical publishes", () => {
  const base: ControllerEnvironment = {
    root: { available: true, source: "seeded" },
    connection: { state: "connected", changedAt: 1 },
    engineStoppable: true,
    localRuntimeActivity: { platform: "ollama", state: "owned", changedAt: 10 },
    localRuntimeStates: { ollama: "owned" },
  };
  assert.equal(
    environmentFingerprint(base),
    environmentFingerprint({ ...base, connection: { state: "connected", changedAt: 5 }, localRuntimeActivity: { platform: "ollama", state: "owned", changedAt: 77 } }),
    "a re-published identical environment must compare equal",
  );
  assert.notEqual(environmentFingerprint(base), environmentFingerprint({ ...base, engineStoppable: false }));
  assert.notEqual(
    environmentFingerprint(base),
    environmentFingerprint({ ...base, connection: { state: "connected", changedAt: 1, detail: "reconnecting" } }),
    "a changed transport detail is user-visible and must publish",
  );
});

test("five open chat panels poll without spawning a per-panel health read", async () => {
  const clock = new Clock();
  const reads = readers();
  const health = projection(clock, reads, { fallbackIntervalMs: 100_000 });
  const h = harness({ health });
  await h.manager.initialize();
  for (let index = 0; index < 5; index += 1) await h.manager.newConversation();
  await settle();
  assert.equal(h.controllers.length, 5);
  assert.equal(reads.vectorCalls, 1, "opening five chats must not spawn five Q12 subprocesses");
  assert.equal(reads.auditCalls, 1, "opening five chats must not spawn five Q11 subprocesses");
  for (const controller of h.controllers) assert.ok(controller.healthViews.length >= 1, "every chat renders the shared projection");

  const environment: ControllerEnvironment = {
    root: { available: true, source: "seeded" },
    connection: { state: "connected", changedAt: 0 },
    localRuntimeStates: { ollama: "owned" },
  };
  h.manager.setEnvironment(environment);
  await settle();
  const baselineVector = reads.vectorCalls;
  const baselineAudit = reads.auditCalls;
  const beforePolls = h.controllers.map((controller) => controller.healthViews.length);

  // The activation coordinator's five-second poll, twelve times, over unchanged connection/runtime state.
  for (let tick = 1; tick <= 12; tick += 1) {
    h.manager.setEnvironment({ ...environment, connection: { state: "connected", changedAt: tick } });
    clock.advance(5_000);
    await settle();
  }
  assert.equal(reads.vectorCalls, baselineVector, "twelve unchanged polls must spawn no further Q12 subprocess");
  assert.equal(reads.auditCalls, baselineAudit, "twelve unchanged polls must spawn no further Q11 subprocess");
  assert.deepEqual(
    h.controllers.map((controller) => controller.healthViews.length),
    beforePolls,
    "twelve unchanged polls must produce no further health broadcast",
  );

  // CODEX E-02: the bounded fallback must not scale with panel count.
  clock.advance(60_000);
  await settle();
  assert.equal(reads.vectorCalls, baselineVector + 1, "one fallback tick reads once for five panels, not five times");

  h.manager.dispose();
  await settleUntil(() => h.controllers.every((controller) => controller.disposed));
  const afterClose = reads.vectorCalls;
  clock.advance(600_000);
  await settle();
  assert.equal(reads.vectorCalls, afterClose, "closing every panel cancels the shared fallback timer");
  assert.equal(clock.pending.size, 0, "no health timer survives the last panel close");
  health.dispose();
});

test("no conversation controller holds a Q11/Q12 reader or reads on setEnvironment", () => {
  const controller = controllerSource();
  assert.doesNotMatch(controller, /vectorDataWarningReader|codeAuditStatusReader/, "a controller must not own a status reader");
  assert.doesNotMatch(controller, /refreshVectorDataWarnings|refreshCodeAuditStatus/, "a controller must not drive its own status read");
  assert.match(
    controller,
    /setEnvironment\(environment: ControllerEnvironment\): void \{[\s\S]*?this\.broadcast\(\);[\s\S]*?\n  \}/,
    "setEnvironment must end at the broadcast, with no health read behind it",
  );
  assert.match(controller, /setHealth\(view: WorkspaceHealthView\): void \{/, "the controller renders the shared projection instead");
  const manager = read("src", "chatPanelManager.ts");
  assert.doesNotMatch(manager, /refreshVectorDataWarnings|refreshCodeAuditStatus/, "the panel manager must not fan a status read across panels");
  const managerBase = read("src", "chat-panel-manager-base.ts");
  assert.match(managerBase, /this\.dependencies\.health\?\.attach\(\(view\) => controller\.setHealth\?\.\(view\)\)/, "each open panel attaches one consumer");
});

test("the activation coordinator publishes the environment only on semantic change", () => {
  const extension = extensionSource();
  assert.match(
    extension,
    /const publishEnvironment = \(\): void => \{[\s\S]*?environmentFingerprint\([\s\S]*?if \(fingerprint === publishedEnvironment\) return;[\s\S]*?updatePanelEnvironment\?\.\(/,
    "the republish gate must compare a semantic fingerprint before broadcasting",
  );
  assert.doesNotMatch(
    extension,
    /connection\.transition\(state, detail\);\s*updatePanelEnvironment\?\.\(environment\(\)\)/,
    "transitionConnection must not republish unconditionally",
  );
  assert.match(extension, /const transitionConnection = [\s\S]*?connection\.transition\(state, detail\);\s*publishEnvironment\(\)/);
  assert.match(extension, /function syncRuntimeRunning\(\): void \{[\s\S]*?publishEnvironment\(\);\s*\}/);
});

/**
 * Plan task 3.9 (ARC-067 / UIX-063): the Bell stays ONE surface with two authorities behind it.
 *
 * A fourth DOM group would open a competing channel, which UIX-063 forbids, so the schema conditions
 * merge into the array the notification centre already renders — ahead of the vector rows, because
 * the divergent one blocks every write while the vector plane's worst case degrades a search.
 */
function schemaCondition(
  code: VectorDataWarningView["code"] = "schema-unexpected-table",
  subject = "leftover_operator_table",
): VectorDataWarningView {
  return { code, state: code === "schema-shape-divergent" ? "blocked" : "warning", scope: "repository", subject, checkedAt: "2026-07-30T00:00:00Z" };
}

test("schema conditions and vector warnings reach the Bell as one merged, bounded list", async () => {
  const clock = new Clock();
  const reads = readers();
  let schemaCalls = 0;
  const health = projection(clock, reads, {
    readSchemaWarnings: async () => {
      schemaCalls += 1;
      return [schemaCondition("schema-shape-divergent", "goals.summary"), schemaCondition()];
    },
  });
  const views: VectorDataWarningView[][] = [];
  health.attach((view) => views.push([...view.vectorDataWarnings]));
  await settle();

  assert.equal(schemaCalls, 1, "the schema read is single-flight alongside the vector read");
  assert.equal(reads.vectorCalls, 1, "adding a second authority must not double the vector reads");
  const rendered = views[views.length - 1];
  assert.deepEqual(rendered.map((row) => row.code), [
    "schema-shape-divergent", "schema-unexpected-table", "vector-coverage-incomplete",
  ]);
  assert.equal(rendered[0].subject, "goals.summary");
  health.dispose();
});

test("a failing schema read backs off and contributes no placeholder row", async () => {
  const clock = new Clock();
  const reads = readers();
  // The ladder is a time window, not a skipped-tick counter — "a failed read backs off ..." above proves
  // that by asserting an exact call count across four elapsed intervals. So a suppressed tick is observable
  // only while the window outlasts the fallback interval, which is why that test pins both and this one must
  // too: under the defaults the first step is 10s beneath a 60s interval, and it expires 50s before the tick
  // that would have to observe it.
  const health = projection(clock, reads, {
    fallbackIntervalMs: 10_000,
    backoffMs: [45_000],
    readSchemaWarnings: async () => { throw new Error("K2 unreachable"); },
  });
  const views: VectorDataWarningView[][] = [];
  health.attach((view) => views.push([...view.vectorDataWarnings]));
  await settle();

  const rendered = views[views.length - 1];
  assert.deepEqual(rendered.map((row) => row.code), ["vector-coverage-incomplete"]);
  // The failure engaged the ladder, so the next fallback tick must not re-read immediately.
  const before = reads.vectorCalls;
  clock.advance(10_000);
  await settle();
  assert.equal(reads.vectorCalls, before, "a failed schema leg must engage the shared backoff");
  health.observe("changed-during-schema-backoff");
  await settle();
  assert.equal(reads.vectorCalls, before, "the shared window bounds the event-driven read too");

  // ARC-066 keeps a failed evaluation retryable: the window bounds the read, it does not end it.
  clock.advance(40_000);
  await settle();
  assert.equal(reads.vectorCalls, before + 1, "the shared read resumes once the window elapses");
  assert.deepEqual(
    views[views.length - 1].map((row) => row.code),
    ["vector-coverage-incomplete"],
    "a repeated schema failure still mints no placeholder row",
  );
  health.dispose();
});

/**
 * Task 3.8 — the derived-vector plane reaches the Bell through the SHARED projection, not a fourth
 * channel (UIX-063: "a new condition class MUST extend it rather than open a competing channel").
 *
 * It arrives by ingest rather than by a reader of its own for one reason: its authority is the
 * partitioned integrity report, and the only ARC-063-safe copy of that report in the extension is the
 * daemon status payload the poll loop already fetches. A reader would have to run K1, whose
 * operator-full scan may start a corpus funnel — on every poll tick.
 */
function statusWithPlane(block: Record<string, unknown> | undefined, checkedAt = "2026-07-31T00:00:04Z"): Record<string, unknown> {
  return {
    status: "OK",
    integrity: { mode: "operator-full", checked_at: checkedAt, evaluated: true, domains: block ? { derived_vectors: block } : {} },
  };
}

test("an evaluated non-ready vector plane contributes exactly one Bell row, ingested not re-read", async () => {
  const clock = new Clock();
  const reads = readers();
  const health = projection(clock, reads);
  const views: VectorDataWarningView[][] = [];
  health.attach((view) => views.push([...view.vectorDataWarnings]));
  await settle();
  const beforeVectorCalls = reads.vectorCalls;

  health.ingestVectorPlane(statusWithPlane({
    state: "degraded", evaluated: true, evaluated_at: "2026-07-31T00:00:04Z", ready: false,
    retryable: false, checks: 7, violations: 3,
    failures: [{ invariant: "code_vector_native_shape", violations: 3 }],
  }));
  await settle();

  const rendered = views[views.length - 1];
  assert.deepEqual(rendered.map((row) => row.code), ["vector-integrity-degraded", "vector-coverage-incomplete"]);
  assert.equal(rendered[0].subject, "code_vector_native_shape");
  assert.equal(reads.vectorCalls, beforeVectorCalls, "ingesting a status must spawn no Q12 subprocess");
  health.dispose();
});

test("UIX-064: an unread, absent, or clean vector plane adds no Bell row and clears a previous one", async () => {
  const clock = new Clock();
  const health = projection(clock, readers({ vector: async () => [] }));
  const views: VectorDataWarningView[][] = [];
  health.attach((view) => views.push([...view.vectorDataWarnings]));
  await settle();

  health.ingestVectorPlane(statusWithPlane({
    state: "degraded", evaluated: true, evaluated_at: "2026-07-31T00:00:04Z", ready: false,
    retryable: false, checks: 7, violations: 3, failures: [{ invariant: "code_vector_file_status", violations: 1 }],
  }));
  await settle();
  assert.deepEqual(views[views.length - 1].map((row) => row.code), ["vector-integrity-degraded"]);

  for (const block of [
    { state: "not_evaluated", evaluated: false, evaluated_at: null, ready: null, retryable: true, checks: 0, violations: 0, failures: [] },
    { state: "absent", evaluated: true, evaluated_at: "2026-07-31T00:00:05Z", ready: true, retryable: false, checks: 1, violations: 0, failures: [] },
    { state: "ready", evaluated: true, evaluated_at: "2026-07-31T00:00:05Z", ready: true, retryable: false, checks: 7, violations: 0, failures: [] },
  ]) {
    health.ingestVectorPlane(statusWithPlane(block));
    await settle();
    assert.deepEqual(views[views.length - 1], [], `${block.state} must not hold the badge lit`);
  }

  // A daemon that stopped answering is not evidence of a healthy plane, and not evidence of a sick one.
  health.ingestVectorPlane(null);
  await settle();
  assert.deepEqual(views[views.length - 1], []);
  health.dispose();
});

test("the ingested plane survives the next Q11/Q12 read rather than being overwritten by it", async () => {
  const clock = new Clock();
  const reads = readers();
  const health = projection(clock, reads);
  const views: VectorDataWarningView[][] = [];
  health.attach((view) => views.push([...view.vectorDataWarnings]));
  await settle();

  health.ingestVectorPlane(statusWithPlane({
    state: "degraded", evaluated: true, evaluated_at: "2026-07-31T00:00:04Z", ready: false,
    retryable: false, checks: 7, violations: 3, failures: [{ invariant: "code_vector_blank_absence", violations: 2 }],
  }));
  await settle();
  health.observe("changed-fingerprint");
  await settle();

  assert.equal(reads.vectorCalls, 2, "the fingerprint change really did drive a second read");
  assert.deepEqual(views[views.length - 1].map((row) => row.code), ["vector-integrity-degraded", "vector-coverage-incomplete"]);
  health.dispose();
});
