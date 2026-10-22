"""Fresh skill refusals translate without changing plans, canonical evidence or effects."""
import copy
import io
import json
from contextlib import ExitStack, redirect_stderr
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components import paths as kaizen_paths
from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.message_display import render_error
from kaizen_components.savmi import catalogue, runner
from kaizen_components.skill_management import core, indexing, links
from kaizen_components.skill_context_management import inventory, planning


class SkillCoreLanguageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, "pack_name", return_value="english"))
        self.root = Path(__file__).resolve().parents[2] / "work" / "skill_core_language_fixture"

    def denied(self, operation, *args, **kwargs):
        with self.assertRaises(KaizenDenied) as caught:
            operation(*args, **kwargs)
        return caught.exception

    def error(self, operation, *args, **kwargs):
        with self.assertRaises(core.SkillManagementError) as caught:
            operation(*args, **kwargs)
        return caught.exception

    def action(self, denied, key):
        canonical = json.dumps(denied.payload(), ensure_ascii=False, sort_keys=True)
        self.assertEqual(dict(denied._kaizen_field_messages)["required_action"].key, "core.manage.skills." + key)
        with catalogue.using_language("english"):
            self.assertEqual(render_denial(denied), denied.payload())
        with catalogue.using_language("spanish"):
            self.assertNotEqual(render_denial(denied)["required_action"], denied.fields["required_action"])
        self.assertEqual(json.dumps(denied.payload(), ensure_ascii=False, sort_keys=True), canonical)

    def translated(self, error, expected, key):
        self.assertEqual(str(error), expected)
        self.assertEqual(error.args, (expected,))
        self.assertEqual(error._kaizen_message.key, "core.manage.skills." + key)
        with catalogue.using_language("english"):
            self.assertEqual(render_error(error), expected)
        with catalogue.using_language("spanish"):
            self.assertNotEqual(render_error(error), expected)
        self.assertEqual(str(error), expected)

    def test_binding_guards_preserve_payload_limits_and_admitted_field_tokens(self):
        from kaizen_components.skill_bindings import validate_bindings
        base = {"skill": "owner {ñ}", "path": "owner/SKILL.md", "content_sha256": "a" * 64, "reason": "Owner text"}
        cases = [
            ("not a list", "binding.list"), ([base] * 33, "binding.maximum"), ([1], "binding.object"),
            ([dict(base, content="owner")], "binding.address"), ([dict(base, reason="x" * 513)], "binding.bytes"),
            ([dict(base, skill="")], "binding.required"), ([dict(base, content_sha256="A" * 64)], "binding.hash"),
            ([dict(base, path="../escape")], "binding.path"), ([dict(base, line_start=1)], "binding.span_ends"),
            ([dict(base, line_start=2, line_end=1)], "binding.span_order"),
        ]
        for payload, key in cases:
            with self.subTest(key=key):
                before = copy.deepcopy(payload)
                denied = self.denied(validate_bindings, payload)
                self.action(denied, key)
                self.assertEqual(payload, before)
        with catalogue.using_language("spanish"):
            denied = self.denied(validate_bindings, [dict(base, skill="")])
            action = render_denial(denied)["required_action"]
            for field in ("skill", "path", "content_sha256", "reason"):
                self.assertIn(catalogue.word("field." + field), action)
        results = []
        for language in ("english", "spanish"):
            with catalogue.using_language(language):
                results.append(validate_bindings([base]))
        self.assertEqual(results[0], results[1])

    def test_core_refusals_and_canonical_plan_bytes(self):
        plan = {"errors": ["Owner {ñ} --query", "plan is not applicable: retained"], "operations": []}
        before = core.canonical_json(plan)
        cases = [
            (self.error(core.require_hosts, ["owner {ñ}"]), "unknown skill host(s): owner {ñ}", "core.unknown_hosts"),
            (self.error(core.require_hosts, []), "at least one skill host is required", "core.no_hosts"),
            (self.error(core.require_confirmation, plan, "b" * 64),
             "plan confirmation mismatch: current plan is " + core.plan_sha256(plan) + "; inspect it and confirm again", "core.confirmation"),
            (self.error(core.require_plan_clean, plan), "plan is not applicable: " + "; ".join(plan["errors"]), "core.plan_errors"),
            (self.error(core.assert_under, self.root, self.root.parent),
             f"path escapes managed root {kaizen_paths.shown_path(self.root)}: {kaizen_paths.shown_path(self.root.parent)}", "core.escape"),
        ]
        for error, expected, key in cases:
            self.translated(error, expected, key)
        self.assertEqual(core.canonical_json(plan), before)
        with catalogue.using_language("spanish"):
            self.assertIn("; ".join(plan["errors"]), render_error(cases[3][0]))

    def test_confirmation_display_corrects_only_the_one_owned_historical_remedy(self):
        plan = {"errors": [], "operations": [], "owner": "{ñ}"}
        expected_hash = core.plan_sha256(plan)
        error = self.error(core.require_confirmation, plan, None)
        canonical = f"apply requires --confirm-plan {expected_hash} from the current plan"
        for language in ("spanish", "english", "spanish"):
            with catalogue.using_language(language):
                displayed = render_error(error)
                self.assertIn(catalogue.word("field.confirm_plan"), displayed)
                self.assertIn(catalogue.surface_flag("--input_json"), displayed)
                self.assertIn(expected_hash, displayed)
                self.assertNotIn("--confirm-plan", displayed)
            self.assertEqual(error.args, (canonical,))
            self.assertEqual(str(error), canonical)
        core.require_confirmation(plan, expected_hash.upper())
        error.args = ("Owner override {ñ}",)
        with catalogue.using_language("spanish"):
            self.assertEqual(render_error(error), "Owner override {ñ}")

    def raw_inventory(self):
        record = {"source_relpath": "owner", "skill_md_relative_path": "owner/SKILL.md",
                  "publication_status": "published", "publication_reason": "fixture", "hosts": {}, "errors": [],
                  "valid": True, "skill_md_sha256": "a" * 64, "package_sha256": "b" * 64,
                  "description": "Owner prose {ñ}", "source_path": str(self.root / "owner")}
        return {"schema_version": 1, "skills": [record], "complete": True, "scan_errors": [],
                "hosts": ["codex"], "store_root": str(self.root), "orphan_surfaces": []}

    def test_inventory_direct_guards_and_source_token_aliases(self):
        with patch.object(inventory, "_skill_store_root", return_value=Mock(is_dir=lambda: False)):
            self.action(self.denied(inventory._store_root, SimpleNamespace()), "inventory.store")
        self.action(self.denied(inventory._hosts, SimpleNamespace(host="owner {ñ}")), "inventory.host")
        self.action(self.denied(inventory._portable_relative, "../owner", "path"), "inventory.path")
        self.action(self.denied(inventory._sha256, "x", "hash"), "inventory.hash")
        for raw, key in (({}, "inventory.orphans_list"), ({"orphan_surfaces": [1]}, "inventory.orphan_object"),
                         ({"orphan_surfaces": [{}]}, "inventory.orphan_shape")):
            self.action(self.denied(inventory._portable_orphan_surfaces, raw, ("codex",)), key)
        with catalogue.using_language("spanish"):
            denied = self.denied(inventory._hosts, SimpleNamespace(host="bad"))
            action = render_denial(denied)["required_action"]
            for key in ("field.host", "choice.skill_host.both", "flag.input_json"):
                self.assertIn(catalogue.word(key), action)

    def test_inventory_validation_branches_preserve_snapshot_hash_and_owner_data(self):
        cases = [
            ("source_relpath", "../bad", "inventory.path"),
            ("source_relpath", "owner/child", "inventory.names"),
            ("publication_status", "bad", "inventory.publication"),
            ("skill_md_relative_path", "other/SKILL.md", "inventory.entrypoint"),
            ("hosts", [1], "inventory.discovery"),
            ("hosts", {"codex": [1]}, "inventory.discovery"),
            ("hosts", {"codex": {"status": "bad"}}, "inventory.discovery"),
            ("errors", [1], "inventory.discovery"),
        ]
        self.action(self.denied(inventory._normalize_inventory, {}, ("codex",)), "inventory.scan")
        raw = self.raw_inventory()
        raw["skills"] = [1]
        self.action(self.denied(inventory._normalize_inventory, raw, ("codex",)), "inventory.skill_object")
        for field, value, key in cases:
            with self.subTest(field=field, value=value):
                raw = self.raw_inventory()
                raw["skills"][0][field] = value
                self.action(self.denied(inventory._normalize_inventory, raw, ("codex",)), key)
        raw = self.raw_inventory()
        raw["skills"][0]["errors"] = ["Owner diagnostic {ñ}"]
        before = copy.deepcopy(raw)
        results = []
        for language in ("english", "spanish"):
            with catalogue.using_language(language):
                rows = inventory._normalize_inventory(raw, ("codex",))
                results.append(inventory._inventory_material(rows))
        self.assertEqual(results[0], results[1])
        self.assertEqual(raw, before)
        self.assertEqual(results[0][0][0]["validation_errors"], ["Owner diagnostic {ñ}"])

    def test_scan_and_public_catch_preserve_opaque_formatting_once(self):
        from kaizen_components.manage import skill_dispatch
        from kaizen_components import skill_management
        calls = []
        class CustomError(core.SkillManagementError):
            def __format__(self, specification):
                raise AssertionError("original str boundary must not call __format__")
            def __str__(self):
                calls.append(1)
                return "Owner " + str(len(calls)) + " {ñ}"
        with patch.object(inventory, "_public_value", return_value=Mock(side_effect=CustomError())):
            denied = self.denied(inventory._discover_snapshot, self.root, ("codex",))
        self.assertEqual(calls, [1])
        self.action(denied, "inventory.retry")
        self.assertEqual(render_denial(denied)["reason"], "Owner 1 {ñ}")
        calls.clear()
        with patch.object(skill_dispatch, "_skill_store_root", return_value=self.root), \
                patch.object(skill_management, "validation_status", side_effect=CustomError()):
            denied = self.denied(skill_dispatch._skill_management_dispatch, "search", SimpleNamespace(action="status", host="both", skill=None))
        self.assertEqual(calls, [1])
        self.assertEqual(denied.fields["message"], "Owner 1 {ñ}")
        with catalogue.using_language("spanish"):
            self.assertEqual(render_denial(denied)["message"], "Owner 1 {ñ}")
        calls.clear()
        class CustomValueError(ValueError):
            def __format__(self, specification):
                raise AssertionError("original str boundary must not call __format__")
            def __str__(self):
                calls.append(1)
                return "Owner " + str(len(calls)) + " {ñ}"
        snapshot = self.snapshot()
        with patch.object(planning.json, "loads", side_effect=CustomValueError()):
            denied = self.denied(planning._verify_current_integrity, *snapshot)
        self.assertEqual(calls, [1])
        with catalogue.using_language("spanish"):
            self.assertEqual(render_denial(denied)["reason"], "Owner 1 {ñ}")

    def test_context_recovery_actions_preserve_schema_and_conflict_fields(self):
        with patch.object(planning, "_store_root", return_value=self.root), patch.object(planning, "_hosts", return_value=("codex",)), \
                patch.object(planning, "_discover_snapshot", return_value=([], [], [{"orphan": True, "name": "Owner {ñ}"}], "a" * 64)):
            denied = self.denied(planning._plan, SimpleNamespace())
        self.action(denied, "planning.surfaces")
        self.assertEqual(denied.fields["surface_conflicts"], [{"orphan": True, "name": "Owner {ñ}"}])
        with patch.object(planning, "DB_PATH", Mock(is_file=lambda: False)):
            self.action(self.denied(planning._require_context_tables), "planning.database")
        with patch.object(planning, "DB_PATH", Mock(is_file=lambda: True)), patch.object(planning, "schema_status", return_value={}):
            self.action(self.denied(planning._require_context_tables), "planning.schema")
        columns = {name: set() for name in ("skill_context_syncs", "skill_contexts", "skill_context_surfaces", "skill_context_events")}
        with patch.object(planning, "DB_PATH", Mock(is_file=lambda: True)), patch.object(planning, "schema_status", return_value={"schema_ok": True}), \
                patch.object(planning, "read_retry", return_value=columns):
            self.action(self.denied(planning._require_context_tables), "planning.columns")

    def snapshot(self):
        record = inventory._normalize_inventory(self.raw_inventory(), ("codex",))[0]
        surface = record["surfaces"][0]
        contexts = [("ctx", record["name"], record["description"], record["skill_md_relpath"],
                     record["skill_sha256"], record["package_sha256"], record["validation_status"], json.dumps(record["validation_errors"]),
                     record["publication_status"], record["publication_reason"], record["content_hash"])]
        surfaces = [("ctx", surface["host"], surface["surface_relpath"], surface["path_kind"], surface["validation_status"], surface["content_hash"])]
        inventory_hash = inventory._inventory_material([record])[1]
        material = {"status": "complete", "plan_hash": "a" * 64, "inventory_hash": inventory_hash,
                    "skill_count": 1, "surface_count": 1, "hosts": ["codex"]}
        sync = ["sync", "created", "complete", "complete", "a" * 64, inventory_hash, 1, 1, '["codex"]', planning.utc_text_hash(material)]
        return sync, contexts, surfaces

    def test_integrity_reasons_preserve_canonical_hashes_and_opaque_decoder_text(self):
        base = self.snapshot()
        planning._verify_current_integrity(*base)
        cases = [("sync", 4, "bad", "integrity.plan_hash"), ("sync", 8, '"codex"', "integrity.hosts"),
                 ("sync", 6, 2, "integrity.counts"), ("sync", 9, "x", "integrity.snapshot"),
                 ("surface", 5, "x", "integrity.surface"), ("context", 8, "bad", "integrity.publication"),
                 ("context", 10, "x", "integrity.context")]
        for area, position, value, key in cases:
            sync, contexts, surfaces = copy.deepcopy(base)
            target = sync if area == "sync" else list((contexts if area == "context" else surfaces)[0])
            target[position] = value
            if area != "sync":
                (contexts if area == "context" else surfaces)[0] = tuple(target)
            denied = self.denied(planning._verify_current_integrity, sync, contexts, surfaces)
            self.action(denied, "planning.integrity")
            self.assertEqual(dict(denied._kaizen_field_messages)["reason"].key, "core.manage.skills." + key)
            with catalogue.using_language("spanish"):
                self.assertNotEqual(render_denial(denied)["reason"], denied.fields["reason"])
        with patch.object(planning, "_inventory_material", return_value=([], "b" * 64)):
            denied = self.denied(planning._verify_current_integrity, *base)
        self.assertEqual(dict(denied._kaizen_field_messages)["reason"].key, "core.manage.skills.integrity.inventory")
        sync, contexts, surfaces = copy.deepcopy(base)
        sync[8] = "{owner invalid}"
        denied = self.denied(planning._verify_current_integrity, sync, contexts, surfaces)
        with catalogue.using_language("spanish"):
            self.assertEqual(render_denial(denied)["reason"], denied.fields["reason"])

    def test_link_guards_do_not_start_processes_or_mutate_paths(self):
        target, path = self.root / "target", self.root / "link"
        with ExitStack() as stack:
            exists = stack.enter_context(patch.object(links.os.path, "lexists", return_value=False))
            is_dir = stack.enter_context(patch.object(Path, "is_dir", return_value=True))
            mkdir = stack.enter_context(patch.object(Path, "mkdir", autospec=True))
            process = stack.enter_context(patch.object(links.subprocess, "run", return_value=SimpleNamespace(returncode=1, stderr="Owner OS {ñ}", stdout="")))
            stack.enter_context(patch.object(links.os, "name", "nt"))
            exists.return_value = True
            self.translated(self.error(links._create_directory_link, path, target), f"link destination appeared after planning: {kaizen_paths.shown_path(path)}", "links.appeared")
            exists.return_value, is_dir.return_value = False, False
            self.translated(self.error(links._create_directory_link, path, target), f"link target is not a directory: {kaizen_paths.shown_path(target)}", "links.target")
            is_dir.return_value = True
            self.translated(self.error(links._create_directory_link, self.root / "bad&path", target), "Windows junction paths contain cmd.exe metacharacters", "links.metacharacters")
            self.translated(self.error(links._create_directory_link, path, target), f"could not create junction {kaizen_paths.shown_path(path)}: Owner OS {{ñ}}", "links.create")
            self.assertEqual(process.call_count, 1)
            self.assertEqual(process.call_args.args[0][:4], ["cmd.exe", "/d", "/c", "mklink"])
            self.assertEqual([call.args[0] for call in mkdir.call_args_list].count(self.root), 2)
        with patch.object(links, "link_target", return_value=None), patch.object(Path, "unlink") as unlink, patch.object(links.os, "rmdir") as rmdir:
            self.translated(self.error(links._verify_directory_link, path, target), f"created link did not resolve to expected target: {kaizen_paths.shown_path(path)}", "links.verify")
            self.translated(self.error(links._remove_directory_link, path, target), f"refusing to remove changed or non-link path: {kaizen_paths.shown_path(path)}", "links.remove")
            unlink.assert_not_called()
            rmdir.assert_not_called()

    def test_link_rollback_order_and_nested_owned_errors_stay_canonical(self):
        paths = [self.root / name for name in ("created", "removed", "failed")]
        target = self.root / "target"
        plan = {"errors": [], "operations": [{"op": op, "path": str(path), "target": str(target)}
                                               for op, path in zip(("create_link", "remove_link", "remove_link"), paths)]}
        canonical_plan = core.canonical_json(plan)
        events = []
        def create(path, _target):
            events.append(("create", path.name))
            if path == paths[1]:
                raise OSError("Owner restore {ñ}")
        def remove(path, _target):
            events.append(("remove", path.name))
            if path == paths[2]:
                core.require_hosts([])
            if path == paths[0]:
                raise OSError("Owner remove {ñ}")
        with patch.object(links, "build_link_plan", return_value=plan), patch.object(links, "_create_directory_link", side_effect=create), \
                patch.object(links, "_remove_directory_link", side_effect=remove), patch.object(links, "_verify_directory_link"), \
                patch.object(links.os.path, "lexists", return_value=True):
            error = self.error(links.apply_link_plan, self.root, self.root, confirm_plan=core.plan_sha256(plan))
        expected = (f"link apply failed: at least one skill host is required; rollback failures: "
                    f"restore {kaizen_paths.shown_path(paths[1])}: Owner restore {{ñ}}; "
                    f"remove {kaizen_paths.shown_path(paths[0])}: Owner remove {{ñ}}")
        self.translated(error, expected, "links.apply")
        self.assertEqual(events, [("create", "created"), ("remove", "removed"), ("remove", "failed"), ("create", "removed"), ("remove", "created")])
        with catalogue.using_language("spanish"):
            self.assertIn("se requiere al menos un host", render_error(error))
            self.assertIn("Owner restore {ñ}", render_error(error))
        self.assertEqual(core.canonical_json(plan), canonical_plan)

    def index_failure(self, updates, *, resolver=None, unlink_error=None, **mocks):
        path = self.root / "INDEX.md"
        operation = {"op": "write_index", "path": str(path), "managed_root": str(self.root),
                     "before_sha256": "", "after_sha256": "a" * 64, "content": "Owner generated {ñ}"}
        operation.update(updates)
        plan = {"errors": [], "operations": [operation]}
        defaults = {"resolved": lambda value: Path(value), "atomic_write_text": None, "sha256_file": "a" * 64}
        defaults.update(mocks)
        with ExitStack() as stack:
            stack.enter_context(patch.object(indexing, "build_store_index_plan", return_value=plan))
            for name, value in defaults.items():
                stack.enter_context(patch.object(indexing, name, side_effect=value if callable(value) or isinstance(value, BaseException) else None,
                                                return_value=None if callable(value) or isinstance(value, BaseException) else value))
            stack.enter_context(patch.object(Path, "resolve", resolver or (lambda value, **kwargs: value)))
            stack.enter_context(patch.object(Path, "is_file", return_value=False))
            stack.enter_context(patch.object(Path, "unlink", side_effect=unlink_error))
            stack.enter_context(patch.object(indexing.os.path, "lexists", return_value=False))
            error = self.error(indexing.apply_store_index_plan, self.root, confirm_plan=core.plan_sha256(plan))
        self.assertEqual(operation["content"], "Owner generated {ñ}")
        return error

    def test_index_apply_guard_matrix_and_empty_rollback_suffix(self):
        cases = [({"path": str(self.root.parent / "INDEX.md")}, "planned store index path escapes the store root"),
                 ({"managed_root": str(self.root.parent)}, "planned INDEX.md has an unknown managed root"),
                 ({"path": str(self.root / "other.md")}, "planned INDEX.md is not the managed root target"),
                 ({"resolved_path": "owner changed"}, "authoring-index package target changed after planning"),
                 ({"before_sha256": "b" * 64}, "authoring-index input changed after planning")]
        for updates, expected in cases:
            with self.subTest(expected=expected):
                error = self.index_failure(updates)
                self.assertIn(expected, str(error))
                self.assertNotIn("rollback failures", str(error))
                with catalogue.using_language("spanish"):
                    self.assertNotIn(expected, render_error(error))
        error = self.index_failure({}, sha256_file="b" * 64)
        self.assertIn("authoring-index verification failed", str(error))
        with catalogue.using_language("spanish"):
            self.assertIn("falló la verificación", render_error(error))

    def test_index_target_metadata_preserves_canonical_helper_and_opaque_lookalikes(self):
        path = self.root / "INDEX.md"
        for linked, regular, fragment in ((True, True, "must not be a link"), (False, False, "must be a regular file")):
            with patch.object(indexing.os.path, "lexists", return_value=True), patch.object(Path, "is_symlink", return_value=linked), \
                    patch.object(Path, "is_file", return_value=regular):
                for language in ("english", "spanish"):
                    with catalogue.using_language(language):
                        self.assertEqual(indexing._index_target_error(path), f"generated INDEX.md {fragment}: {kaizen_paths.shown_path(path)}")
                        owned = indexing._index_target_message(path)
                        self.assertEqual(owned.canonical, indexing._index_target_error(path))
            error = self.index_failure({}, _index_target_message=owned)
            self.assertIn(f"generated INDEX.md {fragment}: {kaizen_paths.shown_path(path)}", str(error))
            with catalogue.using_language("spanish"):
                self.assertNotIn(fragment, render_error(error))
        with catalogue.using_language("spanish"):
            opaque = core.SkillManagementError("at least one skill host is required")
            self.assertEqual(render_error(opaque), str(opaque))

    def test_index_parent_and_rollback_errors_preserve_failure_order_and_owner_text(self):
        resolver = lambda path, **kwargs: self.root.parent if path == self.root else path
        error = self.index_failure({}, resolver=resolver)
        self.assertIn("managed INDEX.md parent changed after planning", str(error))
        with catalogue.using_language("spanish"):
            self.assertIn("directorio padre", render_error(error))
        error = self.index_failure({}, sha256_file="b" * 64, unlink_error=OSError("Owner rollback {ñ}"))
        index = kaizen_paths.shown_path(self.root / 'INDEX.md')
        expected = (f"authoring-index apply failed: authoring-index verification failed: {index}; "
                    f"rollback failures: {index}: Owner rollback {{ñ}}")
        self.translated(error, expected, "index.apply")
        with catalogue.using_language("spanish"):
            self.assertIn("fallas al revertir", render_error(error))
            self.assertIn("Owner rollback {ñ}", render_error(error))

    def test_generated_index_content_and_owned_scan_reason_are_language_independent(self):
        records = [{"name": "owner", "directory": "owner", "topic_terms": ["topic"], "trigger": "Owner trigger {ñ}"}]
        values = []
        for language in ("english", "spanish"):
            with catalogue.using_language(language):
                values.append(indexing._master_text_from_records(records, "Owner introduction {ñ}"))
        self.assertEqual(values[0], values[1])
        self.assertIn("# Skills: Master Index", values[0])
        owned = self.error(core.require_hosts, [])
        with patch.object(inventory, "_public_value", return_value=Mock(side_effect=owned)):
            denied = self.denied(inventory._discover_snapshot, self.root, ("codex",))
        self.assertEqual(denied.fields["reason"], str(owned))
        with catalogue.using_language("spanish"):
            self.assertIn("se requiere al menos un host", render_denial(denied)["reason"])

    def test_public_human_and_json_branches_preserve_owned_canonical_message(self):
        from kaizen_components import skill_management
        from kaizen_components.manage import skill_dispatch
        owned = self.error(core.require_hosts, [])
        with patch.object(skill_dispatch, "_skill_store_root", return_value=self.root), \
                patch.object(skill_management, "validation_status", side_effect=owned):
            denied = self.denied(skill_dispatch._skill_management_dispatch, "search", SimpleNamespace(action="status", host="both", skill=None))
        for as_json in (False, True):
            output = io.StringIO()
            argv = ["manage", "skills", "search"] + (["--output_json"] if as_json else [])
            with catalogue.using_language("spanish"), patch.object(runner, "_resolve_service", side_effect=denied), redirect_stderr(output):
                self.assertEqual(runner.savmi_main(argv), 2)
            if as_json:
                self.assertEqual(json.loads(output.getvalue())["message"], str(owned))
            else:
                self.assertIn("se requiere al menos un host", output.getvalue())
        denied.fields["message"] = "Owner replacement {ñ}"
        with catalogue.using_language("spanish"):
            self.assertEqual(render_denial(denied)["message"], "Owner replacement {ñ}")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.skill_bindings", "kaizen_components.skill_management.core",
                 "kaizen_components.skill_management.links", "kaizen_components.skill_management.indexing",
                 "kaizen_components.skill_context_management.inventory", "kaizen_components.skill_context_management.planning",
                 "kaizen_components.manage.skill_dispatch"],
}
