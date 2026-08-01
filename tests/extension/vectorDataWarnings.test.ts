/** Focused Bell warning normalization tests for BOTH readers, and the boundary between them. */

import assert from "node:assert/strict";
import { test } from "node:test";

import { normalizeSchemaWarnings } from "../../extension/src/schemaWarnings";
import { normalizeVectorDataWarnings } from "../../extension/src/vectorDataWarnings";
import { readVectorPlane, vectorPlaneWarnings } from "../../extension/src/vectorPlane";
import { read } from "./chatAssetsHelpers";

test("Q12 Bell warnings are validated, renamed, ordered, and capped", () => {
  const rows = Array.from({ length: 20 }, (_, index) => ({
    code: index === 0 ? "vector-capacity-insufficient" : "vector-coverage-incomplete",
    state: index === 0 ? "blocked" : "warning",
    scope: index === 0 ? "repository" : "line",
    profile_id: index === 0 ? undefined : "line-profile-v1",
    expected_vector_count: index === 0 ? undefined : 100,
    committed_vector_count: index === 0 ? undefined : index,
    required_free_bytes: index === 0 ? 2_000 : undefined,
    available_free_bytes: index === 0 ? 1_000 : undefined,
    projected_remaining_bytes: index === 0 ? -1_000 : undefined,
    checked_at: "2026-07-27T00:00:00+00:00",
  }));

  const warnings = normalizeVectorDataWarnings({ status: "OK", vector_data_warnings: rows });

  assert.equal(warnings.length, 16);
  assert.deepEqual(warnings[0], {
    code: "vector-capacity-insufficient",
    state: "blocked",
    scope: "repository",
    requiredFreeBytes: 2_000,
    availableFreeBytes: 1_000,
    projectedRemainingBytes: -1_000,
    checkedAt: "2026-07-27T00:00:00+00:00",
  });
  assert.equal(warnings[1].profileId, "line-profile-v1");
  assert.equal(warnings[1].committedVectorCount, 1);
});

test("the funnel-down warning row from the engine's degraded status read normalizes intact", () => {
  const warnings = normalizeVectorDataWarnings({
    status: "OK",
    vector_data_warnings: [{
      code: "vector-funnel-unavailable",
      state: "blocked",
      scope: "repository",
      checked_at: "2026-07-28T00:00:00+00:00",
    }],
  });
  assert.deepEqual(warnings, [{
    code: "vector-funnel-unavailable",
    state: "blocked",
    scope: "repository",
    checkedAt: "2026-07-28T00:00:00+00:00",
  }]);
});

test("a failed or malformed Q12 status cannot masquerade as an empty healthy state", () => {
  for (const response of [
    { status: "DENIED", vector_data_warnings: [] },
    { status: "OK", vector_data_warnings: [{ code: "unknown" }] },
    { status: "OK" },
  ]) {
    const warnings = normalizeVectorDataWarnings(response);
    assert.equal(warnings.length, 1);
    assert.equal(warnings[0].code, "vector-status-unavailable");
    assert.equal(warnings[0].state, "warning");
    assert.equal(warnings[0].scope, "repository");
    assert.ok(!Number.isNaN(Date.parse(warnings[0].checkedAt)));
  }
});

/**
 * Plan task 3.9, §9: "a schema code MUST NOT be accepted by the Q12 warning reader."
 *
 * Sharper than "ignored": this reader throws on an unknown code and the throw replaces the WHOLE
 * batch with `vector-status-unavailable`, so a schema code smuggled onto the vector channel would
 * blank every genuine vector warning rather than being quietly dropped. Asserting that outcome pins
 * the separation from both sides — the vector reader refuses schema codes, and the schema reader
 * below refuses vector ones.
 */
test("the Q12 reader rejects every schema code, and rejecting one costs the whole batch", () => {
  for (const code of ["schema-unexpected-table", "schema-unexpected-column", "schema-shape-divergent"]) {
    const warnings = normalizeVectorDataWarnings({
      status: "OK",
      vector_data_warnings: [
        { code: "vector-funnel-unavailable", state: "blocked", scope: "repository", checked_at: "2026-07-30T00:00:00Z" },
        { code, state: "warning", scope: "repository", checked_at: "2026-07-30T00:00:00Z" },
      ],
    });
    assert.deepEqual(warnings.map((warning) => warning.code), ["vector-status-unavailable"]);
  }
});

