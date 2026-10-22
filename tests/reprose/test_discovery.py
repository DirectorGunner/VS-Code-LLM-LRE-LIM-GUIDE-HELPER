"""Guarded discovery and picker-state fixtures; no provider or GUI processes are started."""

from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Any
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tests.reprose import campaign_fixture
from kaizen_components import paths
from kaizen_components.reprose_engine import discovery_roots
from kaizen_components.reprose_engine.database import campaigns
from kaizen_components.reprose_engine.monitor import campaign_discovery as discovery
from kaizen_components.reprose_engine.monitor import campaign_discovery_records as discovery_records
from kaizen_components.reprose_engine.monitor import controller_publication_guard as guards
from kaizen_components.reprose_engine.monitor import monitor_actions
from kaizen_components.reprose_engine.monitor.controller_bounds import ControllerError
from kaizen_components.reprose_engine.monitor.controller_guard_support import GuardCleanupError
from kaizen_components.reprose_engine.monitor.monitor_action_worker import ActionResult


def _fixture_parent() -> Path:
    parent = (Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"]) / "reprose_discovery_fixtures").resolve()
    parent.mkdir(parents=True, exist_ok=True)
    return parent


class DiscoveryTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory(prefix="case-", dir=_fixture_parent())
        self.root = Path(temporary.name)

        def cleanup() -> None:
            temporary.cleanup()
            self.assertFalse(self.root.exists(), "discovery fixture cleanup failed")

        self.addCleanup(cleanup)
        self.scan, self.work_root = campaign_fixture.anchor_campaigns(self, self.root)
        self.scan.mkdir(parents=True)
        self.registry = self.root / "discovery.json"
        self.registry.write_text(json.dumps({
            "schema_version": 1,
            "kind": "reprose-discovery-roots",
            "subject_roots": [],
            "campaign_roots": [{"path": "generation/reprose/campaigns", "depth": 2}],
        }), encoding="utf-8", newline="\n")
        for name, value in (("REGISTRY_PATH", self.registry), ("TOOL_ROOT", self.root)):
            active = patch.object(discovery_roots, name, value)
            active.start()
            self.addCleanup(active.stop)

    def campaign(self, name: str, identifier: str | None = None) -> Path:
        root = self.scan / name
        root.mkdir()
        marker = root / "campaign.json"
        marker.write_text(json.dumps({"campaign_id": identifier or name}), encoding="utf-8", newline="\n")
        os.utime(marker, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
        return root

    def work(self, folder: Path) -> Path:
        """The work folder discovery hands the monitor for one campaign-files folder."""

        return self.work_root / folder.relative_to(self.scan)

    def register(self, identifier: str, name: str, shards: int | None = None) -> None:
        """Register one campaign in the campaign database beside the anchors, which discovery reads."""

        campaigns.register(identifier, name, "fixture", shards,
                           [(shard, "guide.md", None) for shard in range(shards or 1)])

    def inventory(self, **kwargs: Any) -> discovery_records.CampaignInventory:
        return discovery.discover_groups(tool_root=self.root, **kwargs)

    def entry_failure(self, name: str, error: Exception):
        original = guards.GuardedDirectory.entry_stat

        def inspect(guard, selected):
            if guard.path == self.scan and selected == name:
                raise error
            return original(guard, selected)

        return patch.object(guards.GuardedDirectory, "entry_stat", inspect)

    def test_inaccessible_entry_keeps_siblings_and_reports_full_path(self) -> None:
        before = self.campaign("a-readable")
        blocked = self.campaign("b-denied")
        after = self.campaign("c-readable")
        with self.entry_failure(blocked.name, PermissionError("access denied")):
            inventory = self.inventory()
        self.assertFalse(inventory.complete)
        self.assertEqual({root for group in inventory.groups for root in group.roots}, {self.work(before), self.work(after)})
        self.assertEqual(len(inventory.warnings), 1)
        self.assertIn(paths.shown_path(blocked), inventory.warnings[0])
        self.assertIn("inspect entry", inventory.warnings[0])

    def test_inaccessible_directory_acquisition_keeps_later_siblings(self) -> None:
        denied = self.campaign("a-denied")
        allowed = self.campaign("b-readable")
        original = guards.GuardedDirectory.subdirectory

        @contextmanager
        def acquire(guard, name, expected):
            if guard.path == self.scan and name == denied.name:
                raise PermissionError("directory access denied")
            with original(guard, name, expected) as child:
                yield child

        with patch.object(guards.GuardedDirectory, "subdirectory", acquire):
            inventory = self.inventory()
        self.assertEqual(inventory.groups[0].roots, (self.work(allowed),))
        self.assertIn("open directory", inventory.warnings[0])
        self.assertIn(paths.shown_path(denied), inventory.warnings[0])

    def test_partial_empty_inventory_is_not_a_clean_empty_inventory(self) -> None:
        blocked = self.campaign("denied")
        with self.entry_failure(blocked.name, PermissionError("access denied")):
            inventory = self.inventory()
        self.assertEqual(inventory.groups, ())
        self.assertFalse(inventory.complete)
        self.assertTrue(inventory.warnings)

    def test_clean_empty_inventory_is_complete(self) -> None:
        self.assertEqual(self.inventory(), discovery_records.CampaignInventory(()))

    def test_strict_consumers_still_refuse_permission_exclusions(self) -> None:
        blocked = self.campaign("denied")
        with self.entry_failure(blocked.name, PermissionError("access denied")):
            for method in (discovery.find_groups, discovery.find_campaigns, discovery.subject_states):
                with self.subTest(method=method.__name__), self.assertRaises(discovery_records.DiscoveryError):
                    method(tool_root=self.root)
            with self.assertRaises(discovery_roots.DiscoveryRootsError):
                discovery_roots.marker_paths(
                    discovery_roots.DiscoveryRoot(self.scan, "campaigns", 1), "campaign.json"
                )

    def test_final_guard_revalidation_failure_discards_accumulated_candidates(self) -> None:
        self.campaign("readable")
        original = guards.held_directory_guard

        @contextmanager
        def revalidate(root, components, expected=None):
            with original(root, components, expected) as held:
                yield held
            if root == self.scan:
                raise ControllerError("held directory no longer matches its lexical path")

        with patch.object(guards, "held_directory_guard", revalidate):
            with self.assertRaisesRegex(discovery_records.DiscoveryError, "no longer matches"):
                self.inventory()

    def test_cleanup_failures_remain_fatal(self) -> None:
        blocked = self.campaign("denied")
        for error in (GuardCleanupError("cleanup unproven"), PermissionError("access denied")):
            if isinstance(error, PermissionError):
                error.add_note("guarded entry cleanup failed")
            with self.subTest(error=type(error).__name__), self.entry_failure(blocked.name, error):
                with self.assertRaises(discovery_records.DiscoveryError):
                    self.inventory()

    def test_child_exit_permission_failure_is_not_an_acquisition_exclusion(self) -> None:
        self.campaign("readable")
        original = guards.GuardedDirectory.subdirectory

        @contextmanager
        def failing_exit(guard, name, expected):
            with original(guard, name, expected) as child:
                yield child
            if guard.path == self.scan:
                raise PermissionError("child close failed")

        with patch.object(guards.GuardedDirectory, "subdirectory", failing_exit):
            with self.assertRaisesRegex(discovery_records.DiscoveryError, "child close failed"):
                self.inventory()

    def test_marker_read_failures_are_not_silently_skipped(self) -> None:
        self.campaign("readable")
        original = guards.GuardedDirectory.binary_reader

        @contextmanager
        def fail_read(guard, name, expected, *, label):
            if name == "campaign.json":
                raise PermissionError("marker access denied")
            with original(guard, name, expected, label=label) as handle:
                yield handle

        with patch.object(guards.GuardedDirectory, "binary_reader", fail_read):
            with self.assertRaisesRegex(discovery_records.DiscoveryError, "marker access denied"):
                self.inventory()

    def test_redirected_marker_is_refused(self) -> None:
        self.campaign("readable")
        original = guards.GuardedDirectory.entry_stat

        def redirected(guard, name):
            if name == "campaign.json":
                return SimpleNamespace(st_mode=stat.S_IFLNK, st_file_attributes=0)
            return original(guard, name)

        with patch.object(guards.GuardedDirectory, "entry_stat", redirected):
            with self.assertRaisesRegex(discovery_records.DiscoveryError, "marker is redirected"):
                self.inventory()

    def test_bounds_are_not_partial_success(self) -> None:
        self.campaign("a-readable")
        self.campaign("b-readable")
        for module, name in ((discovery_records, "MAX_MARKER_SCAN_ENTRIES"), (discovery_records, "MAX_MARKER_FILES"),
                             (discovery, "MAX_CAMPAIGN_CANDIDATES")):
            with self.subTest(bound=name), patch.object(module, name, 1):
                with self.assertRaises(discovery_records.DiscoveryError):
                    self.inventory(limit=1)

    def test_malformed_discovery_registry_is_refused(self) -> None:
        self.registry.write_text("not JSON", encoding="utf-8", newline="\n")
        with self.assertRaisesRegex(discovery_records.DiscoveryError, "cannot load discovery roots"):
            self.inventory()

    def test_an_unreadable_campaign_database_is_refused_with_or_without_markers(self) -> None:
        database = self.root / "db" / "reprose.db"
        database.parent.mkdir()
        database.write_bytes(b"not a campaign database " * 8)
        for marked in (False, True):
            if marked:
                self.campaign("readable")
            for method in (discovery.discover_groups, discovery.find_groups):
                with self.subTest(marked=marked, method=method.__name__):
                    with self.assertRaises(discovery_records.DiscoveryError):
                        method(tool_root=self.root)

    def test_group_limit_follows_grouping_and_database_roots_are_deduplicated(self) -> None:
        first = self.campaign("202609291200_alpha_same_group", "same")
        self.campaign("202609291201_bravo_other_group", "other")
        last = self.campaign("202609291202_charlie_same_group", "same")
        self.register(first.name, "alpha_same_group")
        inventory = self.inventory(limit=1)
        self.assertTrue(inventory.complete)
        self.assertEqual(len(inventory.groups), 1)
        self.assertEqual(inventory.groups[0].roots, (self.work(first), self.work(last)))

    def test_shard_folders_are_found_at_depth_two_and_database_shards_are_deduplicated(self) -> None:
        identifier = "202609291203_delta_shard_group"
        shards = []
        for index in range(2):
            shard = self.scan / identifier / f"shard-{index}"
            shard.mkdir(parents=True)
            marker = shard / "campaign.json"
            marker.write_text(json.dumps({"campaign_id": identifier}), encoding="utf-8", newline="\n")
            os.utime(marker, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
            shards.append(shard)
        self.register(identifier, "delta_shard_group", 2)
        inventory = self.inventory()
        self.assertTrue(inventory.complete)
        [group] = inventory.groups
        self.assertEqual(group.identifier, identifier)
        self.assertEqual(group.roots, tuple(self.work(shard) for shard in shards))

    def test_renamed_row_names_the_group_and_keeps_its_id_and_work_folder(self) -> None:
        identifier = "202609291204_echo_rename_group"
        folder = self.campaign(identifier)
        self.register(identifier, "old_label_words")
        campaigns.rename(identifier, "fresh_label_words")
        [group] = self.inventory().groups
        self.assertEqual((group.identifier, group.roots), (identifier, (self.work(folder),)))
        self.assertEqual(group.label, f"fresh_label_words ({identifier})")
        self.assertNotIn("old_label_words", group.label)

    def test_deleted_and_folderless_registrations_add_no_campaign(self) -> None:
        kept = self.campaign("202609291205_foxtrot_kept_group")
        self.register("202609291206_golf_gone_group", "golf_gone_group")
        campaigns.delete("202609291206_golf_gone_group")
        self.register("202609291207_hotel_absent_group", "hotel_absent_group")
        inventory = self.inventory()
        self.assertTrue(inventory.complete)
        self.assertEqual([group.roots for group in inventory.groups], [(self.work(kept),)])

    def test_warning_details_are_not_truncated_or_control_interpreted(self) -> None:
        blocked = self.campaign("denied")
        message = "prefix " + "x" * 400 + "\nlast detail"
        with self.entry_failure(blocked.name, PermissionError(message)):
            warning = self.inventory().warnings[0]
        self.assertIn(paths.shown_path(blocked), warning)
        self.assertTrue(warning.endswith("?last detail"))
        self.assertNotIn("\n", warning)


class _Picker:
    def __init__(self):
        self.items = []
        self.index = 0

    def blockSignals(self, blocked):
        self.blocked = blocked

    def clear(self):
        self.items.clear()

    def addItem(self, label, value):
        self.items.append((label, value))

    def findData(self, value):
        return next((index for index, row in enumerate(self.items) if row[1] == value), -1)

    def setCurrentIndex(self, index):
        self.index = index

    def currentData(self):
        return self.items[self.index][1]

    def count(self):
        return len(self.items)


@unittest.skipUnless(os.name == "nt", "native Windows cleanup classification")
class WindowsCleanupTests(unittest.TestCase):
    def test_close_interruption_is_not_demoted_to_a_retryable_exception(self) -> None:
        from kaizen_components.reprose_engine.monitor import windows_directory_io as native
        def close(handle):
            raise KeyboardInterrupt("interrupted")
        with self.assertRaises(KeyboardInterrupt):
            native._close_native(123, close=close)

    def test_native_close_denial_is_typed_cleanup_failure(self) -> None:
        from kaizen_components.reprose_engine.monitor import windows_directory_io as native

        with patch.object(native.ctypes, "get_last_error", return_value=5):
            with self.assertRaises(GuardCleanupError) as caught:
                native._close_native(123, close=lambda handle: False)
        self.assertIsInstance(caught.exception.__cause__, PermissionError)
        self.assertTrue(caught.exception.cleanup_unproven)
        self.assertFalse(caught.exception.retryable)

    def test_close_callable_failure_is_typed_cleanup_failure(self) -> None:
        from kaizen_components.reprose_engine.monitor import windows_directory_io as native

        error = PermissionError("close invocation failed")

        def close(handle):
            raise error

        with self.assertRaises(GuardCleanupError) as caught:
            native._close_native(123, close=close)
        self.assertIs(caught.exception.__cause__, error)


class _Details:
    def __init__(self):
        self.text = ""
        self.visible = False

    def clear(self):
        self.text = ""

    def setPlainText(self, text):
        self.text = text

    def setVisible(self, visible):
        self.visible = visible


class PickerTests(unittest.TestCase):
    def setUp(self) -> None:
        # A stand-in for the monitor window, holding what the picker's actions read and set.
        self.window: Any = SimpleNamespace(
            found_campaigns=_Picker(), discovery_details=_Details(), _discovery_notice=None,
            _action_notice=None, _closing=False, refresh=lambda: None,
            _action_worker=SimpleNamespace(generation=3, sequence=7),
        )
        self.window._show_found_campaigns = lambda *args, **kwargs: (
            monitor_actions.MonitorActions._show_found_campaigns(self.window, *args, **kwargs)
        )
        self.group = discovery_records.CampaignGroup("test", (Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"]) / "test-campaign",), "test")

    def deliver(self, inventory, **kwargs):
        arguments = {"generation": 3, "sequence": 7, "kind": "discover", "value": (None, inventory)}
        arguments.update(kwargs)
        monitor_actions.MonitorActions._action_finished(self.window, ActionResult(**arguments))

    def test_partial_picker_retains_every_warning_and_selectable_campaign(self) -> None:
        inventory = discovery_records.CampaignInventory(
            (self.group,), ("first excluded path", "second excluded path", "first excluded path"), False
        )
        self.deliver(inventory)
        self.assertIn("incomplete", self.window._discovery_notice)
        self.assertIn(str(self.group.roots[0]), [value for _label, value in self.window.found_campaigns.items])
        self.assertTrue(self.window.discovery_details.visible)
        self.assertEqual(self.window.discovery_details.text.count("first excluded path"), 1)
        self.assertIn("second excluded path", self.window.discovery_details.text)

    def test_zero_row_partial_picker_still_shows_discovery_health(self) -> None:
        self.deliver(discovery_records.CampaignInventory((), ("excluded path",), False))
        self.assertIn("incomplete", self.window.discovery_details.text)
        self.assertIn("excluded path", self.window.discovery_details.text)
        self.assertEqual(len(self.window.found_campaigns.items), 2)

    def test_clean_rescan_clears_warning_details(self) -> None:
        self.deliver(discovery_records.CampaignInventory((), ("excluded path",), False))
        self.deliver(discovery_records.CampaignInventory((self.group,)))
        self.assertIsNone(self.window._discovery_notice)
        self.assertFalse(self.window.discovery_details.visible)
        self.assertEqual(self.window.discovery_details.text, "")

    def test_fatal_discovery_failure_is_not_shown_as_empty_success(self) -> None:
        self.deliver(None, error=ControllerError("unsafe root"))
        self.assertTrue(self.window.discovery_details.visible)
        self.assertIn("unsafe root", self.window.discovery_details.text)
        self.assertIn("failed", self.window._discovery_notice)

    def test_stale_deliveries_cannot_replace_current_inventory(self) -> None:
        self.deliver(discovery_records.CampaignInventory((self.group,)))
        expected = list(self.window.found_campaigns.items)
        for changes in ({"generation": 2}, {"sequence": 6}, {"kind": "other"}):
            with self.subTest(changes=changes):
                self.deliver(discovery_records.CampaignInventory((), ("stale warning",), False), **changes)
                self.assertEqual(self.window.found_campaigns.items, expected)
                self.assertFalse(self.window.discovery_details.visible)
        self.window._closing = True
        self.deliver(discovery_records.CampaignInventory(()))
        self.assertEqual(self.window.found_campaigns.items, expected)

    def test_picker_requests_health_bearing_discovery(self) -> None:
        inventory = discovery_records.CampaignInventory((self.group,), ("excluded path",), False)
        requests = []
        self.window._action_worker.request = lambda kind, action: requests.append((kind, action)) or 8
        with patch.object(monitor_actions, "discover_groups", return_value=inventory):
            monitor_actions.MonitorActions._load_found_campaigns(self.window)
            self.assertEqual(requests[0][0], "discover")
            self.assertEqual(requests[0][1](), (None, inventory))


if __name__ == "__main__":
    unittest.main(verbosity=2)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.reprose_engine.monitor.campaign_discovery_records",
                 "kaizen_components.reprose_engine.monitor.controller_publication_guard",
                 "kaizen_components.reprose_engine.monitor.windows_directory_io"],
}
