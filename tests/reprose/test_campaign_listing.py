"""Campaign listing and search read the campaign database's rows with their stage and task counts, add the campaigns
discovery finds without a row, and report inaccessible entries without hiding readable campaigns."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.reprose import campaign_fixture, test_settings
from kaizen_components import paths
from kaizen_components.reprose_engine import discovery_roots
from kaizen_components.reprose_engine.database import campaigns, tasks
from kaizen_components.manage.engine_service import _engine_listing

IDENTIFIER = "202609291200_cpp_api_docs"
FILES = [(0, "cpp/first.md", None), (0, "cpp/second.md", None), (0, "cpp/third.md", None)]


def _scratch(case: unittest.TestCase) -> Path:
    base = test_settings.WORK_ROOT
    existed = base.exists()
    base.mkdir(parents=True, exist_ok=True)
    if not existed:
        case.addCleanup(base.rmdir)
    temporary = tempfile.TemporaryDirectory(dir=base)
    case.addCleanup(temporary.cleanup)
    return Path(temporary.name)


class CampaignListingTests(unittest.TestCase):
    def setUp(self):
        self.root = _scratch(self)
        self.campaigns, _work = campaign_fixture.anchor_campaigns(self, self.root)
        self.campaign = self.campaigns / IDENTIFIER
        self.campaign.mkdir(parents=True)
        self.marker = self.campaign / "campaign.json"
        self.marker.write_text(json.dumps({"campaign_id": IDENTIFIER, "skill": "cpp"}), encoding="utf-8")

    def discover(self, *, warnings=None):
        def visit(root, marker, visitor, **kwargs):
            denied = kwargs["on_permission_denied"]
            if denied is None:
                raise PermissionError("scratch denied")
            denied(self.root / "guarded", "inspect entry", PermissionError("scratch denied\nunsafe control"))
            visitor(None, "campaign.json", None, self.marker)

        with patch.object(discovery_roots, "load", return_value=SimpleNamespace(campaign_roots=[self.campaigns])), \
                patch.object(discovery_roots, "_visit_marker_files", side_effect=visit):
            return campaigns.search(["api"], warnings=warnings)

    def test_partial_listing_preserves_readable_campaign_and_warning(self):
        warnings = []
        entries = self.discover(warnings=warnings)
        self.assertEqual([entry["id"] for entry in entries], [IDENTIFIER])
        self.assertEqual((entries[0]["skill"], entries[0]["registered"], entries[0]["stage"]), ("cpp", False, ""))
        self.assertEqual(len(warnings), 1)
        self.assertNotIn("\n", warnings[0])
        shown = _engine_listing(entries, {"--output_json": True}, warnings=warnings)
        self.assertFalse(shown["complete"])
        self.assertEqual(shown["warnings"], warnings)
        self.assertEqual(shown["count"], 1)

    def test_strict_discovery_still_refuses_unreported_exclusions(self):
        with self.assertRaises(PermissionError):
            self.discover()

    def test_terminal_warnings_use_stderr_and_listing_remains_stdout(self):
        entries = self.discover(warnings=[])
        output, errors = io.StringIO(), io.StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            shown = _engine_listing(entries, {}, warnings=["Excluded guarded scratch"])
        self.assertEqual(shown["status"], "WARNING")
        self.assertIn("cpp_api_docs", output.getvalue())
        self.assertIn("Campaign discovery incomplete", errors.getvalue())
        self.assertNotIn("Excluded", output.getvalue())

    def test_a_discovered_campaign_with_a_row_lists_once_as_registered(self):
        campaigns.register(IDENTIFIER, "cpp_api_docs", "cpp", None, FILES)
        entries = self.discover(warnings=[])
        self.assertEqual([(entry["id"], entry["name"], entry["registered"], entry["missing"], entry["stage"])
                          for entry in entries], [(IDENTIFIER, "cpp_api_docs", True, False, "authoring")])


class DatabaseRowTests(unittest.TestCase):
    """A registered campaign lists with its stage and task counts, a rename changes only its name, and a deleted one
    leaves the listing."""

    def setUp(self):
        self.root = _scratch(self)
        self.campaigns, self.work = campaign_fixture.anchor_campaigns(self, self.root)
        declared = patch.object(discovery_roots, "load", return_value=SimpleNamespace(campaign_roots=[]))
        declared.start()
        self.addCleanup(declared.stop)

    def test_a_registered_row_lists_both_folders_its_counts_and_a_missing_campaign_file(self):
        created = campaigns.register(IDENTIFIER, "cpp_api_docs", "cpp", None, FILES)
        [entry] = campaigns.known()
        self.assertEqual((entry["id"], entry["name"], entry["skill"], entry["registered"], entry["stage"]),
                         (IDENTIFIER, "cpp_api_docs", "cpp", True, "authoring"))
        row = campaigns.get(IDENTIFIER)
        assert row is not None
        self.assertEqual(entry["created"], campaigns._shown_time(row["created_at"]))
        self.assertEqual(entry["campaign_folder"], paths.stored_path(self.campaigns / IDENTIFIER))
        self.assertEqual(entry["work_folder"], paths.stored_path(self.work / IDENTIFIER))
        self.assertEqual(entry["tasks"], {**{state: 0 for state in tasks.STATES}, "ready": 3})
        self.assertTrue(entry["missing"])
        self.assertEqual(created["stage"], "authoring")
        config = self.campaigns / IDENTIFIER / "campaign.json"
        config.parent.mkdir(parents=True)
        config.write_text("{}", encoding="utf-8")
        self.assertFalse(campaigns.known()[0]["missing"])

    def test_task_counts_follow_the_rows(self):
        campaigns.register(IDENTIFIER, "cpp_api_docs", "cpp", None, FILES)
        held = tasks.claim(IDENTIFIER, "fixture-controller/0", lease_seconds=60.0)
        assert held is not None
        tasks.finish(held.task_id, "fixture-controller/0", {"rel": held.subject})
        tasks.claim(IDENTIFIER, "fixture-controller/0", lease_seconds=60.0)
        [entry] = campaigns.known()
        self.assertEqual(entry["tasks"], {**{state: 0 for state in tasks.STATES}, "ready": 1, "claimed": 1, "done": 1})

    def test_a_rename_changes_the_name_and_keeps_the_id_folders_and_creation_time(self):
        campaigns.register(IDENTIFIER, "cpp_api_docs", "cpp", 2,
                           [(0, "cpp/first.md", None), (1, "cpp/second.md", None)])
        [before] = campaigns.known()
        campaigns.rename(IDENTIFIER, "engine_reference_pages")
        [after] = campaigns.known()
        self.assertEqual(after["name"], "engine_reference_pages")
        for key in ("id", "skill", "campaign_folder", "work_folder", "created", "stage", "tasks"):
            self.assertEqual(after[key], before[key])
        self.assertEqual(campaigns.name_of(IDENTIFIER), "engine_reference_pages")
        self.assertEqual([entry["id"] for entry in campaigns.search(["reference"])], [IDENTIFIER])

    def test_a_deleted_row_leaves_the_listing(self):
        campaigns.register(IDENTIFIER, "cpp_api_docs", "cpp", None, FILES)
        campaigns.delete(IDENTIFIER)
        self.assertEqual(campaigns.known(), [])
        self.assertEqual(campaigns.registered(), {})
        self.assertEqual(campaigns.name_of(IDENTIFIER), "")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.reprose_engine.database.campaigns",
                 "kaizen_components.manage.engine_service"],
}
