"""Static test mixins for skill_management."""

from __future__ import annotations

from tests._skill_management_support import (
    Path,
    SCRIPT,
    SkillManagementError,
    apply_index_plan,
    apply_link_plan,
    apply_store_index_plan,
    build_index_plan,
    build_link_plan,
    build_store_index_plan,
    create_directory_link,
    create_file_link,
    index_status,
    json,
    mock,
    nullcontext,
    os,
    subprocess,
    sys,
    validation_status,
    write_leaf,
)
class IndexTestPart1:
    def _surface(self, host: str = "codex") -> None:
        write_leaf(self.store, "alpha")
        plan = build_link_plan(self.project, self.store, (host,), ("alpha",))
        apply_link_plan(self.project, self.store, (host,), ("alpha",), confirm_plan=plan["plan_sha256"])

    def test_index_plan_is_read_only_and_apply_is_confirmed(self):
        self._surface()
        index_path = self.project / ".agents" / "skills" / "INDEX.md"
        plan = build_index_plan(self.project, ("codex",))
        self.assertFalse(index_path.exists())
        self.assertFalse(plan["errors"], plan)
        with self.assertRaises(SkillManagementError):
            apply_index_plan(self.project, ("codex",), "bad")
        result = apply_index_plan(self.project, ("codex",), plan["plan_sha256"])
        self.assertEqual(result["applied"], 1)
        text = index_path.read_text(encoding="utf-8")
        self.assertIn("`.agents/skills/`", text)
        self.assertIn("## Related skills", text)
        self.assertEqual(index_status(self.project, ("codex",))["hosts"][0]["status"], "up_to_date")

    def test_sk4_rejects_index_link_redirect_within_project(self):
        self._surface()
        index_path = self.project / ".agents" / "skills" / "INDEX.md"
        protected = self.project / "AGENTS.md"
        protected.write_text("protected\n", encoding="utf-8")
        safe_plan = build_index_plan(self.project, ("codex",))
        try:
            create_file_link(index_path, protected)
        except OSError:
            index_path.write_text("redirect placeholder\n", encoding="utf-8")
            original_is_symlink = Path.is_symlink

            def pretend_index_link(path: Path) -> bool:
                return path == index_path or original_is_symlink(path)

            link_guard = mock.patch.object(Path, "is_symlink", new=pretend_index_link)
        else:
            link_guard = nullcontext()
        with link_guard:
            unsafe_plan = build_index_plan(self.project, ("codex",))
            self.assertTrue(any("INDEX.md must not be a link" in error for error in unsafe_plan["errors"]), unsafe_plan)
            with mock.patch(
                "support_scripts.skill_management.indexing.build_index_plan",
                return_value=safe_plan,
            ):
                with self.assertRaises(SkillManagementError):
                    apply_index_plan(self.project, ("codex",), safe_plan["plan_sha256"])
        self.assertEqual(protected.read_text(encoding="utf-8"), "protected\n")

    def test_absent_surface_is_skipped_and_non_directory_surface_is_error(self):
        absent = build_index_plan(self.project, ("codex",))
        self.assertEqual(absent["operations"], [])
        self.assertFalse(absent["errors"])
        self.assertEqual(index_status(self.project, ("codex",))["hosts"][0]["status"], "surface_missing")
        (self.project / ".agents").mkdir()
        (self.project / ".agents" / "skills").write_text("not a directory\n", encoding="utf-8")
        invalid = build_index_plan(self.project, ("codex",))
        self.assertEqual(invalid["operations"], [])
        self.assertTrue(invalid["errors"])

    def test_aggregate_validation_reports_stale_then_current_index(self):
        self._surface()
        stale = validation_status(self.project, self.store, ("codex",))
        self.assertFalse(stale["valid"])
        self.assertTrue(stale["stale_indexes"])
        plan = build_index_plan(self.project, ("codex",))
        apply_index_plan(self.project, ("codex",), plan["plan_sha256"])
        current = validation_status(self.project, self.store, ("codex",))
        self.assertTrue(current["valid"], current)

    def test_host_index_semantic_findings_are_diagnostic_not_blocking(self):
        self._surface()
        skill = self.store / "alpha"
        (skill / "references" / "INDEX.md").write_text("# References\n", encoding="utf-8")
        plan = build_index_plan(self.project, ("codex",))
        self.assertFalse(plan["errors"], plan)
        self.assertTrue(plan["diagnostics"], plan)
        self.assertEqual(len(plan["operations"]), 1)
        self.assertIn("alpha", plan["operations"][0]["content"])
        applied = apply_index_plan(self.project, ("codex",), plan["plan_sha256"])
        self.assertEqual(applied["applied"], 1)
        status = index_status(self.project, ("codex",))
        self.assertFalse(status["errors"], status)
        self.assertTrue(status["diagnostics"], status)
        self.assertEqual(status["hosts"][0]["status"], "up_to_date")

    def test_rich_store_index_and_seed_covers(self):
        write_leaf(self.store, "alpha", ["shared-entity", "alpha-only"])
        write_leaf(self.store, "beta", ["shared-entity", "beta-only"])
        plan = build_store_index_plan(self.store, seed_covers=True)
        self.assertFalse((self.store / "INDEX.md").exists())
        self.assertTrue(any(op["op"] == "write_covers" for op in plan["operations"]))
        self.assertIn("## Entity → skill map (shared)", next(op["content"] for op in plan["operations"] if op["op"] == "write_index"))
        result = apply_store_index_plan(self.store, seed_covers=True, confirm_plan=plan["plan_sha256"])
        self.assertGreaterEqual(result["applied"], 3)
        self.assertIn("covers:\n", (self.store / "alpha" / "SKILL.md").read_text(encoding="utf-8"))
        self.assertIn("shared-entity", (self.store / "INDEX.md").read_text(encoding="utf-8"))

    def test_store_index_rejects_link_redirect_outside_managed_root(self):
        write_leaf(self.store, "alpha")
        index_path = self.store / "INDEX.md"
        protected = self.root / "outside-index.md"
        protected.write_text("protected\n", encoding="utf-8")
        safe_plan = build_store_index_plan(self.store)
        try:
            create_file_link(index_path, protected)
        except OSError:
            index_path.write_text("redirect placeholder\n", encoding="utf-8")
            original_is_symlink = Path.is_symlink

            def pretend_index_link(path: Path) -> bool:
                return path == index_path or original_is_symlink(path)

            link_guard = mock.patch.object(Path, "is_symlink", new=pretend_index_link)
        else:
            link_guard = nullcontext()
        with link_guard:
            unsafe_plan = build_store_index_plan(self.store)
            self.assertTrue(any("INDEX.md must not be a link" in error for error in unsafe_plan["errors"]), unsafe_plan)
            with mock.patch(
                "support_scripts.skill_management.indexing.build_store_index_plan",
                return_value=safe_plan,
            ):
                with self.assertRaises(SkillManagementError):
                    apply_store_index_plan(self.store, confirm_plan=safe_plan["plan_sha256"])
        self.assertEqual(protected.read_text(encoding="utf-8"), "protected\n")

    def test_store_index_accepts_linked_host_surface(self):
        target = write_leaf(self.store, "alpha")
        surface = self.project / ".agents" / "skills"
        try:
            create_directory_link(surface / "alpha", target)
        except OSError as exc:
            self.skipTest(f"directory links unavailable: {exc}")
        plan = build_store_index_plan(surface)
        self.assertFalse(plan["errors"], plan)
        self.assertTrue(any(operation["op"] == "write_index" for operation in plan["operations"]))
        applied = apply_store_index_plan(surface, confirm_plan=plan["plan_sha256"])
        self.assertEqual(applied["applied"], 1)
        self.assertTrue((surface / "INDEX.md").is_file())

    def test_seed_covers_deduplicates_linked_mirror_target(self):
        target = write_leaf(self.store, "alpha", ["shared-entity", "alpha-only"])
        codex = self.project / ".agents" / "skills"
        claude = self.project / ".claude" / "skills"
        try:
            create_directory_link(codex / "alpha", target)
            create_directory_link(claude / "alpha", target)
        except OSError as exc:
            self.skipTest(f"directory links unavailable: {exc}")
        plan = build_store_index_plan(codex, mirror_root=claude, seed_covers=True)
        self.assertFalse(plan["errors"], plan)
        self.assertEqual(sum(operation["op"] == "write_covers" for operation in plan["operations"]), 1)
        self.assertEqual(sum(operation["op"] == "write_index" for operation in plan["operations"]), 2)
        applied = apply_store_index_plan(
            codex,
            mirror_root=claude,
            seed_covers=True,
            confirm_plan=plan["plan_sha256"],
        )
        self.assertEqual(applied["applied"], 3)
        self.assertTrue((codex / "INDEX.md").is_file())
        self.assertTrue((claude / "INDEX.md").is_file())

    def test_store_shim_and_sk4_share_one_host_index_representation(self):
        write_leaf(self.store, "alpha", ["shared-entity", "alpha-only"])
        links = build_link_plan(self.project, self.store, ("codex", "claude"), ("alpha",))
        apply_link_plan(
            self.project,
            self.store,
            ("codex", "claude"),
            ("alpha",),
            confirm_plan=links["plan_sha256"],
        )
        codex = self.project / ".agents" / "skills"
        claude = self.project / ".claude" / "skills"
        shim_plan = build_store_index_plan(claude, mirror_root=codex)
        sk4_plan = build_index_plan(self.project, ("codex", "claude"))
        shim_indexes = {
            operation["path"]: operation["after_sha256"]
            for operation in shim_plan["operations"]
            if operation["op"] == "write_index"
        }
        sk4_indexes = {operation["path"]: operation["after_sha256"] for operation in sk4_plan["operations"]}
        self.assertEqual(shim_indexes, sk4_indexes)

        apply_store_index_plan(claude, mirror_root=codex, confirm_plan=shim_plan["plan_sha256"])
        statuses = index_status(self.project, ("codex", "claude"))["hosts"]
        self.assertEqual([row["status"] for row in statuses], ["up_to_date", "up_to_date"])

    def test_store_index_plan_is_stable_across_python_hash_seeds(self):
        for name in ("alpha", "beta", "gamma", "delta"):
            write_leaf(self.store, name, ["shared-entity"])
        plans = []
        for seed in ("1", "2"):
            env = os.environ.copy()
            env["PYTHONHASHSEED"] = seed
            result = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--json",
                    "store-index",
                    "plan",
                    "--skills-root",
                    str(self.store),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=env,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            plans.append(json.loads(result.stdout))
        self.assertEqual(plans[0]["plan_sha256"], plans[1]["plan_sha256"])
        self.assertEqual(plans[0]["operations"], plans[1]["operations"])

    def test_semantic_package_findings_do_not_block_store_index(self):
        skill = write_leaf(self.store, "alpha")
        (skill / "references" / "INDEX.md").write_text("# References\n", encoding="utf-8")
        plan = build_store_index_plan(self.store, seed_covers=True)
        self.assertFalse(plan["errors"], plan)
        self.assertTrue(plan["diagnostics"], plan)
        self.assertFalse(any(operation["op"] == "write_covers" for operation in plan["operations"]))
        self.assertTrue(any(operation["op"] == "write_index" for operation in plan["operations"]))
        applied = apply_store_index_plan(self.store, seed_covers=True, confirm_plan=plan["plan_sha256"])
        self.assertEqual(applied["applied"], 1)

    def test_store_index_rejects_duplicate_link_targets(self):
        target = write_leaf(self.store, "alpha")
        surface = self.project / ".agents" / "skills"
        try:
            create_directory_link(surface / "alpha", target)
            create_directory_link(surface / "alias", target)
        except OSError as exc:
            self.skipTest(f"directory links unavailable: {exc}")
        plan = build_store_index_plan(surface)
        self.assertTrue(any("duplicate skill package target" in error for error in plan["errors"]), plan)

    def test_generated_index_escapes_untrusted_frontmatter_and_topic_cells(self):
        skill = write_leaf(self.store, "alpha", ["bad|cell", "`tick`"])
        text = (skill / "SKILL.md").read_text(encoding="utf-8")
        (skill / "SKILL.md").write_text(
            text.replace("fixtures and validation tests.", "fixtures | injected and validation tests."),
            encoding="utf-8",
        )
        plan = build_store_index_plan(self.store)
        rendered = next(operation["content"] for operation in plan["operations"] if operation["op"] == "write_index")
        self.assertIn("bad\\|cell", rendered)
        self.assertIn("\\`tick\\`", rendered)
        self.assertIn("fixtures \\| injected", rendered)
