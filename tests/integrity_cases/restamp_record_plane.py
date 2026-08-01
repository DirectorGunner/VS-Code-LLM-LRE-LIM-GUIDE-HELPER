"""``restamp_manifest`` gates on the record plane, never on the rebuildable vector plane (task 3.2).

The stamp being written describes the CONTROL database's declared shape and nothing else:
``schema_manifest()`` hashes ``schema_version``, ``migration_id``, ``ddl_sha256()``
and the ordered control ``tables`` list (``db_schema.py:104-171``), and every table in it -- including
``CODE_AUDIT_TABLES`` and ``code_vector_reranker_profiles`` -- lives in ``kaizen.db``. No shard object
is in that hash. Gating the stamp on the derived vector plane therefore made a fact the stamp does not
claim into a permanent veto over the only manifest repair the engine ships, and under ARC-051 that
plane is rebuildable while under ARC-053 it is not even the same database.

The domain classification itself is 3.1's (``integrity_report.INVARIANT_DESCRIPTORS``); this module
consumes it as the authority rather than re-deriving which invariant belongs where.

Out of process for the same reasons ``tests/test_schema.py``'s ``_engine_probe`` is: importing the
engine binds ``paths.REPO_ROOT`` once and rewrites the process-global temp roots, and a raw sqlite3
handle must be released deterministically before the next subprocess opens the same file on Windows.
The dirty shard is injected at ``scan_code_vector_shard_invariants`` -- the seam
``tests/test_db_retry.py:194-197`` and ``tests/integrity_cases/startup_safe.py:61-62`` already use --
because a genuine dirty shard needs a built corpus and a live funnel, which is `slow`-lane work.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

from tests._harness import REPO_ROOT

from kaizen_components.database_lifecycle import integrity_report as report

# One violating derived-vector invariant is enough: `ok` is a conjunction, so a single violation in
# the plane is exactly the condition that used to veto every restamp.
DIRTY_SHARD = [{"invariant": "code_vector_blank_absence", "violations": 3, "sample": []}]
CLEAN_SHARD = [{"invariant": "code_vector_blank_absence", "violations": 0, "sample": []}]

DRIFTED_HASH = "record-plane-drift-hash"

# A dangling `eval_scores.eval_run_id` is a `record_reads` orphan; a `verification_code_directories`
# row whose parent is absent is a `q11_inventory` orphan. `model_provider_writes` keeps its own proof
# in `tests/test_schema.py`'s `ModelIOSchemaTest.test_integrity_failure_leaves_old_manifest_visible`,
# which predates this task and must keep passing unchanged.
RECORD_READS_FAULT = (
    "INSERT INTO eval_scores (id, created_at, eval_run_id, name, data_type, source, content_hash) "
    "VALUES ('es_orphan', '2026-01-01T00:00:00+00:00', 'run_missing', 'n', 'numeric', 'test', 'h')"
)
Q11_INVENTORY_FAULT = (
    "INSERT INTO verification_code_directories "
    "(directory_id, parent_directory_id, path, path_casefold, name, name_casefold, updated_at) "
    "VALUES (7, 99, 'a/b', 'a/b', 'b', 'b', '2026-01-01T00:00:00+00:00')"
)


_PROBE = """
import json
import sqlite3
import sys
from unittest import mock

from kaizen_components import db
from kaizen_components.denials import KaizenDenied

scenario = json.loads(sys.argv[1])

raw = sqlite3.connect(str(db.DB_PATH))
try:
    if scenario.get("tamper_hash"):
        raw.execute(
            "UPDATE schema_version SET manifest_hash = ? WHERE id = 'current'",
            (scenario["tamper_hash"],),
        )
    for statement in scenario.get("seed") or []:
        raw.execute(statement)
    raw.commit()
finally:
    raw.close()

answer = {}
with mock.patch(
    "kaizen_components.code_vectors.integrity.scan_code_vector_shard_invariants",
    return_value=[dict(item) for item in scenario.get("shard") or []],
):
    scan = db.integrity_scan()
    answer["scan_ok"] = scan["ok"]
    answer["funnel"] = scan["funnel_lifecycle"]
    answer["domains"] = {
        name: {"ready": block["ready"], "violations": block["violations"]}
        for name, block in scan["domains"].items()
    }
    try:
        restamped = db.restamp_manifest()
    except KaizenDenied as denied:
        answer["denied"] = denied.payload()
        answer["denied_exit_code"] = denied.exit_code
    else:
        answer["restamp"] = {
            key: value for key, value in restamped.items() if key != "integrity"
        }
        answer["restamp_saw_ok"] = restamped.get("integrity", {}).get("ok")

raw = sqlite3.connect(str(db.DB_PATH))
try:
    answer["stored_hash"] = raw.execute(
        "SELECT manifest_hash FROM schema_version WHERE id = 'current'"
    ).fetchone()[0]
finally:
    raw.close()
