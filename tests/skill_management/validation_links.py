"""Static test mixins for skill_management."""

from __future__ import annotations

from tests._skill_management_support import (
    Path,
    SkillManagementError,
    apply_link_plan,
    apply_store_index_plan,
    build_link_plan,
    build_store_index_plan,
    create_directory_link,
    discover_skills,
    link_module,
    mock,
    os,
    package_sha256,
    shutil,
    validate_skill_package,
    validation_status,
    write_leaf,
    write_router,
)
class ValidationTestPart1:
    def test_leaf_validation_and_hash_change(self):
        skill = write_leaf(self.store, "alpha")
        result = validate_skill_package(skill)
        self.assertTrue(result["valid"], result)
        self.assertEqual(result["layout"], "flat")
        before = package_sha256(skill)
        (skill / "references" / "topic.md").write_text("# Topic\n\nChanged.\n", encoding="utf-8")
        self.assertNotEqual(package_sha256(skill), before)

    def test_required_authoring_gates_are_errors(self):
        skill = write_leaf(self.store, "alpha")
        text = (skill / "SKILL.md").read_text(encoding="utf-8")
        text = text.replace("Use when working with", "Handles").replace("## Verification", "## Result")
        (skill / "SKILL.md").write_text(text, encoding="utf-8")
        result = validate_skill_package(skill)
        self.assertFalse(result["valid"])
        self.assertTrue(any("trigger language" in error for error in result["errors"]))
        self.assertTrue(any("verification guidance" in error for error in result["errors"]))

    def test_malformed_reference_index_is_a_structured_validation_error(self):
        skill = write_leaf(self.store, "alpha")
        (skill / "references" / "INDEX.md").write_bytes(b"\xff\xfe")
        result = validate_skill_package(skill)
        self.assertFalse(result["valid"])
        self.assertTrue(any("INDEX.md is unreadable" in error for error in result["errors"]), result)

    def test_markdown_links_ignore_code_and_accept_balanced_destinations(self):
        skill = write_leaf(self.store, "alpha")
        topic = skill / "references" / "topic.md"
        topic.write_text(
            """# Topic

`.*[.]([^b]..|.[^a].|..[^t])$`

```cpp
client->Open([client](Result result, uint64_t value) {});
```

~~~text
[not a link](missing-from-fence.md)
~~~

[ICO](<https://en.wikipedia.org/wiki/ICO_(file_format)>)
[method](https://example.test/api/function(argument))
[local](topic_(v2).md)
""",
            encoding="utf-8",
        )
        (skill / "references" / "topic_(v2).md").write_text("# V2\n", encoding="utf-8")
        result = validate_skill_package(skill)
        self.assertTrue(result["valid"], result)

    def test_markdown_links_preserve_malformed_and_missing_local_diagnostics(self):
        skill = write_leaf(self.store, "alpha")
        (skill / "references" / "topic.md").write_text(
            """# Topic

[missing](absent.md)
[corrupt]([https://example.test](https://example.test):
[balanced-corrupt]([https://example.test](https://example.test))
""",
            encoding="utf-8",
        )
        result = validate_skill_package(skill)
        self.assertFalse(result["valid"])
        self.assertTrue(any("missing local link target: absent.md" in error for error in result["errors"]), result)
        self.assertGreaterEqual(
            sum("malformed Markdown link destination" in error for error in result["errors"]),
            2,
            result,
        )

    def test_router_child_diagnostics_fail_closed(self):
        router, child = write_router(self.store, "router")
        valid = validate_skill_package(router)
        self.assertTrue(valid["valid"], valid)
        self.assertEqual(valid["layout"], "router")
        self.assertEqual(len(valid["subskills"]), 1)
        (child / "references" / "topics.json").write_text("{}\n", encoding="utf-8")
        invalid = validate_skill_package(router)
        self.assertFalse(invalid["valid"])
        self.assertFalse(invalid["subskills"][0]["valid"])
        self.assertTrue(any("subskill `child` failed" in error for error in invalid["errors"]))

    def test_router_must_reference_every_child(self):
        router, _ = write_router(self.store, "router")
        text = (router / "SKILL.md").read_text(encoding="utf-8").replace("child", "product")
        (router / "SKILL.md").write_text(text, encoding="utf-8")
        result = validate_skill_package(router)
        self.assertFalse(result["valid"])
        self.assertIn("subskill not referenced in router SKILL.md: child", result["errors"])

    def test_nested_router_validation_is_recursive(self):
        router, child = write_router(self.store, "outer")
        shutil.rmtree(child)
        _child_router, grandchild = write_router(router, "child", "grandchild")
        self.assertTrue(validate_skill_package(router)["valid"])
        (grandchild / "references" / "topics.json").write_text("{}\n", encoding="utf-8")
        result = validate_skill_package(router)
        self.assertFalse(result["valid"])
        self.assertEqual(result["subskills"][0]["layout"], "router")
        self.assertFalse(result["subskills"][0]["subskills"][0]["valid"])

    def test_duplicate_frontmatter_key_is_rejected(self):
        skill = write_leaf(self.store, "alpha")
        text = (skill / "SKILL.md").read_text(encoding="utf-8")
        text = text.replace("description:", "name: alpha\ndescription:", 1)
        (skill / "SKILL.md").write_text(text, encoding="utf-8")
        result = validate_skill_package(skill)
        self.assertIn("duplicate frontmatter key: name", result["errors"])

    def test_nested_package_link_is_rejected(self):
        skill = write_leaf(self.store, "alpha")
        outside = self.root / "outside"
        outside.mkdir()
        try:
            create_directory_link(skill / "linked-content", outside)
        except OSError as exc:
            self.skipTest(f"directory links unavailable: {exc}")
        result = validate_skill_package(skill)
        self.assertFalse(result["valid"])
        self.assertTrue(any("package links are not allowed" in error for error in result["errors"]))

    def test_linked_router_child_outside_package_is_rejected(self):
        router, child = write_router(self.store, "router")
        shutil.rmtree(child)
        outside = write_leaf(self.root, "child")
        try:
            create_directory_link(router / "child", outside)
        except OSError as exc:
            self.skipTest(f"directory links unavailable: {exc}")
        result = validate_skill_package(router)
        self.assertFalse(result["valid"])
        self.assertTrue(any("package links are not allowed: child" in error for error in result["errors"]))

