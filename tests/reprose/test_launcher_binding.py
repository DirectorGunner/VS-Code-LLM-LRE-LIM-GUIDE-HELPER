"""Detached-launch binding across the Windows virtual-environment redirector, and adoption of a launched process by
the controller row it joined."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from tests.reprose import campaign_fixture
from kaizen_components.reprose_engine.controllers import launcher, launcher_binding as binding, launcher_rollback
from kaizen_components.reprose_engine.controllers import launcher_process
from kaizen_components.reprose_engine.controllers import launcher_reconciliation as reconciliation
from kaizen_components.reprose_engine.controllers import launcher_recovery as recovery
from kaizen_components.reprose_engine.database import campaigns as campaign_rows, controllers as controller_rows
from kaizen_components.reprose_engine.monitor.controller_bounds import ControllerError


ROOT = Path(__file__).resolve().parents[2]
IDENTIFIER = "20260924T020000-" + "a" * 32
TOKEN = "b" * 32
STAMP = "2026-09-24T02:00:00+00:00"


def identity(pid: int, birth: int = 100) -> dict:
    return {"state": "ok", "pid": pid, "creation_time_100ns": birth,
            "image_path": str(ROOT / "fixture-python.exe")}


@unittest.skipUnless(os.name == "nt", "Windows detached launcher identity binding")
class LauncherBindingTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        pair = campaign_fixture.allocate(self, self.temporary.name)
        campaign_rows.register(pair.campaign_id, campaign_fixture.NAME, "fixture", None, [(0, "guide.md", None)])
        self.campaign_id = pair.campaign_id
        self.root = pair.work_folder
        self.campaign_file = pair.campaign_folder / "campaign.json"
        self.directory = self.root / "process" / "controllers"
        self.directory.mkdir(parents=True)
        self.path = self.directory / f"launcher-recovery-{IDENTIFIER}.json"
        self.row = {"index": 1, "pid": 101, "birth_identity": identity(101),
                    "process_group": None, "activated": True, "log_path": str(self.directory / "controller.log"),
                    "launch_token": TOKEN}
        self.payload = {"schema": recovery.RECOVERY_SCHEMA, "kind": recovery.RECOVERY_KIND,
                        "platform": "windows", "launch_id": IDENTIFIER, "controllers": [self.row]}
        self.save()
        self.envelope = f"{IDENTIFIER}:1:{TOKEN}"
        self.environment = patch.dict(os.environ)
        self.environment.start()
        self.addCleanup(self.environment.stop)
        captured = patch.object(binding, "_CAPTURED", None)
        captured.start()
        self.addCleanup(captured.stop)
        os.environ.pop(binding.ENVIRONMENT_KEY, None)

    def save(self):
        self.path.write_text(json.dumps(self.payload), encoding="utf-8")

    def capture(self, *, pid=202, parent=101, parent_identity=None):
        os.environ[binding.ENVIRONMENT_KEY] = self.envelope
        with patch.object(binding.os, "getpid", return_value=pid), \
                patch.object(binding.os, "getppid", return_value=parent):
            with patch.object(binding.process_identity, "capture_identity",
                              return_value=parent_identity or identity(parent)):
                evidence = binding.capture(self.root, identity(pid))
        assert evidence is not None
        return evidence

    def join(self, evidence, *, pid=202):
        """The controller row of process ``pid`` on this campaign, carrying ``evidence`` as its launch binding."""

        return controller_rows.join(f"codex-{pid}", self.campaign_id, harness="codex", pid=pid, workers=1,
                                    process_identity=identity(pid), launcher_binding=evidence,
                                    max_total_workers=8, stale_seconds=60.0)

    def adopt(self):
        return launcher_process._controller_adoptions(
            self.directory, [self.row], windows=True, launch_id=IDENTIFIER)

    def test_redirector_parent_is_bound_to_actual_controller_and_consumed_once(self):
        evidence = self.capture()
        self.assertEqual(evidence["relationship"], "parent")
        self.assertEqual(evidence["root_identity"], identity(101))
        self.assertEqual(evidence["controller_identity"], identity(202))
        self.assertNotIn(binding.ENVIRONMENT_KEY, os.environ)
        with patch.object(binding.os, "getpid", return_value=202):
            following_pass = binding.capture(self.root, identity(202))
            self.assertEqual(following_pass, evidence)
            assert following_pass is not None
            following_pass["root_identity"]["creation_time_100ns"] = 999
            self.assertEqual(binding.capture(self.root, identity(202)), evidence)
            self.assertIsNone(binding.capture(self.root / "another-campaign", identity(202)))
            self.assertIsNone(binding.capture(self.root, identity(202, birth=999)))
        self.assertTrue(binding.matches(evidence, IDENTIFIER, self.row, identity(202)))

    def test_direct_controller_binding_does_not_capture_parent(self):
        os.environ[binding.ENVIRONMENT_KEY] = self.envelope
        with patch.object(binding.os, "getpid", return_value=101):
            with patch.object(binding.process_identity, "capture_identity",
                              side_effect=AssertionError("no parent probe")):
                evidence = binding.capture(self.root, identity(101))
        assert evidence is not None
        self.assertEqual(evidence["relationship"], "self")

    def test_parent_birth_mismatch_or_missing_identity_cannot_bind(self):
        for current in (identity(101, birth=999), {"state": "unavailable", "reason": "access_denied"}):
            with self.subTest(current=current), self.assertRaisesRegex(ControllerError, "exact launch root"):
                self.capture(parent_identity=current)
        with self.assertRaisesRegex(ControllerError, "exact launch root"):
            self.capture(parent=303)

    def test_wrong_journal_token_or_activation_cannot_bind(self):
        for field, value in (("launch_token", "c" * 32), ("activated", False)):
            with self.subTest(field=field):
                original = self.row[field]
                self.row[field] = value
                self.save()
                with self.assertRaises(ControllerError):
                    self.capture()
                self.row[field] = original

    def test_routing_token_is_bounded_and_cannot_escape_campaign(self):
        for envelope in ("../bad:1:" + TOKEN, f"{IDENTIFIER}:65:{TOKEN}", "x" * 129, ""):
            os.environ[binding.ENVIRONMENT_KEY] = envelope
            with self.subTest(envelope=envelope), self.assertRaisesRegex(ControllerError, "malformed"):
                binding.capture(self.root, identity(202))
            self.assertNotIn(binding.ENVIRONMENT_KEY, os.environ)

    def test_overlong_or_wrong_campaign_journal_cannot_bind(self):
        self.path.write_bytes(b" " * (binding.MAX_JOURNAL_BYTES + 1))
        with self.assertRaisesRegex(ControllerError, "byte bound"):
            self.capture()
        self.save()
        other = self.root / "other"
        other.mkdir()
        os.environ[binding.ENVIRONMENT_KEY] = self.envelope
        with patch.object(binding.os, "getpid", return_value=202), self.assertRaises(ControllerError):
            binding.capture(other, identity(202))

    def refused_opens(self, refusals):
        """Path.open refusing the journal's opens named in ``refusals`` (open number to winerror, None for a
        refusal without one); every other open passes, and the journal's opens are counted in ``self.opens``."""

        original, self.opens = Path.open, 0

        def opened(path, *args, **kwargs):
            if path == self.path:
                self.opens += 1
                if self.opens > 8:
                    raise AssertionError("the journal read retried past its deadline")
                if self.opens in refusals:
                    failure = PermissionError("journal being replaced")
                    failure.winerror = refusals[self.opens]
                    raise failure
            return original(path, *args, **kwargs)

        return patch.object(Path, "open", opened)

    def test_a_capture_reads_the_journal_through_sharing_refusals_of_both_reads(self):
        # The row read opens the journal first and second, the commit wait third and fourth.
        with self.refused_opens({1: 32, 3: 33}), patch.object(binding.time, "sleep") as slept:
            evidence = self.capture()
        assert evidence is not None
        self.assertEqual((evidence["relationship"], evidence["controller_identity"]), ("parent", identity(202)))
        self.assertEqual((self.opens, slept.call_count), (4, 2))

    def test_a_lasting_or_foreign_journal_refusal_stops_the_capture(self):
        clock = iter(range(0, 1000, 2))
        with self.refused_opens({number: 5 for number in range(1, 9)}), patch.object(binding.time, "sleep"), \
                patch.object(binding.time, "monotonic", side_effect=lambda: next(clock)):
            with self.assertRaisesRegex(ControllerError, "binding failed: .*journal being replaced"):
                self.capture()
        self.assertEqual(self.opens, 2)
        with self.refused_opens({1: None}), patch.object(binding.time, "sleep") as slept:
            with self.assertRaisesRegex(ControllerError, "binding failed: .*journal being replaced"):
                self.capture()
        self.assertEqual((self.opens, slept.call_count), (1, 0))

    def test_adoption_binds_the_redirector_root_to_the_row_its_child_joined(self):
        evidence = self.capture()
        joined = self.join(evidence)
        adopted = self.adopt()
        assert adopted is not None
        self.assertEqual(len(adopted), 1)
        self.assertEqual(adopted[0]["pid"], 101)
        self.assertEqual((adopted[0]["controller_id"], adopted[0]["started_at"]), ("codex-202", joined["started_at"]))
        self.assertEqual(adopted[0]["birth_identity"], identity(202))
        self.assertEqual(adopted[0]["launcher_binding"], evidence)

    def test_adoption_rejects_missing_or_changed_token_root_child_and_launch(self):
        original = self.capture()
        for key, value in (("token", "c" * 32), ("root_identity", identity(101, 999)),
                           ("controller_identity", identity(202, 999)), ("launch_id", "wrong"),
                           ("relationship", "self"), ("index", True)):
            with self.subTest(key=key):
                evidence = {**original, key: value}
                self.join(evidence)
                self.assertIsNone(self.adopt())
        self.join(None)
        self.assertIsNone(self.adopt())

    def test_an_entry_without_a_token_is_adopted_by_its_own_process_row(self):
        self.row.pop("launch_token")
        self.join(None, pid=202)
        self.assertIsNone(self.adopt())
        self.join(None, pid=101)
        adopted = self.adopt()
        assert adopted is not None
        self.assertEqual((adopted[0]["controller_id"], adopted[0]["birth_identity"]), ("codex-101", identity(101)))
        self.assertNotIn("launcher_binding", adopted[0])

    def test_prepare_replaces_inherited_token_with_journal_bound_unique_token(self):
        journal = recovery.LaunchJournal.create(self.directory, recovery.launch_id(), windows=True,
                                                creator_identity=identity(303))
        journal.prepare_controller(1, self.directory / "log", activated=False)
        environment = {binding.ENVIRONMENT_KEY: "inherited", "KEEP": "unchanged"}
        binding.prepare(environment, journal, 1)
        token = journal.payload["controllers"][0]["launch_token"]
        self.assertEqual(environment[binding.ENVIRONMENT_KEY], f"{journal.payload['launch_id']}:1:{token}")
        self.assertEqual(environment["KEEP"], "unchanged")
        self.assertEqual(json.loads(journal.path.read_text())["controllers"][0]["launch_token"], token)
        binding.prepare(environment, None, 1)
        self.assertNotIn(binding.ENVIRONMENT_KEY, environment)

    def test_same_second_launches_have_distinct_console_paths(self):
        campaign = self.campaign_file
        campaign.write_text("{}", encoding="utf-8")
        identifiers = ["20260924T020000-" + character * 32 for character in ("a", "b")]
        with patch.object(recovery, "launch_id", side_effect=identifiers):
            with patch.object(reconciliation, "check_admission"), \
                    patch.object(launcher, "resolve_workers", return_value=1):
                previews = [launcher.launch(campaign, controllers=1, provider="codex", dry_run=True)
                            for _ in identifiers]
        paths = [Path(rows[0]["log"]) for rows in previews]
        self.assertNotEqual(paths[0], paths[1])
        self.assertEqual([path.name for path in paths],
                         [f"controller-{identifier}-1.log" for identifier in identifiers])
        self.assertTrue(all(not path.exists() for path in paths))

    def test_native_redirector_child_joins_a_row_with_its_exact_binding_without_provider(self):
        self.path.unlink()
        script = self.root / "child.py"
        script.write_text(
            "import os, sys\n"
            "from pathlib import Path\n"
            f"sys.path.insert(0, {str(ROOT)!r})\n"
            + campaign_fixture.child_anchors(self.temporary.name) +
            "from kaizen_components import process_identity\n"
            "from kaizen_components.reprose_engine import campaign_layout\n"
            "from kaizen_components.reprose_engine.controllers import launcher_binding\n"
            "from kaizen_components.reprose_engine.database import controllers\n"
            "root = Path(sys.argv[1])\n"
            "identity = process_identity.capture_identity(os.getpid())\n"
            "evidence = launcher_binding.capture(root, identity)\n"
            "controllers.join('codex-' + str(os.getpid()), campaign_layout.campaign_id(root), harness='codex',\n"
            "                 pid=os.getpid(), workers=1, process_identity=identity, launcher_binding=evidence,\n"
            "                 max_total_workers=8, stale_seconds=60.0)\n",
            encoding="utf-8",
        )
        journal = recovery.LaunchJournal.create(
            self.directory, recovery.launch_id(), windows=True,
            creator_identity=launcher._capture_birth_identity(os.getpid()),
        )
        started = []
        controller = launcher._spawn([sys.executable, "-B", str(script), str(self.root)],
                                     self.directory / "native.log", started, journal, 1)
        process = controller.process
        assert process is not None
        try:
            launcher._activate(controller, lambda: journal.record_activation(1))
            journal.record_launch_complete()
            self.assertEqual(process.wait(timeout=30), 0,
                             (self.directory / "native.log").read_text(encoding="utf-8"))
            row = journal.payload["controllers"][0]
            adopted = launcher_process._controller_adoptions(
                self.directory, [row], windows=True, launch_id=journal.payload["launch_id"])
            assert adopted is not None
            actual = adopted[0]["birth_identity"]
            if sys.prefix != sys.base_prefix:
                self.assertNotEqual(actual["pid"], controller.pid)
                self.assertEqual(adopted[0]["launcher_binding"]["relationship"], "parent")
            self.assertEqual(adopted[0]["controller_id"], f"codex-{actual['pid']}")
            self.assertTrue(binding.matches(adopted[0]["launcher_binding"], journal.payload["launch_id"], row, actual))
            self.assertEqual(process.poll(), 0)
            proof_options = {
                "windows": True,
                "read_table": lambda: self.fail("binding adoption needs no PID-table inference"),
                "capture_identity": lambda pid: self.fail("binding adoption needs no stale-PID probe"),
            }
            before = journal.path.read_bytes()
            receipt_path = self.directory / "launcher-receipts" / journal.path.name
            reconciliation.check_admission(self.directory, **proof_options)
            self.assertEqual(journal.path.read_bytes(), before)
            self.assertFalse(receipt_path.exists())
            reconciliation.reconcile_admission(self.directory, **proof_options)
            self.assertFalse(journal.path.exists())
            receipt = json.loads(receipt_path.read_bytes())
            self.assertEqual(receipt["source"], json.loads(before))
            proof = receipt["terminal"]["proof"]
            self.assertEqual(proof["kind"], "controller-adoption")
            self.assertEqual(proof["controllers"][0], adopted[0])
            self.assertEqual(proof["controllers"][0]["launcher_binding"]["token"], row["launch_token"])
            campaign = self.campaign_file
            campaign.write_text("{}", encoding="utf-8")
            with patch.object(launcher, "_spawn") as spawn:
                preview = launcher.launch(campaign, controllers=1, provider="codex", workers=1, dry_run=True)
                spawn.assert_not_called()
            self.assertEqual(len(preview), 1)
            self.assertIsNone(preview[0]["pid"])
        finally:
            if process.poll() is None:
                launcher_rollback._rollback_started(started)

    def test_terminal_adoption_cannot_omit_binding_for_token_bearing_root(self):
        self.payload.update(creator=identity(303), created_at=STAMP, launch_complete_at=STAMP,
                            status="adoption-proven")
        self.payload["proof"] = {
            "kind": "controller-adoption", "at": STAMP, "pids": [101], "process_groups": [],
            "controllers": [{"index": 1, "pid": 101, "controller_id": "codex-101", "started_at": 1758679200.0,
                             "birth_identity": identity(101)}],
        }
        self.save()
        before = self.path.read_bytes()
        with self.assertRaisesRegex(recovery.RecoveryAdmissionError, "adoption proof is malformed"):
            reconciliation.reconcile_admission(
                self.directory, windows=True, read_table=lambda: {},
                capture_identity=lambda pid: self.fail("invalid terminal proof must not probe PIDs"),
            )
        self.assertEqual(self.path.read_bytes(), before)
        self.assertFalse((self.directory / "launcher-receipts").exists())


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "subprocess",
    "subjects": [
        "kaizen_components.reprose_engine.controllers.launcher",
        "kaizen_components.reprose_engine.controllers.launcher_rollback",
        "kaizen_components.reprose_engine.controllers.launcher_binding",
        "kaizen_components.reprose_engine.controllers.launcher_process",
        "kaizen_components.reprose_engine.controllers.launcher_recovery",
        "kaizen_components.reprose_engine.controllers.launcher_reconciliation",
        "kaizen_components.reprose_engine.monitor.controller_bounds",
    ],
}


if __name__ == "__main__":
    unittest.main()
