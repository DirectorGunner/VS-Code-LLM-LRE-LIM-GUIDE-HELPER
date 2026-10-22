"""The one writer of the artifacts table: cited_file and cited_files read each cited path before any write and refuse
a malformed, oversized, outside, missing, changed or repeated citation, and record_file keeps one row per path,
sha256 and kind.

Every check runs in memory through RecordsFixture, and the connection path points at a missing file in a temporary
folder, so no call can open the control database."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from records_fixture import RecordsFixture
from kaizen_components import artifact_records, configuration_settings, db, glld_promotion, paths, planning_support
from kaizen_components import task_records
import kaizen_components.adapt.learning_records as adapt_learning_records
from kaizen_components.adapt import service as adapt_service
from kaizen_components.database_lifecycle import schema_connections
from kaizen_components.denials import KaizenDenied
from kaizen_components.hashing import file_sha256, utc_text_hash
from kaizen_components.savmi import parser
from kaizen_components.verify import service as verify_service
import kaizen_components.verify.learned_records as verify_learned_records


def characters(count):
    """Exactly count characters of short words, so a value past its limit can split at word boundaries."""
    text = ("abcd " * (count // 5 + 1))[:count]
    return text[:-1] + "x" if text.endswith(" ") else text


class CitedFileChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(db, planning_support, adapt_learning_records, task_records, glld_promotion,
                                      verify_learned_records, artifact_records)
        self.addCleanup(self.fixture.close)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(
            dir=os.environ.get("KAIZEN_TEST_FIXTURE_ROOT"), prefix="cited-files-"))).resolve()
        # A call that escaped the fixture would open this missing file in a folder of its own, never the control database.
        self.enterContext(patch.object(schema_connections, "DB_PATH", self.root / "absent.db"))
        self.enterContext(patch.object(task_records, "capture_git_state", return_value=("abc", 0)))
        self.file = self.root / "evidence.txt"
        self.file.write_text("Observed output.\n", encoding="utf-8", newline="\n")
        self.digest = file_sha256(self.file)

    def denied(self, code, operation, *args, **kwargs):
        with self.assertRaises(KaizenDenied) as caught:
            operation(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)
        self.assertIn("required_action", caught.exception.fields)
        return caught.exception.fields

    def rows(self):
        return [tuple(row) for row in self.fixture.execute(
            "SELECT id, kind, path, sha256, bytes, summary, body, task_id, content_hash FROM artifacts "
            "ORDER BY created_at, id")]

    def record(self, cited, **options):
        return self.fixture.write(lambda conn, _attempt: artifact_records.record_file(conn, cited, **options))

    def run_leaf(self, service, family, area, verb, payload):
        source = self.root / f"{area}.json"
        source.write_text(json.dumps(payload), encoding="utf-8")
        invocation = parser.parse([family, area, verb, "--input_json", str(source), "--output_json"])
        return service.execute(invocation.leaf, invocation.options)

    def test_a_cited_path_is_read_into_its_stored_path_hash_and_size(self):
        cited = artifact_records.cited_file(str(self.file), field="evidence_paths", expected=self.digest)
        self.assertEqual(cited, artifact_records.CitedFile(paths.stored_path(self.file), self.digest,
                                                           self.file.stat().st_size))
        self.assertEqual(artifact_records.cited_file(paths.stored_path(self.file), field="evidence_paths"), cited)

    def test_a_malformed_or_oversized_path_is_refused_before_it_is_resolved(self):
        limit = configuration_settings.integer("record_text.evidence_path_character_limit")
        with patch.object(artifact_records, "resolve_user_path") as resolve:
            for value in (None, 7, "", "   ", " kaizen.py", "kaizen.py\n", ["kaizen.py"]):
                with self.subTest(value=value):
                    fields = self.denied("DENIED_FIELD_VALUE", artifact_records.cited_file, value, field="path")
                    self.assertEqual(fields["field"], "path")
            fields = self.denied("DENIED_FIELD_CHARACTER_LIMIT", artifact_records.cited_file, "x" * (limit + 1),
                                 field="path")
            self.assertEqual(fields["limit"], limit)
        resolve.assert_not_called()

    def test_a_path_outside_the_roots_or_not_a_readable_file_is_refused(self):
        with patch.object(paths, "declared_roots", return_value=(self.root,)):
            self.denied("DENIED_PATH_OUTSIDE_ROOTS", artifact_records.cited_file, str(self.root.parent / "outside.txt"),
                        field="evidence_paths")
        for target in (self.root / "missing.txt", self.root):
            with self.subTest(target=target.name):
                fields = self.denied("DENIED_EVIDENCE_FILE_MISSING", artifact_records.cited_file, str(target),
                                     field="evidence_paths")
                self.assertEqual(fields["path"], paths.shown_path(target))

    def test_a_stated_sha256_that_differs_is_refused_with_both_hashes(self):
        fields = self.denied("DENIED_EVIDENCE_CHANGED", artifact_records.cited_file, str(self.file), field="review",
                             expected="0" * 64)
        self.assertEqual((fields["field"], fields["expected"], fields["actual"]), ("review", "0" * 64, self.digest))

    def test_a_citation_list_is_required_bounded_and_names_each_file_once(self):
        for value in (None, []):
            with self.subTest(value=value):
                self.denied("DENIED_EVIDENCE_REQUIRED", artifact_records.cited_files, value, field="evidence_paths",
                            required=True)
                self.assertEqual(artifact_records.cited_files(value, field="evidence_paths", required=False), [])
        self.denied("DENIED_FIELD_VALUE", artifact_records.cited_files, str(self.file), field="evidence_paths",
                    required=True)
        maximum = configuration_settings.integer("record_text.evidence_path_count_limit")
        with patch.object(artifact_records, "resolve_user_path") as resolve:
            fields = self.denied("DENIED_EVIDENCE_TOO_MANY", artifact_records.cited_files, [str(self.file)] * (maximum + 1),
                                 field="evidence_paths", required=True)
        resolve.assert_not_called()
        self.assertEqual((fields["count"], fields["maximum"]), (maximum + 1, maximum))
        fields = self.denied("DENIED_EVIDENCE_REPEATED", artifact_records.cited_files,
                             [str(self.file), paths.stored_path(self.file)], field="evidence_paths", required=True)
        self.assertEqual(fields["paths"], [paths.stored_path(self.file)])

    def test_one_row_per_path_sha256_and_kind_with_its_content_hash(self):
        cited = artifact_records.cited_file(str(self.file), field="evidence_paths")
        first = self.record(cited, kind="evidence", task_id="t_fixture")
        self.assertEqual(self.record(cited, kind="evidence"), first)
        workflow = self.record(cited, kind="workflow", summary="A graph.", body="Nodes.")
        self.file.write_text("Changed output.\n", encoding="utf-8", newline="\n")
        changed = self.record(artifact_records.cited_file(str(self.file), field="evidence_paths"), kind="evidence")
        self.assertEqual(len({first, workflow, changed}), 3)
        rows = {row[0]: row for row in self.rows()}
        self.assertEqual(rows[first][1:8], ("evidence", cited.path, cited.sha256, cited.size,
                                            "A file a record cites as evidence.", "", "t_fixture"))
        self.assertEqual(rows[workflow][1:7], ("workflow", cited.path, cited.sha256, cited.size, "A graph.", "Nodes."))
        for row in rows.values():
            self.assertEqual(row[8], utc_text_hash({"id": row[0], "path": row[2], "sha256": row[3], "body": row[6]}))

    def test_unknown_kinds_and_oversized_text_never_write_even_beside_an_existing_row(self):
        cited = artifact_records.cited_file(str(self.file), field="evidence_paths")
        with self.assertRaises(ValueError):
            self.record(cited, kind="verification_report")
        self.record(cited, kind="workflow")
        before = self.rows()
        limit = configuration_settings.integer("record_text.artifact_body_character_limit")
        fields = self.denied("DENIED_FIELD_CHARACTER_LIMIT", self.record, cited, kind="workflow",
                             body=characters(limit + 1))
        self.assertEqual(fields["limit"], limit)
        self.assertEqual(self.rows(), before)

    def test_learning_and_lesson_commands_record_each_cited_file_once(self):
        learning = self.run_leaf(adapt_service, "adapt", "learning", "create", {
            "title": "Observed failure", "summary": "The run failed.", "body": "Detail of the failure.",
            "evidence_paths": [str(self.file)]})
        artifact_id = self.rows()[0][0]
        self.assertEqual(learning["artifact_ids"], [artifact_id])
        stored = self.fixture.execute("SELECT artifact_ids_json FROM learning WHERE id=?", (learning["id"],)).fetchone()[0]
        self.assertEqual(json.loads(stored), [artifact_id])
        learned = self.run_leaf(verify_service, "verify", "learned", "create", {
            "learning_id": learning["id"], "root_cause": "The runner read the mode from the wrong position.",
            "rejected_alternative": "The file was never opened.", "evidence_paths": [paths.stored_path(self.file)]})
        self.assertEqual(learned["evidence_ids"], [artifact_id])
        self.assertEqual(len(self.rows()), 1)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": ["kaizen_components.artifact_records", "kaizen_components.glld_evidence",
                 "kaizen_components.verify.learned_records", "kaizen_components.task_records"],
    "effect": "database",
}
