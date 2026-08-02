"""Static test mixins for skill_management."""

from __future__ import annotations

from tests._skill_management_support import (
    Path,
    REPO_ROOT,
    SCRIPT,
    SkillManagementError,
    apply_link_plan,
    apply_policy_plan,
    build_link_plan,
    build_policy_plan,
    build_policy_restore_plan,
    json,
    mock,
    policy_module,
    policy_status,
    restore_policy,
    subprocess,
    sys,
    write_leaf,
)
class PolicyTestPart1:
    def setUp(self) -> None:
        super().setUp()
        write_leaf(self.store, "alpha")
        links = build_link_plan(self.project, self.store, ("claude",), ("alpha",))
        apply_link_plan(self.project, self.store, ("claude",), ("alpha",), confirm_plan=links["plan_sha256"])
        self._allocation_sequence = 0
        work_root = self.project / "AI" / "work"
        work_root.mkdir(parents=True)
        for patcher in (
            mock.patch.object(policy_module, "REPO_ROOT", self.project),
            mock.patch.object(policy_module, "WORK_ROOT", work_root),
            mock.patch.object(
                policy_module,
                "allocate_tracked_work_directory",
                side_effect=self._allocate_policy_work,
            ),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _allocate_policy_work(self, *, work_root: Path, subject: str) -> dict[str, str]:
        self._allocation_sequence += 1
        run_id = f"20260801T000000{self._allocation_sequence:06d}Z"
        path = Path(work_root) / run_id / subject
        path.mkdir(parents=True)
        return {"run_id": run_id, "subject": subject, "path": str(path)}

    def test_policy_apply_and_explicit_restore(self):
        status = policy_status(self.project)
        self.assertEqual(status["host"], "claude")
        self.assertFalse(status["settings_exists"])
        plan = build_policy_plan(self.project, {"alpha": "off"})
        self.assertFalse(plan["errors"], plan)
        with self.assertRaises(SkillManagementError):
            apply_policy_plan(self.project, {"alpha": "off"}, "bad")
        applied = apply_policy_plan(self.project, {"alpha": "off"}, plan["plan_sha256"])
        self.assertTrue(applied["restart_required"])
        self.assertEqual(policy_status(self.project)["skills"][0]["current_policy"], "off")
        record = applied["rollback_record"]
        self.assertEqual(Path(record).parent.name, "skill_management")
        restore_plan = build_policy_restore_plan(self.project, record)
        restored = restore_policy(self.project, record, restore_plan["plan_sha256"])
        self.assertTrue(restored["restart_required"])
        self.assertFalse((self.project / ".claude" / "settings.local.json").exists())

    def test_policy_rejects_unsurfaced_skill(self):
        plan = build_policy_plan(self.project, {"missing": "off"})
        self.assertTrue(any("not surfaced" in error for error in plan["errors"]))

    def test_public_policy_plans_never_expose_unrelated_settings_values(self):
        settings = self.project / ".claude" / "settings.local.json"
        settings.parent.mkdir(parents=True, exist_ok=True)
        settings.write_text('{"apiKey":"do-not-echo","unrelated":{"token":"private"}}\n', encoding="utf-8")
        plan = build_policy_plan(self.project, {"alpha": "off"})
        self.assertNotIn("do-not-echo", json.dumps(plan))
        self.assertNotIn("private", json.dumps(plan))
        self.assertNotIn("settings_content", plan)
        applied = apply_policy_plan(self.project, {"alpha": "off"}, plan["plan_sha256"])
        written = json.loads(settings.read_text(encoding="utf-8"))
        self.assertEqual(written["apiKey"], "do-not-echo")
        rollback = json.loads(Path(applied["rollback_record"]).read_text(encoding="utf-8"))
        self.assertNotIn("before_base64", rollback)
        self.assertNotIn("do-not-echo", json.dumps(rollback))
        restore_plan = build_policy_restore_plan(self.project, applied["rollback_record"])
        self.assertNotIn("do-not-echo", json.dumps(restore_plan))
        self.assertNotIn("content_base64", json.dumps(restore_plan))
        restored = restore_policy(self.project, applied["rollback_record"], restore_plan["plan_sha256"])
        self.assertEqual(restored["restored"], 1)
        after_restore = json.loads(settings.read_text(encoding="utf-8"))
        self.assertEqual(after_restore["apiKey"], "do-not-echo")
        self.assertNotIn("skillOverrides", after_restore)

    def test_restore_fails_closed_after_settings_drift(self):
        plan = build_policy_plan(self.project, {"alpha": "off"})
        applied = apply_policy_plan(self.project, {"alpha": "off"}, plan["plan_sha256"])
        settings = self.project / ".claude" / "settings.local.json"
        settings.write_text('{"skillOverrides":{"alpha":"on"}}\n', encoding="utf-8")
        restore_plan = build_policy_restore_plan(self.project, applied["rollback_record"])
        self.assertTrue(restore_plan["errors"])
        with self.assertRaises(SkillManagementError):
            restore_policy(self.project, applied["rollback_record"], restore_plan["plan_sha256"])

    def test_public_policy_plans_do_not_expose_unrelated_settings(self):
        settings = self.project / ".claude" / "settings.local.json"
        settings.write_text(
            json.dumps({"apiToken": "private-value", "skillOverrides": {"alpha": "on"}}) + "\n",
            encoding="utf-8",
        )
        plan = build_policy_plan(self.project, {"alpha": "off"})
        serialized = json.dumps(plan, sort_keys=True)
        self.assertNotIn("private-value", serialized)
        self.assertNotIn("apiToken", serialized)
        applied = apply_policy_plan(self.project, {"alpha": "off"}, plan["plan_sha256"])
        restore_plan = build_policy_restore_plan(self.project, applied["rollback_record"])
        restore_serialized = json.dumps(restore_plan, sort_keys=True)
        self.assertNotIn("private-value", restore_serialized)
        self.assertNotIn("apiToken", restore_serialized)

    def test_restore_record_must_use_the_canonical_policy_rollback_location(self):
        forged = self.project / "AI" / "work" / "forged.json"
        forged.parent.mkdir(parents=True, exist_ok=True)
        forged.write_text("{}\n", encoding="utf-8")
        plan = build_policy_restore_plan(self.project, forged)
        self.assertTrue(plan["errors"])
        self.assertIn("canonical", plan["errors"][0])

    def test_rollback_record_rejects_forged_before_base64_field(self):
        apply_plan = build_policy_plan(self.project, {"alpha": "off"})
        applied = apply_policy_plan(self.project, {"alpha": "off"}, apply_plan["plan_sha256"])
        record = Path(applied["rollback_record"])
        value = json.loads(record.read_text(encoding="utf-8"))
        value["before_base64"] = "eyJhcmJpdHJhcnkiOiJub3QtYWxsb3dlZCJ9"
        record.write_text(json.dumps(value) + "\n", encoding="utf-8")
        restore_plan = build_policy_restore_plan(self.project, record)
        self.assertTrue(restore_plan["errors"], restore_plan)
        self.assertNotIn("before_base64", json.dumps(restore_plan))
        with self.assertRaises(SkillManagementError):
            restore_policy(self.project, record, restore_plan["plan_sha256"])
        self.assertEqual(policy_status(self.project)["skills"][0]["current_policy"], "off")

    def test_tampered_rollback_operation_fails_apply_plan_provenance(self):
        apply_plan = build_policy_plan(self.project, {"alpha": "off"})
        applied = apply_policy_plan(self.project, {"alpha": "off"}, apply_plan["plan_sha256"])
        record = Path(applied["rollback_record"])
        value = json.loads(record.read_text(encoding="utf-8"))
        value["operations"][0]["before"] = "on"
        record.write_text(json.dumps(value) + "\n", encoding="utf-8")
        restore_plan = build_policy_restore_plan(self.project, record)
        self.assertTrue(any("apply plan" in error for error in restore_plan["errors"]), restore_plan)
        with self.assertRaises(SkillManagementError):
            restore_policy(self.project, record, restore_plan["plan_sha256"])
        self.assertEqual(policy_status(self.project)["skills"][0]["current_policy"], "off")

    def test_restore_write_failure_rolls_back_to_the_pre_restore_settings(self):
        settings = self.project / ".claude" / "settings.local.json"
        settings.write_text('{"unrelated":"keep"}\n', encoding="utf-8")
        apply_plan = build_policy_plan(self.project, {"alpha": "off"})
        applied = apply_policy_plan(self.project, {"alpha": "off"}, apply_plan["plan_sha256"])
        before_restore = settings.read_bytes()
        restore_plan = build_policy_restore_plan(self.project, applied["rollback_record"])
        original_write = policy_module.atomic_write_bytes
        calls = 0

        def fail_after_first_write(path, data):
            nonlocal calls
            calls += 1
            original_write(path, data)
            if calls == 1:
                raise OSError("synthetic post-write failure")

        with mock.patch.object(policy_module, "atomic_write_bytes", side_effect=fail_after_first_write):
            with self.assertRaises(SkillManagementError):
                restore_policy(self.project, applied["rollback_record"], restore_plan["plan_sha256"])
        self.assertEqual(settings.read_bytes(), before_restore)

    def test_restore_delete_verification_failure_rolls_back_to_the_pre_restore_settings(self):
        apply_plan = build_policy_plan(self.project, {"alpha": "off"})
        applied = apply_policy_plan(self.project, {"alpha": "off"}, apply_plan["plan_sha256"])
        settings = self.project / ".claude" / "settings.local.json"
        before_restore = settings.read_bytes()
        restore_plan = build_policy_restore_plan(self.project, applied["rollback_record"])
        self.assertTrue(restore_plan["delete_settings"], restore_plan)
        original_sha256_file = policy_module.sha256_file
        verification_failed = False

        def fail_deleted_settings_verification(path):
            nonlocal verification_failed
            if Path(path) == settings and not settings.exists() and not verification_failed:
                verification_failed = True
                return "f" * 64
            return original_sha256_file(path)

        with mock.patch.object(policy_module, "sha256_file", side_effect=fail_deleted_settings_verification):
            with self.assertRaises(SkillManagementError):
                restore_policy(self.project, applied["rollback_record"], restore_plan["plan_sha256"])
        self.assertTrue(verification_failed)
        self.assertEqual(settings.read_bytes(), before_restore)

class StandaloneCliTestPart1:
    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--json", *args],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )

    def test_inventory_json(self):
        write_leaf(self.store, "alpha")
        proc = self.run_cli("inventory", "--project-root", str(self.project), "--store-root", str(self.store))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["skills"][0]["name"], "alpha")

    def test_codex_policy_is_explicitly_audit_only(self):
        proc = self.run_cli("policy", "plan", "--project-root", str(self.project), "--host", "codex", "--policy", "alpha=off")
        self.assertEqual(proc.returncode, 1)
        payload = json.loads(proc.stdout)
        self.assertIn("audit-only", payload["message"])