test("the K2 schema reader accepts only schema codes and carries the object it names", () => {
  const warnings = normalizeSchemaWarnings({
    status: "OK",
    schema_difference: {
      evaluated: true,
      conditions: [
        { code: "schema-unexpected-table", state: "warning", scope: "repository", subject: "leftover_table", checked_at: "2026-07-30T00:00:00Z" },
        { code: "schema-shape-divergent", state: "blocked", scope: "repository", subject: "goals.summary", checked_at: "2026-07-30T00:00:00Z" },
      ],
    },
  });
  assert.deepEqual(warnings, [
    { code: "schema-unexpected-table", state: "warning", scope: "repository", subject: "leftover_table", checkedAt: "2026-07-30T00:00:00Z" },
    { code: "schema-shape-divergent", state: "blocked", scope: "repository", subject: "goals.summary", checkedAt: "2026-07-30T00:00:00Z" },
  ]);
});

test("the K2 schema reader refuses vector codes and claims nothing about an unevaluated catalogue", () => {
  for (const section of [
    { evaluated: true, conditions: [{ code: "vector-funnel-unavailable", state: "blocked", scope: "repository", checked_at: "2026-07-30T00:00:00Z" }] },
    { evaluated: false, conditions: [], reason: "catalogue unreadable" },
    { evaluated: true },
  ]) {
    assert.deepEqual(normalizeSchemaWarnings({ status: "OK", schema_difference: section }), []);
  }
  assert.deepEqual(normalizeSchemaWarnings({ status: "DENIED" }), []);
});

/**
 * Task 3.8: `vector-inventory-stale` is EMITTED by the engine (`code_vectors/status.py:132`) and was
 * absent from this reader's allowlist, so `normalizeWarning` threw on it and the throw replaced the
 * whole batch. A drifted inventory revision therefore blanked every genuine vector warning from the
 * Bell and left one "status unavailable" row in their place — the exact mechanism the schema case
 * above documents, reached by a code the engine really sends.
 */
test("the Q12 reader accepts the stale-inventory code the engine emits, and keeps the rest of the batch", () => {
  const warnings = normalizeVectorDataWarnings({
    status: "OK",
    vector_data_warnings: [
      { code: "vector-inventory-stale", state: "blocked", scope: "repository", lease_expires_at: null, checked_at: "2026-07-31T00:00:00Z" },
      { code: "vector-coverage-incomplete", state: "warning", scope: "line", profile_id: "line-profile-v1", checked_at: "2026-07-31T00:00:00Z" },
    ],
  });
  assert.deepEqual(warnings.map((warning) => warning.code), ["vector-inventory-stale", "vector-coverage-incomplete"]);
  assert.equal(warnings[0].state, "blocked");
});

/**
 * Task 5.5 — watermark lag. `vector-maintenance-pending` is a fourth code on the SAME Q12 channel,
 * not a fourth authority: the engine derives it from the control `inventory_revision` and the
 * shard's own `last_applied_inventory_revision`, both read where they are owned.
 *
 * The batch here carries a second genuine warning on purpose. An allowlist miss does not drop one
 * row — `normalizeWarning`'s throw is caught for the whole response — so the failure mode being
 * guarded is the coverage row vanishing too, replaced by a single "status unavailable".
 */
test("the Q12 reader accepts the maintenance-pending code and carries the revision pair it names", () => {
  const warnings = normalizeVectorDataWarnings({
    status: "OK",
    vector_data_warnings: [
      { code: "vector-maintenance-pending", state: "warning", scope: "repository", subject: "revision 7 applied 4", checked_at: "2026-07-31T00:00:00Z" },
      { code: "vector-coverage-incomplete", state: "warning", scope: "line", profile_id: "line-profile-v1", checked_at: "2026-07-31T00:00:00Z" },
    ],
  });
  assert.deepEqual(warnings.map((warning) => warning.code), ["vector-maintenance-pending", "vector-coverage-incomplete"]);
  assert.equal(warnings[0].subject, "revision 7 applied 4");
});

