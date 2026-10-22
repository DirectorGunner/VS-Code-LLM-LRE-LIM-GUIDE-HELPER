"""Plan/research bindings persist exact imported identity across revision operations."""

import json
import unittest
from unittest.mock import patch

from design_spec_fixture import DesignSpecFixture
from records_fixture import plan_payload
from kaizen_components import plan_aggregate_records as plans
from kaizen_components import plan_owned_task_records as tasks
from kaizen_components.adapt import plan_resume
import kaizen_components.adapt.task_lifecycle as adapt_task_lifecycle
import kaizen_components.scope.task_revision as scope_task_revision
import kaizen_components.scope.task_creation as scope_task_creation
import kaizen_components.scope.plan_authoring as scope_plan_authoring
from kaizen_components.denials import KaizenDenied
from kaizen_components.plan_task_support import _plan_hash


class PlanSpecificationChecks(unittest.TestCase):
    def setUp(self):
        self.spec = DesignSpecFixture(
                        self,
                        adapt_task_lifecycle,
                        scope_task_revision,
                        tasks,
                        scope_task_creation,
                        scope_task_revision,
                        plan_resume,
                    )
        self.enterContext(patch.object(scope_plan_authoring, 'write_tx', self.spec.write))

    def _record(self, ident):
        return plans.inspect_plan(ident)["record"]

    def test_create_revise_inherit_clear_and_task_driven_revision_for_both_types(self):
        for kind in ("plan", "research"):
            with self.subTest(kind=kind):
                created = scope_plan_authoring.create_plan({**plan_payload(), "design_spec_path": str(self.spec.path)}, kind)
                current = self._record(created["id"])
                binding = current["design_spec_json"]
                self.assertEqual(set(json.loads(binding)), {"artifact_id", "sha256"})
                self.assertTrue(current["design_spec"]["integrity_ok"])
                self.assertNotIn("core", current["design_spec"])
                self.assertNotIn("Read this entire section", json.dumps(current))
                revised = scope_plan_authoring.revise_plan(
                              created["id"],
                              {"expected_revision_id": created["revision_id"],
                    "title": "Changed title"},
                              kind,
                          )
                self.assertEqual(self._record(created["id"])["design_spec_json"], binding)
                added = scope_task_creation.create_task({"plan_id": created["id"], "expected_plan_revision_id": revised["revision_id"],
                                          "title": "Additional task", "summary": "Preserve the specification."})
                current = self._record(created["id"])
                self.assertEqual(current["design_spec_json"], binding)
                historical = self.spec.records.execute("SELECT design_spec_json FROM plan_revision WHERE id=?",
                                                       (added["plan_revision_id"],)).fetchone()[0]
                self.assertEqual(historical, binding)
                resumed = plan_resume.resume_standalone_plan(created["id"], kind)
                self.assertEqual(resumed["status"], "OK")
                cleared = scope_plan_authoring.revise_plan(
                              created["id"],
                              {"expected_revision_id": added["plan_revision_id"],
                    "design_spec_path": None},
                              kind,
                          )
                self.assertIsNone(self._record(created["id"])["design_spec_json"])
                self.assertNotEqual(cleared["content_hash"], revised["content_hash"])
                self.assertEqual(self.spec.records.execute("SELECT design_spec_json FROM plan_revision WHERE id=?",
                                                           (created["revision_id"],)).fetchone()[0], binding)

    def test_new_binding_changes_hash_and_null_preserves_historical_hash(self):
        arguments = ("p", "pr", 1, "stamp")
        suffix = (None, {"creator_kind": "model"})
        original = _plan_hash(*arguments, {"title": "same"}, *suffix)
        self.assertEqual(original, _plan_hash(*arguments, {"title": "same", "design_spec_json": None}, *suffix))
        bound = _plan_hash(*arguments, {"title": "same", "design_spec_json": '{"artifact_id":"a","sha256":"h"}'}, *suffix)
        self.assertNotEqual(bound, original)

    def test_stale_revision_rolls_back_import_artifact_and_plan_binding(self):
        before = self.spec.records.execute("SELECT COUNT(*) FROM plan_revision").fetchone()[0]
        with self.assertRaises(KaizenDenied) as denied:
            scope_plan_authoring.revise_plan(
                self.spec.plan["id"],
                {"expected_revision_id": "stale",
                "design_spec_path": str(self.spec.path)},
            )
        self.assertEqual(denied.exception.code, "DENIED_STALE_REVISION")
        self.assertEqual(self.spec.records.execute("SELECT COUNT(*) FROM plan_revision").fetchone()[0], before)
        self.assertIsNone(self._record(self.spec.plan["id"])["design_spec_json"])
        self.assertEqual(self.spec.records.execute("SELECT COUNT(*) FROM artifacts WHERE kind='design_spec'").fetchone()[0], 0)
        bundles = self.spec.root / "db" / "design_specs"
        self.assertFalse(bundles.exists() and any(bundles.iterdir()))


if __name__ == "__main__":
    unittest.main()


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.scope.plan_authoring",
        "kaizen_components.design_specs.references"
    ],
    "effect": "database"
}
