"""manage database prune --abandoned_work removes recorded work allocations whose folders hold no file, and nothing
else."""

import copy
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from records_fixture import RecordsFixture, plan_payload
from kaizen_components.manage import service as manage_service
from kaizen_components.manage import work_allocation_prune
from kaizen_components.scope import plan_authoring


class WorkAllocationPruneChecks(unittest.TestCase):
    def setUp(self):
        self.fixture = RecordsFixture(plan_authoring, work_allocation_prune)
        self.addCleanup(self.fixture.close)
        self.data_root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(work_allocation_prune, "DATA_ROOT", self.data_root))

    def allocate(self, name, *files):
        folder = self.data_root / "work" / name
        folder.mkdir(parents=True)
        for relative in files:
            (folder / relative).parent.mkdir(parents=True, exist_ok=True)
            (folder / relative).write_text("{}", encoding="utf-8")
        self.fixture.execute(
            "INSERT INTO work_allocation (id,work_path,words,created_at,machine_id_hash,creator_kind) "
            "VALUES (?,?,'scratch folder words','2026-10-06T00:00:00Z',?,'model')",
            (f"wa_{name}", f"work/{name}", "a" * 64))
        self.fixture.db.commit()
        return folder

    def rows(self):
        return [row[0] for row in self.fixture.execute(
            "SELECT work_path FROM work_allocation ORDER BY work_path").fetchall()]

    def test_only_empty_unbound_allocations_are_removed(self):
        empty = self.allocate("202610060000_empty_scratch_folder")
        (empty / "nested").mkdir()
        holding = self.allocate("202610060001_holding_scratch_folder", "PLAN_INITIALIZE.json")
        bound = self.allocate("202610060002_bound_scratch_folder")
        plan = plan_authoring.create_plan(copy.deepcopy(plan_payload()))
        self.fixture.execute("UPDATE plans SET work_path=? WHERE id=?", (f"work/{bound.name}", plan["id"]))
        self.fixture.db.commit()
        loose = self.data_root / "work" / "202610060003_loose_scratch_folder"
        loose.mkdir()
        answer = work_allocation_prune.prune_abandoned_work()
        self.assertEqual((answer["removed"], answer["removed_count"]), ([f"work/{empty.name}"], 1))
        self.assertEqual((answer["retained"], answer["retained_count"]), ({f"work/{holding.name}": 1}, 1))
        self.assertFalse(empty.exists())
        self.assertTrue(holding.is_dir() and bound.is_dir() and loose.is_dir())
        self.assertEqual(self.rows(), [f"work/{holding.name}", f"work/{bound.name}"])

    def test_the_verb_without_its_flag_answers_the_help_and_writes_nothing(self):
        empty = self.allocate("202610060000_empty_scratch_folder")
        leaf = SimpleNamespace(family="manage", area="database", verb="prune")
        with patch.object(work_allocation_prune, "prune_abandoned_work",
                          side_effect=AssertionError("prune ran without its flag")):
            answer = manage_service._database(leaf, "prune", {})
        self.assertEqual(answer["status"], "OK")
        self.assertIn("--abandoned_work", answer["message"])
        self.assertTrue(empty.is_dir())
        self.assertEqual(self.rows(), [f"work/{empty.name}"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": ["kaizen_components.manage.work_allocation_prune"],
    "effect": "filesystem",
}