test("a maintenance lag is a warning that says search still serves, never a blocked row", () => {
  const [warning] = normalizeVectorDataWarnings({
    status: "OK",
    vector_data_warnings: [
      { code: "vector-maintenance-pending", state: "warning", scope: "repository", subject: "revision 7 applied 4", checked_at: "2026-07-31T00:00:00Z" },
    ],
  });
  // The code is asserted alongside the state because the rejection fallback,
  // `vector-status-unavailable`, is ALSO a `warning` — checking the state alone would stay green
  // with this code absent from the allowlist, which is the one failure this test exists to catch.
  assert.equal(warning.code, "vector-maintenance-pending");
  // `blocked` is the Bell's word for "do not rely on this data", and D-01 rules the opposite for a
  // pending sweep: a derived-state lag must not be rendered as an outage of the primary read path.
  assert.equal(warning.state, "warning");
  const renderer = read("src", "webview", "vectorWarningRenderer.ts");
  const branch = /case "vector-maintenance-pending":[\s\S]*?return `([^`]*)`;/.exec(renderer)?.[1] ?? "";
  assert.ok(branch, "the exhaustive renderer switch must name the maintenance-pending code");
  assert.match(branch, /still serves/);
  assert.match(branch, /\$\{subject\}/, "the row must render the revision pair the engine sent");
});

test("a subject that is not a string is rejected rather than rendered", () => {
  assert.deepEqual(
    normalizeVectorDataWarnings({
      status: "OK",
      vector_data_warnings: [
        { code: "vector-maintenance-pending", state: "warning", scope: "repository", subject: 7, checked_at: "2026-07-31T00:00:00Z" },
      ],
    }).map((warning) => warning.code),
    ["vector-status-unavailable"],
  );
});

/**
 * Task 7.2 — the routine Q12 status read answers from the control projection rather than the corpus
 * funnel, because ARC-063 bars a status read from starting a stopped funnel OR prolonging a running
 * one, and this reader's own CLI call is on a 60-second poll (`healthProjection.ts:24`). So the
 * engine now sends one row about its own evidence: `vector-status-stale`, carrying either
 * `never observed` or the codes the last observation counted, and stamped with the OBSERVATION's
 * time rather than the read's.
 *
 * It is distinct from `vector-status-unavailable`, which this reader mints for itself and the engine
 * never sends — asserted alongside, because the rejection fallback is that code with that state, so
 * a test that checked only the state would stay green with the new code missing from the allowlist.
 */
test("the Q12 reader accepts the projected-status code and keeps the rest of the batch", () => {
  const warnings = normalizeVectorDataWarnings({
    status: "OK",
    vector_data_warnings: [
      { code: "vector-inventory-stale", state: "blocked", scope: "repository", checked_at: "2026-07-31T00:00:00Z" },
      { code: "vector-status-stale", state: "warning", scope: "repository", subject: "never observed", checked_at: "2026-07-31T00:00:00Z" },
    ],
  });
  assert.deepEqual(warnings.map((warning) => warning.code), ["vector-inventory-stale", "vector-status-stale"]);
  assert.equal(warnings[1].subject, "never observed");
});

test("a projected row that carries the codes an observation counted renders them", () => {
  const observedAt = "2026-07-30T00:00:00Z";
  const [warning] = normalizeVectorDataWarnings({
    status: "OK",
    vector_data_warnings: [
      { code: "vector-status-stale", state: "blocked", scope: "repository", subject: "vector-capacity-insufficient,vector-cleanup-pending", checked_at: observedAt },
    ],
  });
  assert.equal(warning.code, "vector-status-stale");
  // `blocked` is carried, not invented: the projection stores how many of the counted conditions
  // were blocked, and the row borrows that rather than guessing a severity.
  assert.equal(warning.state, "blocked");
  assert.equal(warning.checkedAt, observedAt, "the observation's time, never the read's");
  const renderer = read("src", "webview", "vectorWarningRenderer.ts");
  const branch = /case "vector-status-stale":[\s\S]*?return `([^`]*)`;/.exec(renderer)?.[1] ?? "";
  assert.ok(branch, "the exhaustive renderer switch must name the projected-status code");
  assert.match(branch, /stored projection/);
  assert.match(branch, /\$\{subject\}/, "the row must render the subject the engine sent");
});

