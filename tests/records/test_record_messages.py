"""Record guidance changes language without altering stored or machine identities."""
import copy
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi import catalogue


COMPONENT_ROOT = Path(catalogue.__file__).resolve().parents[2]


class RecordMessageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, "pack_name", return_value="english"))

    def denial(self, operation, *args, exit_code=2, **kwargs):
        with self.assertRaises(KaizenDenied) as caught:
            operation(*args, **kwargs)
        self.assertEqual(caught.exception.exit_code, exit_code)
        return caught.exception

    def test_invalid_plan_tasks_and_annotation_purge_never_open_transactions(self):
        from kaizen_components.scope import plan_authoring
        from kaizen_components.manage import annotation_records

        with catalogue.using_language("spanish"), patch.object(plan_authoring, "_plan_definition", return_value={}), \
                patch.object(plan_authoring, "write_tx") as create, patch.object(annotation_records, "write_tx") as purge:
            invalid = self.denial(plan_authoring.create_plan, {"tasks": ["opaque input"]})
            empty = self.denial(annotation_records.purge_annotations, {"annotation_ids": []})
        self.assertEqual(invalid.code, "DENIED_TASKLIST_TYPE")
        self.assertEqual(invalid.fields["required_action"], "tasks debe ser una matriz de objetos")
        self.assertEqual(empty.code, "DENIED_ANNOTATION_PURGE_EMPTY")
        self.assertIn("lista de ids no vacía", empty.fields["required_action"])
        create.assert_not_called()
        purge.assert_not_called()

    def test_rehash_constant_is_lazy_and_preserves_changed_columns(self):
        from kaizen_components.scope import rehash

        before = {"id": "pr_fixture", "body": "Owner bytes {keep}", "content_hash": "a" * 64}
        after = {**before, "body": "Unexpected bytes", "content_hash": "b" * 64}
        connection = Mock()
        for language, action in (
            ("english", "the rehash was rolled back and nothing changed; stop and report the difference to the owner"),
            ("spanish", "se revirtió el recálculo de hashes y no cambió nada; detente e informa la diferencia al propietario"),
            ("english", "the rehash was rolled back and nothing changed; stop and report the difference to the owner"),
        ):
            with self.subTest(language=language), catalogue.using_language(language), patch.object(rehash, "_row", return_value=after):
                denied = self.denial(rehash._require_written, connection, "plan_revision", before,
                                     {"content_hash": "b" * 64}, exit_code=1)
            self.assertEqual(denied.fields, {"table": "plan_revision", "id": "pr_fixture", "columns": ["body"],
                                             "required_action": action})
        connection.execute.assert_not_called()

    def test_rehash_guard_recovery_translates_command_but_corruption_reason_is_canonical(self):
        from kaizen_components.scope import rehash

        connection = Mock()
        with catalogue.using_language("spanish"), patch.object(rehash, "_guard", return_value=None):
            guard = self.denial(rehash._restamp, connection, {"kind": "plan", "updates": {"pr_fixture": {}}}, exit_code=1)
            missing = self.denial(rehash._change, "plan", {"id": "p_fixture", "current_revision_id": "missing"}, [], [], exit_code=1)
        self.assertEqual(guard.code, "DENIED_REHASH_GUARD_MISSING")
        self.assertEqual(guard.fields["table"], "plan_revision")
        self.assertIn("`gestionar base_de_datos conciliar`", guard.fields["required_action"])
        self.assertEqual(missing.fields["reason"], "current_revision_missing")
        self.assertEqual(missing.fields["record_id"], "p_fixture")
        self.assertTrue(missing.fields["required_action"].startswith("detente e informa"))
        connection.execute.assert_not_called()

    def test_annotation_line_reasons_preserve_field_identifiers_and_numeric_bounds(self):
        from kaizen_components import annotation_records as module

        cases = (({"line_start": 1}, "line_start y line_end se indican juntos"),
                 ({"line_start": True, "line_end": 2}, "line_start debe ser un entero"),
                 ({"line_start": 2, "line_end": 1}, "line_start es al menos 1 y line_end es mayor o igual que line_start"))
        with catalogue.using_language("spanish"):
            for payload, reason in cases:
                with self.subTest(payload=payload):
                    denied = self.denial(module._line_range, payload)
                    self.assertEqual(denied.code, "DENIED_ANNOTATION_LINES")
                    self.assertEqual(denied.fields["reason"], reason)
                    self.assertIn("1 menor o igual que line_start", denied.fields["required_action"])
            self.assertEqual(module._line_range({"line_start": 1, "line_end": 2}), (1, 2))
            invalid = self.denial(module._code_target, {}, "../owner {path}.py")
        self.assertEqual(invalid.fields["target_id"], "../owner {path}.py")
        self.assertEqual(invalid.fields["reason"], "el destino debe ser una ruta relativa a la carpeta del proyecto")

    def test_annotation_line_bounds_capture_numbers_without_reading_workspace_files(self):
        from kaizen_components import annotation_records as module

        root = MagicMock()
        file = root.__truediv__.return_value
        file.is_file.return_value = True
        file.read_bytes.return_value = "uno\ndos\n".encode("utf-8")
        with catalogue.using_language("spanish"), patch.object(module, "SOURCE_ROOT", root):
            denied = self.denial(module._code_target, {"line_start": 2, "line_end": 4}, "ñ.py")
        self.assertEqual(denied.fields["reason"], "las líneas 2-4 exceden las 2 líneas del archivo")
        file.read_bytes.assert_called_once_with()

    def test_annotation_proximity_localizes_display_and_preserves_annotation_bytes(self):
        from kaizen_components import annotation_records as module
        from kaizen_components import configuration_settings

        record = {name: None for name in module._ANNOTATION_COLUMNS}
        record.update(id="an_fixture", target_type="task", target_id="t_fixture", body="Owner {body} --consulta ñ",
                      content_hash="a" * 64, created_at="2026-10-01T00:00:00Z")
        connection = Mock()
        connection.execute.return_value.fetchall.return_value = [tuple(record[name] for name in module._ANNOTATION_COLUMNS)]
        with catalogue.using_language("spanish"), \
                patch.object(module, "read_retry", side_effect=lambda reader: reader(connection)), \
                patch.object(module, "_proximity_levels", return_value=[("task", "task", "t_fixture"), ("goal", "goal", None)]), \
                patch.object(configuration_settings, "boolean", return_value=False):
            result = module.proximity_annotations("t_fixture", 10)
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["anchor"], "t_fixture")
        self.assertEqual(result["levels"][0]["records"][0], {**record, "label": "memory"})
        self.assertEqual(result["levels"][1]["level"], "goal")
        self.assertEqual(result["levels"][1]["note"], "no se puede derivar un registro de objetivo desde esta posición")
        self.assertTrue(result["ordering"].startswith("proximidad: tarea"))
        self.assertTrue(result["authority"].startswith("la memoria informa"))
        self.assertEqual(result["vector_coverage"]["available"], False)
        self.assertEqual(result["vector_coverage"]["note"], "no hay vectores de anotaciones; los resultados son solo léxicos")

    def test_missing_ids_queries_and_gotcha_plan_stop_before_effects(self):
        from kaizen_components import task_records
        from kaizen_components.adapt import learning_records
        from kaizen_components.manage import gotcha_records

        with catalogue.using_language("spanish"), \
                patch.object(task_records, "fetch_all") as task_read, patch.object(learning_records, "write_tx") as learning_write, \
                patch.object(gotcha_records, "write_tx") as gotcha_write:
            query = self.denial(task_records.query_records, "learning", SimpleNamespace(query=None))
            learning = self.denial(learning_records.revise_learning, SimpleNamespace(id=None))
            admission = Mock()
            gotcha = self.denial(gotcha_records.revise_gotcha, SimpleNamespace(id="gc_fixture", fix_plan_id="  "), admitted=admission)
        self.assertEqual(query.fields["required_action"], "vuelve a enviar la solicitud con --consulta")
        self.assertEqual(learning.fields["required_action"], "indica el registro con --id")
        self.assertEqual(gotcha.fields["field"], "fix_plan_id")
        self.assertEqual(gotcha.fields["expected"], "identificador no vacío o null")
        self.assertEqual(gotcha.fields["required_action"], "indica fix_plan_id como un id de plan no vacío u omítelo")
        for operation in (task_read, learning_write, gotcha_write, admission):
            operation.assert_not_called()

    def test_learned_trace_localizes_only_transient_narrative_wrappers(self):
        from kaizen_components import task_records

        summaries = ("Observed {raw} --id ñ", "Conclusion --consulta {raw}", "Rule {raw} --query")
        rows = [("ld_fixture", "Title", summaries[1], "2026-10-01T00:00:00Z", "lg_fixture"),
                ("lg_fixture", "Observation", summaries[0]), ("gc_fixture", "Rule", summaries[2])]
        results = []
        for language, labels in (("english", ("LEARNING", "LEARNED", "GOTCHA")),
                                 ("spanish", ("APRENDIZAJE", "LECCIÓN", "PRECAUCIÓN"))):
            with catalogue.using_language(language), patch.object(task_records, "fetch_one", side_effect=copy.deepcopy(rows)):
                record = task_records.learned_context("ld_fixture")["record"]
            self.assertEqual(record.pop("narrative"), " -> ".join(f"{label}: {summary}" for label, summary in zip(labels, summaries)))
            results.append(record)
        self.assertEqual(results[0], results[1])

    def test_promotion_generated_definitions_hash_inputs_and_provenance_remain_equal(self):
        from kaizen_components.verify import learned_records as module

        args = SimpleNamespace(learning_id="lg_fixture", root_cause="Observed cause with owner {literal} bytes.",
                               rejected_alternative="Rejected cause with owner --consulta bytes.", evidence_paths=[])
        captures = []
        for language in ("english", "spanish"):
            connection = Mock()
            connection.execute.return_value.fetchone.side_effect = [("tool", "Title", "Summary", "Body", "t_fixture"), None]
            with catalogue.using_language(language), patch.object(module, "write_tx", side_effect=lambda operation: operation(connection, 0)), \
                    patch.object(module, "new_id", side_effect=["ld_fixture", "ldr_fixture"]), \
                    patch.object(module, "now", return_value="2026-10-01T00:00:00Z"), \
                    patch.object(module, "validate_text_fields"), patch.object(module, "citations", return_value=[]), \
                    patch.object(module, "resolve_evidence", return_value=([{"artifact_id": "a_fixture"}], "e" * 64)), \
                    patch.object(module, "_fields", side_effect=lambda supplied, **fields: fields), \
                    patch.object(module, "validate_lifecycle_schema"), patch.object(module, "revision_hash", return_value="h" * 64) as hashed, \
                    patch.object(module, "insert_lifecycle_conn") as inserted:
                result = module.promote_learning_to_learned(args)
            captures.append((result, hashed.call_args, inserted.call_args.kwargs))
            self.assertTrue(all(call.args[0].startswith("SELECT") for call in connection.execute.call_args_list))
        self.assertEqual(captures[0], captures[1])
        fields = captures[0][2]["fields"]
        self.assertEqual(fields["title"], "Root cause of LEARNING lg_fixture")
        self.assertEqual(fields["body"], f"Root cause: {args.root_cause}\n\nRuled out: {args.rejected_alternative}")
        self.assertEqual(fields["leaf"], "verify learned create")
        self.assertEqual(captures[0][2]["extra"]["evidence_ids"], '["a_fixture"]')

    def test_blocker_cursor_and_missing_id_keep_canonical_scope(self):
        from kaizen_components.adapt import blocker_records as module

        with catalogue.using_language("spanish"), patch.object(module, "decode_page_cursor", return_value=["", "id"]), \
                patch.object(module, "read_retry") as reader, patch.object(module, "load_payload", return_value={}):
            cursor = self.denial(module.list_blockers, {})
            missing = self.denial(module.blocker_command, SimpleNamespace(action="read", id=None))
        self.assertEqual(cursor.code, "DENIED_CURSOR_INVALID")
        self.assertTrue(cursor.fields["scope"].startswith("blockers:"))
        self.assertEqual(cursor.fields["required_action"], "usa el next_cursor exacto que devolvió esta acción de listado")
        self.assertEqual(missing.fields["required_action"], "indica --id")
        reader.assert_not_called()

    def test_delegation_maps_switch_lazily_and_preserve_codes_verdicts_and_facts(self):
        from kaizen_components.verify import delegation_check_text as module

        opaque = {"artifact_id": "a_fixture", "sha256": "a" * 64, "reason": "Provider --help {text} ñ"}
        english = {}
        for language in ("english", "spanish", "english"):
            with catalogue.using_language(language):
                for code in module.MESSAGES:
                    denied = self.denial(module.deny, code, **opaque)
                    self.assertEqual(denied.code, code)
                    self.assertEqual({key: denied.fields[key] for key in opaque}, opaque)
                    action = denied.fields["required_action"]
                    if language == "english":
                        self.assertEqual(english.setdefault(code, action), action)
                    else:
                        self.assertNotEqual(english[code], action)
                for code, (state, _key) in module.FINDINGS.items():
                    finding = module.finding(code, **opaque)
                    self.assertEqual({key: finding[key] for key in opaque}, opaque)
                    self.assertEqual((finding["code"], finding["verdict"]), (code, state))
                    action = finding["required_action"]
                    if language == "english":
                        self.assertEqual(english.setdefault(code, action), action)
                    else:
                        self.assertNotEqual(english[code], action)
                        self.assertNotIn("{command_", action)
                self.assertEqual(module.verdict([module.finding("DELEGATION_CHECK_FAILED")]), "failed")
            if language == "spanish":
                with catalogue.using_language(language):
                    denied = self.denial(module.deny, "DENIED_DELEGATION_REVIEW_BINDING")
                self.assertIn("verificar delegación comprobar", denied.fields["required_action"])
        self.assertEqual(module.verdict([]), "passed")

    def test_constant_and_map_owners_do_not_resolve_language_at_import(self):
        for relative in ("scope/rehash.py", "verify/delegation_check_text.py"):
            name = "kaizen_components._record_language_import_fixture"
            spec = importlib.util.spec_from_file_location(name, COMPONENT_ROOT / relative)
            module = importlib.util.module_from_spec(spec)
            with self.subTest(module=relative), patch.dict(sys.modules, {name: module}), \
                    patch.object(sys, "dont_write_bytecode", True), \
                    patch.object(catalogue, "fallback_word", side_effect=AssertionError("eager language resolution")):
                spec.loader.exec_module(module)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.scope.task_revision",
                 "kaizen_components.scope.plan_authoring", "kaizen_components.scope.rehash",
                 "kaizen_components.annotation_records", "kaizen_components.manage.annotation_records",
                 "kaizen_components.task_records",
                 "kaizen_components.adapt.learning_records", "kaizen_components.verify.learned_records",
                 "kaizen_components.manage.gotcha_records", "kaizen_components.adapt.blocker_records",
                 "kaizen_components.verify.delegation_check_text"],
}