answer["expected_hash"] = db.schema_status()["expected_manifest_hash"]
print(json.dumps(answer))
"""


class RestampRecordPlanePart:
    """Bound to a ``TestCase`` in ``tests/test_schema``."""

    def _restamp(self, *, shard, seed=None, tamper_hash=DRIFTED_HASH) -> dict:
        """Drift the stamp, seed any record-plane fault, scan with ``shard``, then restamp."""

        scenario = json.dumps({"tamper_hash": tamper_hash, "seed": list(seed or ()), "shard": shard})
        env = dict(os.environ)
        env["KAIZEN_REPO_ROOT"] = str(self.root)
        proc = subprocess.run(
            [sys.executable, "-c", _PROBE, scenario],
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=str(REPO_ROOT),
            env=env,
            timeout=120.0,
        )
        self.assertEqual(proc.returncode, 0, f"probe failed: {proc.stderr or proc.stdout}")
        return json.loads(proc.stdout)

    def test_record_plane_domains_are_every_domain_the_manifest_hash_describes(self) -> None:
        """The plane is declared by literal, and a fifth domain must be classified deliberately."""

        self.assertEqual(
            report.RECORD_PLANE_DOMAINS,
            ("record_reads", "model_provider_writes", "q11_inventory"),
        )
        # Stated as a set difference so ADDING a domain fails here rather than joining the plane, or
        # leaving it, by whichever accident the declaration order happens to produce.
        self.assertEqual(
            set(report.DOMAINS) - set(report.RECORD_PLANE_DOMAINS), {"derived_vectors"},
        )

    def test_restamp_succeeds_with_a_dirty_shard_and_a_clean_record_plane(self) -> None:
        """Memo edge 2: the rebuildable plane must not veto the only manifest repair the engine ships."""

        answer = self._restamp(shard=DIRTY_SHARD)
        # The precondition this task narrows: the AGGREGATE is red, and the restamp proceeds anyway.
        self.assertIs(answer["scan_ok"], False, answer)
        self.assertIs(answer["domains"]["derived_vectors"]["ready"], False, answer)
        self.assertNotIn("denied", answer, answer)
        for domain in report.RECORD_PLANE_DOMAINS:
            self.assertIs(answer["domains"][domain]["ready"], True, answer)
        self.assertIs(answer["restamp"]["restamped"], True, answer)
        self.assertEqual(answer["restamp"]["old_manifest_hash"], DRIFTED_HASH, answer)
        # The stamp actually moved on disk, and moved to the hash this engine declares.
        self.assertEqual(answer["stored_hash"], answer["expected_hash"], answer)
        self.assertEqual(answer["restamp"]["manifest_hash"], answer["expected_hash"], answer)

    def test_a_record_reads_fault_still_refuses_and_leaves_the_old_stamp(self) -> None:
        """Narrowed, not removed: a control-record orphan is inside the plane the stamp describes."""

        answer = self._restamp(shard=CLEAN_SHARD, seed=[RECORD_READS_FAULT])
        self.assertIs(answer["domains"]["record_reads"]["ready"], False, answer)
        self.assertIs(answer["domains"]["derived_vectors"]["ready"], True, answer)
        denied = answer["denied"]
        self.assertEqual(denied["code"], "DENIED_SCHEMA_INTEGRITY", denied)
        self.assertEqual(answer["denied_exit_code"], 2, answer)
        self.assertEqual(answer["stored_hash"], DRIFTED_HASH, answer)

    def test_a_q11_inventory_fault_still_refuses(self) -> None:
        """Every ``verification_code_*`` table is inside the hashed manifest, so Q11 gates the stamp."""

        answer = self._restamp(shard=CLEAN_SHARD, seed=[Q11_INVENTORY_FAULT])
        self.assertIs(answer["domains"]["q11_inventory"]["ready"], False, answer)
        self.assertIs(answer["domains"]["derived_vectors"]["ready"], True, answer)
        self.assertEqual(answer["denied"]["code"], "DENIED_SCHEMA_INTEGRITY", answer)
        self.assertEqual(answer["stored_hash"], DRIFTED_HASH, answer)

    def test_the_refusal_keeps_its_aggregate_keys_and_names_the_plane_that_refused(self) -> None:
        """Downstream contract: the two aggregate counters stay, and the reason becomes specific."""

        answer = self._restamp(shard=DIRTY_SHARD, seed=[RECORD_READS_FAULT])
        denied = answer["denied"]
        self.assertIn("total_orphans", denied)
        self.assertIn("total_invariant_violations", denied)
        plane = denied["record_plane"]
        self.assertIs(plane["ready"], False, plane)
        self.assertEqual(plane["domains"], list(report.RECORD_PLANE_DOMAINS), plane)
        self.assertIn(
            "orphaned_reference:eval_scores.eval_run_id->eval_runs.id",
            [failure["invariant"] for failure in plane["failures"]],
            plane,
        )
        # The vector violations are counted in the aggregate but are NOT the reason, and no failing
        # vector invariant is quoted as one.
        self.assertGreaterEqual(denied["total_invariant_violations"], 3, denied)
        self.assertNotIn(
            "code_vector_blank_absence",
            [failure["invariant"] for failure in plane["failures"]],
            plane,
        )
        # Domain blocks are forwarded, so they stay names and counts (3.1's rule), never row content.
        for failure in plane["failures"]:
            self.assertEqual(
                set(failure), {"id", "invariant", "violations", "severity", "retryable"}, failure,
            )

    def test_the_restamp_probe_starts_no_funnel(self) -> None:
        """MOO-009 and ARC-063: nothing in this proof leaves a corpus daemon behind."""

        answer = self._restamp(shard=DIRTY_SHARD)
        self.assertIs(answer["funnel"]["started"], False, answer)
        self.assertEqual(answer["funnel"]["starts"], [], answer)
