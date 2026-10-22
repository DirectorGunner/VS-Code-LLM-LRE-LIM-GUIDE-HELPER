"""Public adapter guidance changes language while canonical data and private arguments remain exact."""
import copy
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi import catalogue


class AdapterMessageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, "pack_name", return_value="english"))
        self.leaf = SimpleNamespace(family="manage", area="graph", verb="search")

    def denied(self, operation, *args, **kwargs):
        with self.assertRaises(KaizenDenied) as caught:
            operation(*args, **kwargs)
        return caught.exception

    def selected(self):
        value = Mock()
        value.repository_flag.return_value = " --repository 'D:/owner --repository ñ'"
        value.facts.return_value = {"root": "owner/{exact}", "checkout_id": "checkout_fixture"}
        value.setting = "graph.fixture"
        return value

    def test_graph_recovery_preserves_opaque_diagnostic_and_repository_value(self):
        from kaizen_components.manage import graph_service as module

        selected = self.selected()
        error = SimpleNamespace(consistent=False, step="publish", error=ValueError("owner {detail} --query ñ"),
                                outcome={"registered": False}, recovery=["work/opaque file"])
        for language, command in (("english", "manage graph rebuild"), ("spanish", "gestionar grafo reconstruir")):
            with self.subTest(language=language), catalogue.using_language(language):
                denied = module.publication_failed(selected, error)
                expected_flag = catalogue.surface_flag("--repository")
                self.assertIn(command + " " + expected_flag + " 'D:/owner --repository ñ'", denied.fields["required_action"])
            self.assertEqual(denied.fields["reason"], module.project.error_text(error.error))
            self.assertEqual(denied.fields["recovery"], error.recovery)
            self.assertEqual(denied.fields["step"], "publish")
        with catalogue.using_language("spanish"):
            for original in ("", " --unknown 'owner'", "owner --repository file"):
                selected.repository_flag.return_value = original
                self.assertEqual(module._repository_flag(selected), original)

    def test_graph_comparison_identities_still_choose_the_correct_recovery(self):
        from kaizen_components.manage import graph_service as module

        with catalogue.using_language("spanish"):
            selected = self.selected()
            relation = module.incomplete("manage graph select", selected, ["relationship contract"])
            other = module.incomplete("manage graph select", selected, ["store present"])
        self.assertIn("gestionar grafo conciliar", relation.fields["required_action"])
        self.assertIn("gestionar grafo reconstruir", other.fields["required_action"])
        self.assertEqual(relation.fields["failed"], ["relationship contract"])
        self.assertEqual(other.fields["failed"], ["store present"])
        self.assertEqual(relation.fields["leaf"], "manage graph select")

    def test_graph_admission_and_flags_are_localized_before_store_access(self):
        from kaizen_components.manage import graph_service as module

        with catalogue.using_language("spanish"), patch.object(module, "located") as located:
            absent = self.denied(module.search, self.leaf, {}, {}, self.selected())
            conflict = self.denied(module.search, self.leaf, {"--query": "opaque", "--id": "n_fixture"}, {}, self.selected())
            mode = self.denied(module.search, self.leaf, {"--query": "opaque", "--mode": "bad"}, {}, self.selected())
            number = self.denied(module.positive_integer, {"--limit": "not a number"}, "--limit", 50, "graph.rows_limit")
            self.assertIn(catalogue.surface_flag("--query"), absent.fields["required_action"])
            self.assertIn(catalogue.surface_flag("--id"), conflict.fields["required_action"])
            self.assertIn(catalogue.word("choice.graph_mode.neighbourhood"), mode.fields["required_action"])
            self.assertIn(catalogue.surface_flag("--limit"), number.fields["required_action"])
        located.assert_not_called()
        self.assertEqual(mode.fields["allowed"], list(module.reads.MODES))
        self.assertEqual(mode.fields["value"], "bad")
        self.assertEqual(number.fields["flag"], "--limit")
        self.assertEqual(number.fields["value"], "not a number")
        self.assertIn("50 (graph.rows_limit)", number.fields["required_action"])

    def test_graph_refresh_changes_only_display_command(self):
        from kaizen_components.manage import graph_service as module

        selected = self.selected()
        registration = {"store_path": "db/opaque.db", "page_path": "graph/opaque", "built": "stamp"}
        connection = Mock()
        with catalogue.using_language("spanish"), patch.object(module, "registered", return_value=registration), \
                patch.object(module, "verified", return_value=None), patch.object(module.store, "open_readonly", return_value=connection), \
                patch.object(module.store, "build_facts", return_value={"identity": "owner"}), \
                patch.object(module.store, "revisions", return_value=[1]), \
                patch.object(module.store, "revision_extraction", return_value={}), \
                patch.object(module.reads, "freshness", return_value={"dirty": False}), \
                patch.object(module, "write_chooser", return_value="graph/opaque/index.html"), patch.object(module, "derive") as derive:
            result = module.select({}, selected, None)
        derive.assert_not_called()
        connection.close.assert_called_once()
        self.assertEqual(result["state"], "loaded")
        self.assertEqual(result["store"]["path"], registration["store_path"])
        self.assertTrue(result["refresh"].startswith("kaizen.py gestionar grafo conciliar "))
        self.assertTrue(result["refresh"].endswith("'D:/owner --repository ñ'"))

    def test_gui_selection_is_localized_without_launch(self):
        from kaizen_components.manage import gui_service as module

        for language in ("english", "spanish"):
            with self.subTest(language=language), catalogue.using_language(language), patch.object(module, "_spawn") as spawn:
                for options in ({}, {"--model": True, "--reprose": True}):
                    denied = self.denied(module._gui, self.leaf, "monitor", options)
                    self.assertEqual(denied.code, "DENIED_INTERFACE_SELECTION")
                    self.assertIn(catalogue.surface_flag("--model"), denied.fields["required_action"])
                    self.assertIn(catalogue.surface_flag("--reprose"), denied.fields["required_action"])
                spawn.assert_not_called()
        self.assertTrue(module._WINDOWS["monitor"]["--model"]["remedy"].startswith("runtime.manage.adapters."))

    def test_gui_startup_failure_keeps_private_argv_and_upstream_names(self):
        from kaizen_components.manage import gui_service as module
        from kaizen_components.reprose_engine.campaign import configuration

        child = Mock(pid=4321)
        child.poll.return_value = 7
        log = Path("work") / "opaque-owner.log"
        with catalogue.using_language("spanish"), patch.object(module, "_interpreter", return_value="private/pythonw.exe"), \
                patch.object(module, "_log_path", return_value=log), patch.object(module, "_spawn", return_value=child) as spawn, \
                patch.object(module.time, "sleep") as sleep, patch.object(configuration, "shown_location", side_effect=str):
            denied = self.denied(module._gui, self.leaf, "monitor", {"--model": True})
        spawn.assert_called_once_with(["private/pythonw.exe", "-m", "kaizen_components.model_monitor_window"], log)
        sleep.assert_called_once_with(module._STARTUP_GRACE_SECONDS)
        self.assertEqual(denied.fields["interface"], "model")
        self.assertEqual(denied.fields["exit_status"], 7)
        self.assertEqual(denied.fields["log"], str(log))
        self.assertIn("terminó con el estado 7", denied.fields["message"])
        self.assertIn("última línea del registro", denied.fields["required_action"])

    def test_gui_campaign_switch_is_canonical_in_private_launch(self):
        from kaizen_components.manage import gui_service as module
        from kaizen_components import paths
        from kaizen_components.reprose_engine import campaign_layout
        from kaizen_components.reprose_engine.campaign import configuration

        root = Mock()
        root.is_dir.return_value = True
        child = Mock(pid=4321)
        child.poll.return_value = None
        log = Path("work") / "opaque-campaign.log"
        with catalogue.using_language("spanish"), patch.object(module, "_interpreter", return_value="private/pythonw.exe"), \
                patch.object(module, "_log_path", return_value=log), patch.object(module, "_spawn", return_value=child) as spawn, \
                patch.object(module.time, "sleep"), patch.object(configuration, "shown_location", side_effect=str), \
                patch.object(paths, "resolve_declared_path", return_value=root), \
                patch.object(campaign_layout, "work_folder", return_value=root), \
                patch.object(campaign_layout, "require_work_folder", return_value=root):
            result = module._gui(self.leaf, "monitor", {"--reprose": True, "--campaign-root": "owner {ñ}"})
        self.assertEqual(spawn.call_args.args[0][-2:], ["--campaign-root", str(root)])
        self.assertEqual(result["interface"], "reprose")
        self.assertEqual(result["pid"], 4321)
        self.assertIn("se ejecuta de forma independiente", result["message"])

    def test_fleet_missing_node_preserves_known_ids(self):
        from kaizen_components.manage import fleet_service as module

        with catalogue.using_language("spanish"), patch.object(module, "_identifier", return_value="node_missing"), \
                patch.object(module, "_roster", return_value={"nodes": [{"node_id": "owner_ñ"}]}):
            denied = self.denied(module._fleet, self.leaf, "return", {})
        self.assertEqual(denied.fields["node_id"], "node_missing")
        self.assertEqual(denied.fields["known"], ["owner_ñ"])
        self.assertIn("gestionar flota buscar", denied.fields["required_action"])

    def test_skill_admission_has_localized_recovery_and_canonical_actions(self):
        from kaizen_components.manage import skill_dispatch as module

        for language in ("english", "spanish"):
            with self.subTest(language=language), catalogue.using_language(language), \
                    patch.object(module, "_skill_store_root", return_value=Path("work")):
                confirm = self.denied(module._require_skill_plan_confirmation, SimpleNamespace(confirm_plan="opaque"))
                self.assertIn(catalogue.surface_flag("--input_json"), confirm.fields["required_action"])
                for verb in ("register", "rebuild"):
                    denied = self.denied(module._skill_management_dispatch, verb, SimpleNamespace(action="unsupported"))
                    self.assertEqual(denied.code, "DENIED_USAGE")
                    expected = ("status", "plan", "apply") if language == "english" else ("estado", "planificar", "aplicar")
                    for action in expected:
                        self.assertIn(action, denied.fields["message"])
                    self.assertIn("plan" if language == "english" else "planificar", confirm.fields["required_action"])
                    self.assertIn(catalogue.surface_flag("--help"), denied.fields["required_action"])

    def test_skill_context_guidance_is_localized_before_any_transaction(self):
        from kaizen_components.skill_context_management import sync as module

        plan = {"records": [], "hosts": ["codex"], "plan_sha256": "a" * 64}
        expected = {
            "english": ("name action plan or apply in the --input_json payload",
                        "rerun apply naming confirm_plan with this plan_sha256 in the --input_json payload",
                        "inspect the recomputed plan and confirm its current hash"),
            "spanish": ("indica acción planificar o aplicar en los datos de --entrada_json",
                        "vuelve a ejecutar aplicar indicando confirmar_plan con este plan_sha256 en los datos de --entrada_json",
                        "inspecciona el plan recalculado y confirma su hash actual"),
        }
        for language, guidance in expected.items():
            with self.subTest(language=language), catalogue.using_language(language), \
                    patch.object(module, "_plan", return_value=(copy.deepcopy(plan), None)) as planned, \
                    patch.object(module, "link_parity", return_value={"opaque": "owner-{ñ}"}), \
                    patch.object(module, "_require_context_tables") as tables, patch.object(module, "write_tx") as write:
                invalid = self.denied(module.context_sync, SimpleNamespace(action="owner-{ñ}"))
                planned.assert_not_called()
                absent = self.denied(module.context_sync, SimpleNamespace(action="apply"))
                mismatch = self.denied(module.context_sync, SimpleNamespace(action="apply", confirm_plan="b" * 64))
                tables.assert_not_called()
                write.assert_not_called()
            self.assertEqual(invalid.fields["action"], "owner-{ñ}")
            self.assertEqual(invalid.fields["allowed"], ["plan", "apply"])
            self.assertEqual(absent.fields["plan_sha256"], plan["plan_sha256"])
            self.assertEqual(mismatch.fields["confirmed_plan_sha256"], "b" * 64)
            self.assertEqual(mismatch.fields["observed_plan_sha256"], plan["plan_sha256"])
            for denied, code, text in zip((invalid, absent, mismatch),
                    ("DENIED_SKILL_CONTEXT_ACTION_INVALID", "DENIED_SKILL_CONTEXT_CONFIRM_REQUIRED",
                     "DENIED_SKILL_CONTEXT_PLAN_MISMATCH"), guidance):
                self.assertEqual((denied.code, denied.exit_code), (code, 2))
                self.assertEqual(denied.fields["required_action"], text)

    def test_skill_context_stored_summaries_and_hashes_are_language_invariant(self):
        from kaizen_components.skill_context_management import sync as module

        record = {"name": "owner-{ñ}", "description": "planificar {exact}",
                  "skill_md_relpath": "opaque/SKILL.md", "skill_sha256": "c" * 64,
                  "package_sha256": "d" * 64, "validation_status": "valid", "validation_errors": [],
                  "publication_status": "published", "publication_reason": "owner_reason", "content_hash": "e" * 64,
                  "surfaces": [{"host": "codex", "surface_relpath": ".agents/opaque", "path_kind": "junction",
                                "validation_status": "correct", "content_hash": "f" * 64}]}
        plan = {"records": [record], "hosts": ["codex"], "plan_sha256": "a" * 64,
                "inventory_hash": "b" * 64, "skill_count": 1, "surface_count": 1}
        results, statements = [], []
        for language in ("english", "spanish"):
            connection = Mock()
            with catalogue.using_language(language), patch.object(module, "_plan", return_value=(copy.deepcopy(plan), None)), \
                    patch.object(module, "link_parity", return_value={"opaque": "owner-{ñ}"}), \
                    patch.object(module, "_require_context_tables"), \
                    patch.object(module, "_read_current_rows", return_value=(None, [], [])), \
                    patch.object(module, "_verify_current_integrity"), \
                    patch.object(module, "new_id", side_effect=lambda prefix: prefix + "_fixture"), \
                    patch.object(module, "now", return_value="2026-10-02T01:03:01+00:00"), \
                    patch.object(module, "write_tx", side_effect=lambda operation: operation(connection, 0)) as write:
                results.append(module.context_sync(SimpleNamespace(action="apply", confirm_plan="A" * 64)))
                write.assert_called_once()
                statements.append(connection.execute.call_args_list)
        self.assertEqual(results[0], results[1])
        self.assertEqual(statements[0], statements[1])
        self.assertEqual(results[0]["action"], "apply")
        self.assertEqual(results[0]["plan_sha256"], "a" * 64)
        sync_rows = [call.args[1] for call in statements[0] if call.args[0].startswith("INSERT INTO skill_context_syncs ")]
        event_rows = [call.args[1] for call in statements[0] if call.args[0].startswith("INSERT INTO skill_context_events ")]
        self.assertEqual(len(sync_rows), 1)
        self.assertEqual(sync_rows[0][10], "Validated skill context snapshot applied.")
        self.assertEqual([row[5] for row in event_rows], ["Skill context added.", "Skill context snapshot applied."])
        self.assertEqual(event_rows[0][4], record["name"])
        self.assertEqual(sync_rows[0][-1], module.utc_text_hash({"status": "complete", "plan_hash": "a" * 64,
                         "inventory_hash": "b" * 64, "skill_count": 1, "surface_count": 1, "hosts": ["codex"]}))

    def test_skill_owned_missing_names_and_upstream_errors_keep_opaque_text(self):
        from kaizen_components.manage import skill_dispatch as module
        from kaizen_components import skill_management

        with catalogue.using_language("spanish"), patch.object(module, "_skill_store_root", return_value=Path("work")), \
                patch.object(skill_management, "validation_status", return_value={"packages": []}):
            missing = self.denied(module._skill_management_dispatch, "search", SimpleNamespace(skill=["owner-{ñ}"]))
        self.assertEqual(missing.fields["message"], "no se encontraron las habilidades solicitadas en el almacén: owner-{ñ}")
        opaque = "upstream {exact} --query ñ"
        with catalogue.using_language("spanish"), patch.object(module, "_skill_store_root", return_value=Path("work")), \
                patch.object(skill_management, "validation_status", side_effect=skill_management.SkillManagementError(opaque)):
            denied = self.denied(module._skill_management_dispatch, "search", SimpleNamespace())
        self.assertEqual(denied.fields["message"], opaque)

    def test_vector_admission_preserves_values_without_touching_models(self):
        from kaizen_components.manage import vector_commands as module

        with catalogue.using_language("spanish"), patch.object(module, "status_read") as status, \
                patch.object(module, "load_code_vector_configuration") as config:
            denied = self.denied(module.code_vectors, SimpleNamespace(action="owner-{ñ}"))
            path = self.denied(module._portable_directory, "../owner-{ñ}")
            with patch.dict(module.os.environ, {"DEVROOT": ""}):
                root = self.denied(module._devroot, SimpleNamespace())
        status.assert_not_called()
        config.assert_not_called()
        self.assertIn(repr("owner-{ñ}"), denied.fields["message"])
        self.assertIn("gestionar vector --ayuda", denied.fields["required_action"])
        self.assertEqual(path.fields["directory"], "../owner-{ñ}")
        self.assertIn("DEVROOT", root.fields["required_action"])

    def test_backend_admission_preserves_lane_identities_and_refuses_before_write(self):
        from kaizen_components import backend_registry as module

        with catalogue.using_language("spanish"), patch.object(module, "write_tx") as write, \
                patch.object(module, "_assert_transport") as transport:
            for payload in ({}, {"base_url": "opaque"}, {"base_url": "opaque", "model": "owner", "lanes": []},
                            {"base_url": "opaque", "model": "owner", "lanes": [module.LANES[0]], "priority": True}):
                denied = self.denied(module.add_endpoint, payload)
                self.assertEqual(denied.exit_code, 2)
            invalid = self.denied(module._clean_lanes, ["owner-lane"])
        write.assert_not_called()
        transport.assert_not_called()
        self.assertEqual(invalid.fields["lane"], "owner-lane")
        self.assertEqual(invalid.fields["allowed"], list(module.LANES))
        self.assertIn("|".join(module.LANES), invalid.fields["required_action"])

    def test_backend_generated_stored_summary_and_hash_are_language_invariant(self):
        from kaizen_components import backend_registry as module

        payload = {"base_url": "https://owner.invalid/{ñ}", "model": "opaque-model", "lanes": [module.LANES[0]]}
        results, summaries = [], []
        for language in ("english", "spanish"):
            with catalogue.using_language(language), patch.object(module, "write_tx") as write, \
                    patch.object(module, "_assert_transport"), patch.object(module, "validate_record"), \
                    patch.object(module, "validate_text_fields") as text_fields, patch.object(module, "assert_redacted"), \
                    patch.object(module, "new_id", return_value="be_fixture"), patch.object(module, "now", return_value="fixed"), \
                    patch.object(module, "_memo_dirty"):
                results.append(module.add_endpoint(copy.deepcopy(payload)))
                summaries.append(text_fields.call_args.args[0])
                self.assertEqual(write.call_count, 1)
        self.assertEqual(results[0], results[1])
        self.assertEqual(summaries, [{"summary": f"Backend endpoint {payload['base_url']} ({module.LANES[0]})."}] * 2)

    def test_gui_static_map_does_not_resolve_language_at_import(self):
        from kaizen_components import language_text
        from kaizen_components.manage import gui_service

        name = "kaizen_components.manage._adapter_import_fixture"
        spec = importlib.util.spec_from_file_location(name, gui_service.__file__)
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {name: module}), patch.object(sys, "dont_write_bytecode", True), \
                patch.object(language_text, "word", side_effect=AssertionError("eager language lookup")):
            spec.loader.exec_module(module)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.manage.graph_service", "kaizen_components.manage.gui_service",
                 "kaizen_components.manage.fleet_service", "kaizen_components.manage.skill_dispatch",
                 "kaizen_components.manage.vector_commands", "kaizen_components.backend_registry",
                 "kaizen_components.skill_context_management.sync"],
}