class DiscoveryAndLinksTestPart1:
    def test_inventory_has_explicit_hosts_and_complete_scan(self):
        write_leaf(self.store, "alpha")
        result = discover_skills(self.project, self.store)
        self.assertTrue(result["complete"])
        self.assertEqual(result["scan_errors"], [])
        self.assertEqual(result["hosts"], ["codex", "claude"])
        self.assertEqual(result["skills"][0]["hosts"]["codex"]["status"], "missing")
        self.assertIn(str(Path(".agents") / "skills"), result["skills"][0]["hosts"]["codex"]["path"])

    def test_missing_store_is_incomplete_not_empty_success(self):
        result = discover_skills(self.project, self.root / "absent")
        self.assertFalse(result["complete"])
        self.assertTrue(result["scan_errors"])

    def test_invalid_enumerated_package_is_preserved(self):
        (self.store / "broken").mkdir()
        result = discover_skills(self.project, self.store)
        self.assertEqual([row["name"] for row in result["skills"]], ["broken"])
        self.assertFalse(result["skills"][0]["valid"])

    def test_store_package_link_escape_marks_scan_incomplete(self):
        outside = self.root / "outside-skill"
        write_leaf(self.root, "outside-skill")
        try:
            create_directory_link(self.store / "escape", outside)
        except OSError as exc:
            self.skipTest(f"directory links unavailable: {exc}")
        result = discover_skills(self.project, self.store)
        self.assertFalse(result["complete"])
        self.assertTrue(any("escapes the explicit store root" in error for error in result["scan_errors"]))

    def test_orphan_surface_directory_is_an_sk2_conflict(self):
        write_leaf(self.store, "alpha")
        write_leaf(self.project / ".agents" / "skills", "orphan")
        result = validation_status(self.project, self.store, ("codex",))
        self.assertFalse(result["valid"])
        orphan = [row for row in result["link_conflicts"] if row.get("orphan")]
        self.assertEqual([row["name"] for row in orphan], ["orphan"])

    def test_orphan_surface_link_is_an_sk2_conflict(self):
        write_leaf(self.store, "alpha")
        outside = write_leaf(self.root, "orphan")
        try:
            create_directory_link(self.project / ".claude" / "skills" / "orphan", outside)
        except OSError as exc:
            self.skipTest(f"directory links unavailable: {exc}")
        result = validation_status(self.project, self.store, ("claude",))
        self.assertFalse(result["valid"])
        orphan = [row for row in result["link_conflicts"] if row.get("orphan")]
        self.assertEqual(orphan[0]["status"], "wrong_target")

    def test_hidden_skill_surface_is_an_sk2_conflict_but_metadata_file_is_ignored(self):
        write_leaf(self.store, "alpha")
        surface = self.project / ".agents" / "skills"
        write_leaf(surface, ".rogue")
        (surface / ".gitkeep").write_text("", encoding="utf-8")
        result = validation_status(self.project, self.store, ("codex",))
        self.assertFalse(result["valid"])
        orphan = [row for row in result["link_conflicts"] if row.get("orphan")]
        self.assertEqual([row["name"] for row in orphan], [".rogue"])

    def test_present_file_surface_root_marks_inventory_incomplete(self):
        write_leaf(self.store, "alpha")
        surface = self.project / ".agents" / "skills"
        surface.parent.mkdir(parents=True)
        surface.write_text("not a directory\n", encoding="utf-8")
        result = discover_skills(self.project, self.store, ("codex",))
        self.assertFalse(result["complete"])
        self.assertTrue(any("not a readable directory" in error for error in result["scan_errors"]), result)

    def test_unreadable_surface_enumeration_marks_inventory_incomplete(self):
        write_leaf(self.store, "alpha")
        surface = self.project / ".agents" / "skills"
        surface.mkdir(parents=True)
        original_iterdir = Path.iterdir

        def permission_denied(path):
            if path == surface:
                raise PermissionError("synthetic surface denial")
            return original_iterdir(path)

        with mock.patch.object(Path, "iterdir", permission_denied):
            result = discover_skills(self.project, self.store, ("codex",))
        self.assertFalse(result["complete"])
        self.assertTrue(any("cannot enumerate codex skill surface" in error for error in result["scan_errors"]), result)

    def test_dangling_top_level_package_link_marks_scan_incomplete(self):
        outside = write_leaf(self.root, "outside-skill")
        link = self.store / "dangling"
        try:
            create_directory_link(link, outside)
        except OSError as exc:
            self.skipTest(f"directory links unavailable: {exc}")
        shutil.rmtree(outside)
        result = discover_skills(self.project, self.store)
        self.assertFalse(result["complete"])
        self.assertTrue(result["scan_errors"], result)
        plan = build_store_index_plan(self.store)
        self.assertTrue(plan["errors"], plan)
        with self.assertRaises(SkillManagementError):
            apply_store_index_plan(self.store, confirm_plan=plan["plan_sha256"])

    def test_link_plan_requires_explicit_skill(self):
        write_leaf(self.store, "alpha")
        plan = build_link_plan(self.project, self.store, hosts=("codex",))
        self.assertEqual(plan["operations"], [])
        self.assertTrue(any("explicit skill_names" in error for error in plan["errors"]))

    def test_confirmed_link_apply_and_status(self):
        write_leaf(self.store, "alpha")
        plan = build_link_plan(self.project, self.store, hosts=("codex",), skill_names=("alpha",))
        self.assertFalse(plan["errors"], plan)
        with self.assertRaises(SkillManagementError):
            apply_link_plan(self.project, self.store, ("codex",), ("alpha",), confirm_plan="0" * 64)
        result = apply_link_plan(
            self.project,
            self.store,
            ("codex",),
            ("alpha",),
            confirm_plan=plan["plan_sha256"],
        )
        self.assertEqual(result["applied"], 1)
        self.assertTrue(result["restart_required"])
        inventory = discover_skills(self.project, self.store, ("codex",))
        self.assertEqual(inventory["skills"][0]["hosts"]["codex"]["status"], "correct")

    def test_failed_link_postcondition_rolls_back_the_registered_created_link(self):
        target = write_leaf(self.store, "alpha")
        path = self.project / ".agents" / "skills" / "alpha"
        wrong = self.store / "wrong"
        plan = build_link_plan(self.project, self.store, ("codex",), ("alpha",))
        original_link_target = link_module.link_target
        verification_failed = False

        def fail_first_verification(candidate):
            nonlocal verification_failed
            if candidate == path and not verification_failed:
                verification_failed = True
                return wrong
            return original_link_target(candidate)

        with mock.patch.object(link_module, "link_target", side_effect=fail_first_verification):
            with self.assertRaises(SkillManagementError):
                apply_link_plan(
                    self.project,
                    self.store,
                    ("codex",),
                    ("alpha",),
                    confirm_plan=plan["plan_sha256"],
                )
        self.assertTrue(verification_failed)
        self.assertFalse(os.path.lexists(path))

    def test_real_directory_and_wrong_target_are_rejected(self):
        write_leaf(self.store, "alpha")
        collision = self.project / ".agents" / "skills" / "alpha"
        collision.mkdir(parents=True)
        plan = build_link_plan(self.project, self.store, ("codex",), ("alpha",))
        self.assertTrue(any("real_directory" in error for error in plan["errors"]))
        shutil.rmtree(collision)
        first = build_link_plan(self.project, self.store, ("codex",), ("alpha",))
        apply_link_plan(self.project, self.store, ("codex",), ("alpha",), confirm_plan=first["plan_sha256"])
        other_store = self.root / "other-store"
        other_store.mkdir()
        write_leaf(other_store, "alpha")
        wrong = build_link_plan(self.project, other_store, ("codex",), ("alpha",))
        self.assertTrue(any("wrong_target" in error for error in wrong["errors"]))

    def test_prune_is_separate_and_explicit(self):
        write_leaf(self.store, "alpha")
        write_leaf(self.store, "beta")
        first = build_link_plan(self.project, self.store, ("codex",), ("alpha",))
        apply_link_plan(self.project, self.store, ("codex",), ("alpha",), confirm_plan=first["plan_sha256"])
        keep = build_link_plan(self.project, self.store, ("codex",), ("beta",), prune=False)
        self.assertFalse(any(op["op"] == "remove_link" for op in keep["operations"]))
        prune = build_link_plan(self.project, self.store, ("codex",), ("beta",), prune=True)
        self.assertTrue(any(op["op"] == "remove_link" and op["name"] == "alpha" for op in prune["operations"]))
