"""Public launch recovery checks and repairs never admit model work."""

from __future__ import annotations

import tempfile
import unittest
from unittest.mock import patch

from tests.reprose import campaign_fixture, test_settings
from kaizen_components import paths
from kaizen_components.denials import KaizenDenied
from kaizen_components.reprose_engine import settings
from kaizen_components.reprose_engine.controllers import cooperative_loop, harness_identity, launcher
from kaizen_components.savmi import catalogue
from kaizen_components.manage import command_doc
from kaizen_components.manage import engine_service
from kaizen_components.savmi import help_text
from kaizen_components.savmi import parser
from kaizen_components.savmi.contract import BOOLEAN_FLAGS, LEAVES


class RecoveryActionTests(unittest.TestCase):
    def setUp(self) -> None:
        base = test_settings.WORK_ROOT
        existed = base.exists()
        base.mkdir(parents=True, exist_ok=True)
        if not existed:
            self.addCleanup(base.rmdir)
        temporary = tempfile.TemporaryDirectory(prefix="launch recovery ", dir=base)
        self.addCleanup(temporary.cleanup)
        pair = campaign_fixture.allocate(self, temporary.name)
        self.root = pair.work_folder
        self.campaign = pair.campaign_folder / "campaign.json"
        self.campaign.write_text("{}\n", encoding="utf-8")
        self.patch(catalogue, "pack_name", return_value="english")
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        for target, name in ((settings, "load_settings"), (harness_identity, "detect"),
                             (cooperative_loop, "join_campaign"), (launcher, "_spawn")):
            self.patch(target, name, side_effect=AssertionError("recovery must not admit model work"))

    def patch(self, target, name, **kwargs):
        replacement = patch.object(target, name, **kwargs)
        self.addCleanup(replacement.stop)
        return replacement.start()

    def invoke(self, *arguments):
        invocation = parser.parse(["manage", "engines", "reprose", *arguments])
        return engine_service._engine(invocation.leaf, invocation.leaf.verb, invocation.options)

    def recover(self, *arguments):
        return self.invoke("--recover_launches", str(self.root), *arguments)

    def snapshot(self):
        return {path.relative_to(self.root).as_posix(): path.read_bytes() if path.is_file() else None
                for path in self.root.rglob("*")}

    def test_recovery_delegates_to_actual_gate_without_provider(self):
        reconcile = self.patch(launcher, "reconcile_launches")
        check = self.patch(launcher, "check_recovery")
        result = self.recover("--output_json")
        reconcile.assert_called_once_with(self.campaign)
        check.assert_not_called()
        self.assertEqual(result["status"], "RECOVERED")
        self.assertEqual(result["retired_receipts"], [])
        self.assertEqual(result["launch_recovery"], "reconciled without launching")

    def test_preview_delegates_to_pure_gate(self):
        reconcile = self.patch(launcher, "reconcile_launches")
        check = self.patch(launcher, "check_recovery")
        result = self.invoke("--recover_launches", str(self.campaign), "--dry_run")
        check.assert_called_once_with(self.campaign)
        reconcile.assert_not_called()
        self.assertEqual(result["status"], "PREVIEW")
        self.assertEqual(result["launch_recovery"], "checked without changes")

    def test_real_preview_creates_no_locks_or_files(self):
        before = self.snapshot()
        result = self.recover("--dry_run", "--output_json")
        self.assertEqual(result["status"], "PREVIEW")
        self.assertEqual(before, self.snapshot())
        self.assertEqual(result["journals_checked"], 0)

    def test_missing_campaign_is_actionable_without_reconciliation(self):
        reconcile = self.patch(launcher, "reconcile_launches")
        for selected in (self.root / "missing", self.root / "missing.json"):
            with self.subTest(selected=selected), self.assertRaises(KaizenDenied) as denied:
                self.invoke("--recover_launches", str(selected))
            self.assertEqual(denied.exception.code, "DENIED_ENGINE_CAMPAIGN")
            self.assertIn("--recover_launches", denied.exception.fields["required_action"])
        reconcile.assert_not_called()

    def test_malformed_record_is_denied_unchanged_in_preview_and_repair(self):
        directory = self.root / "process" / "controllers"
        directory.mkdir(parents=True)
        journal = directory / "launcher-recovery-unreadable.json"
        journal.write_bytes(b"not-json")
        before = self.snapshot()
        findings = []
        for arguments in (("--dry_run",), ()):
            with self.subTest(arguments=arguments), self.assertRaises(KaizenDenied) as denied:
                self.recover(*arguments)
            self.assertEqual(denied.exception.code, "DENIED_ENGINE_LAUNCH")
            self.assertEqual(journal.read_bytes(), b"not-json")
            findings.append(denied.exception.fields["recovery_findings"])
            if arguments:
                self.assertEqual(before, self.snapshot())
        self.assertEqual(findings[0], findings[1])
        self.assertEqual(findings[0][0]["journal"], paths.shown_path(journal))

    def test_recovery_error_preserves_findings_and_required_action(self):
        finding = {"journal": "fixture.json", "pids": [123], "problem": "ownership is unproven"}
        error = launcher.launcher_recovery.RecoveryAdmissionError("fixture failure", findings=[finding])
        self.patch(launcher, "reconcile_launches", side_effect=error)
        with self.assertRaises(KaizenDenied) as denied:
            self.recover()
        self.assertEqual(denied.exception.fields["recovery_findings"], [finding])
        self.assertEqual(denied.exception.fields["required_action"], error.required_action)

    def test_execution_and_unrelated_companions_are_rejected(self):
        reconcile = self.patch(launcher, "reconcile_launches")
        for arguments in (("--provider", "codex"), ("--workers", "1"), ("--background",),
                          ("--controllers", "2"), ("--max_files", "5"), ("--limit", "1"),
                          ("--input_dir", str(self.root)), ("--mode", "span")):
            with self.subTest(arguments=arguments), self.assertRaises(KaizenDenied) as denied:
                self.recover(*arguments)
            self.assertEqual(denied.exception.code, "DENIED_ENGINE_COMPANION")
        reconcile.assert_not_called()

    def test_recovery_is_exclusive_with_other_actions(self):
        reconcile = self.patch(launcher, "reconcile_launches")
        for arguments in (("--campaign", str(self.root)), ("--list_campaigns",),
                          ("--shutdown", str(self.root)), ("--stop", str(self.root))):
            with self.subTest(arguments=arguments), self.assertRaises(KaizenDenied) as denied:
                self.recover(*arguments)
            self.assertEqual(denied.exception.code, "DENIED_ENGINE_ACTION")
            self.assertIn("--recover_launches", denied.exception.fields["available"])
        reconcile.assert_not_called()

    def test_recovery_requires_a_value_and_help_documents_both_modes(self):
        leaf = LEAVES[("manage", "engines", "reprose")]
        self.assertIn("--recover_launches", leaf.flags)
        self.assertNotIn("--recover_launches", BOOLEAN_FLAGS)
        with self.assertRaises(KaizenDenied):
            self.invoke("--recover_launches", "--output_json")
        rendered = help_text.render("manage", "engines", "reprose")
        self.assertIn('--recover_launches "$reproseCampaign" --dry_run --output_json', rendered)
        self.assertIn('--recover_launches "$reproseCampaign" --output_json', rendered)
        self.assertIn("retired_receipts", rendered)
        pages = command_doc.render_tree()
        reprose = next(text for path, text in pages.items() if path.endswith("CLI_MANAGE_engines_reprose.md"))
        self.assertIn("--recover_launches", reprose)
        self.assertIn("DENIED_ENGINE_LAUNCH", reprose)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": [
        "kaizen_components.manage.command_doc",
        "kaizen_components.manage.engine_service",
        "kaizen_components.reprose_engine.controllers.cooperative_loop",
        "kaizen_components.reprose_engine.controllers.harness_identity",
        "kaizen_components.reprose_engine.controllers.launcher",
        "kaizen_components.reprose_engine.settings",
        "kaizen_components.savmi.contract",
        "kaizen_components.savmi.help_text",
        "kaizen_components.savmi.parser",
    ],
}


if __name__ == "__main__":
    unittest.main()