/**
 * Task 3.8 — the third authority. The derived-vector plane's health is a fact of the partitioned
 * integrity report (ARC-066), which reaches the extension only on the daemon status payload the poll
 * loop already reads. It stays a separate authority after task 7.2: the Q12 action is now no-start
 * too, but what it reports is a projection of the corpus's OPERATIONAL state, while this block is
 * the integrity scan's verdict on whether the stored vectors are trustworthy — two different
 * questions, so two readers with disjoint code sets.
 *
 * (The original note cited `vector_store.py:94` for the spawn; the real site is `_spawn_funnel` at
 * `vector_store.py:63`, reached from `request` at `:119`. Corrected here rather than left to drift.)
 */
test("the derived-vector plane is read from the daemon status payload, with no verdict invented", () => {
  const plane = readVectorPlane({
    status: "OK",
    integrity: {
      mode: "startup-safe",
      checked_at: "2026-07-31T00:00:01Z",
      domains: {
        derived_vectors: {
          domain: "derived_vectors", state: "not_evaluated", evaluated: false, evaluated_at: null,
          ready: null, retryable: true, checks: 0, violations: 0, failures: [],
        },
      },
    },
  });
  assert.equal(plane.state, "not_evaluated");
  assert.equal(plane.evaluated, false);
  assert.equal(plane.ready, null, "ARC-063: no inferred clean or degraded verdict about unread data");
  assert.equal(plane.retryable, true);
});

test("an absent, unreachable, or malformed status reports not_evaluated rather than a clean plane", () => {
  for (const status of [null, undefined, {}, { status: "OK" }, { status: "OK", integrity: { domains: {} } }, { status: "OK", integrity: { domains: { derived_vectors: { state: "made-up" } } } }]) {
    const plane = readVectorPlane(status);
    assert.equal(plane.state, "not_evaluated", JSON.stringify(status));
    assert.equal(plane.ready, null);
    assert.deepEqual(plane.failures, []);
  }
});

/**
 * UIX-064 and D-05 together: `notificationCenter.ts` counts every rendered warning row whose
 * `data-state` is not `"ready"` straight into the badge, and the renderer stamps that attribute from
 * the warning's own state, which is only ever `warning` or `blocked`. So ANY row lights the badge.
 * Funnel-down is the steady state after the no-start rulings, which is why an unread plane must
 * produce no row at all rather than a benign-looking one.
 */
test("only an evaluated non-ready plane produces a Bell row; unread, absent, and clean produce none", () => {
  const stamp = "2026-07-31T00:00:02Z";
  for (const block of [
    { state: "not_evaluated", evaluated: false, evaluated_at: null, ready: null, retryable: true, checks: 0, violations: 0, failures: [] },
    { state: "absent", evaluated: true, evaluated_at: stamp, ready: true, retryable: false, checks: 1, violations: 0, failures: [] },
    { state: "ready", evaluated: true, evaluated_at: stamp, ready: true, retryable: false, checks: 7, violations: 0, failures: [] },
  ]) {
    const plane = readVectorPlane({ status: "OK", integrity: { domains: { derived_vectors: block } } });
    assert.deepEqual(vectorPlaneWarnings(plane), [], `${block.state} must not light the badge`);
  }

  const degraded = readVectorPlane({
    status: "OK",
    integrity: {
      mode: "operator-full",
      checked_at: stamp,
      domains: {
        derived_vectors: {
          state: "degraded", evaluated: true, evaluated_at: stamp, ready: false, retryable: false,
          checks: 7, violations: 3,
          failures: [{ invariant: "code_vector_native_shape", violations: 3 }],
        },
      },
    },
  });
  assert.deepEqual(vectorPlaneWarnings(degraded), [{
    code: "vector-integrity-degraded",
    state: "blocked",
    scope: "repository",
    subject: "code_vector_native_shape",
    checkedAt: stamp,
  }]);
});
