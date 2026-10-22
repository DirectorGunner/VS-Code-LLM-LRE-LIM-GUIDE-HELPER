"""Runtime wording changes language without changing canonical data or bootstrap imports."""
import builtins
import copy
import importlib.util
from pathlib import Path
from string import Formatter
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi import catalogue
from kaizen_components.savmi.contract import LEAVES


COMPONENT_ROOT = Path(catalogue.__file__).resolve().parents[2]


class RuntimeLanguageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, "pack_name", return_value="english"))

    def denial(self, operation, *args, **kwargs):
        with self.assertRaises(KaizenDenied) as caught:
            operation(*args, **kwargs)
        self.assertEqual(caught.exception.exit_code, 2)
        return caught.exception

    def isolated_import(self, relative):
        """Execute the real source with its package context, without a cached result or pyc writes."""
        name = "kaizen_components._runtime_language_import_fixture"
        spec = importlib.util.spec_from_file_location(name, COMPONENT_ROOT / relative)
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {name: module}), patch.object(sys, "dont_write_bytecode", True):
            spec.loader.exec_module(module)
        return module

    def test_shared_service_remedies_switch_language_and_preserve_owner_gate(self):
        from kaizen_components.savmi.service_errors import _deferred, _no_records

        leaf = LEAVES[("scope", "plan", "create")]
        for language, phrase in (("english", "owner decision gate"), ("spanish", "decisión registrada")):
            with self.subTest(language=language), catalogue.using_language(language):
                denial = _deferred(leaf, "Owner {text}", "gate_123")
                self.assertIn(phrase, denial.fields["required_action"])
                self.assertEqual(denial.fields["reason"], "Owner {text}")
                self.assertEqual(denial.fields["owner_gate"], "gate_123")
                self.assertEqual(denial.code, "DENIED_DEFERRED_SURFACE")
                no_records = _no_records(leaf)
                self.assertEqual(no_records.code, "DENIED_NO_RECORD_IDS")
                self.assertIn("no records" if language == "english" else "no expone registros",
                              no_records.fields["required_action"])

    def test_usage_denial_default_help_uses_selected_flag_and_preserves_override(self):
        from kaizen_components.denials import usage_denial

        for language, expected in (("english", "run --help and resubmit"),
                                   ("spanish", "ejecuta --ayuda y vuelve a enviar la solicitud")):
            with self.subTest(language=language), catalogue.using_language(language):
                denied = usage_denial("Opaque {message}")
                self.assertEqual(denied.fields["message"], "Opaque {message}")
                self.assertEqual(denied.fields["required_action"], expected)
                self.assertEqual(denied.exit_code, 2)
                self.assertEqual(usage_denial("x", required_action="Explicit {owner}").fields["required_action"],
                                 "Explicit {owner}")
                self.assertIsNone(usage_denial("x", required_action=None).fields["required_action"])
                self.assertEqual(usage_denial("x", required_action="").fields["required_action"], "")

    def test_english_request_denial_retains_its_exact_public_fields(self):
        from kaizen_components.savmi.request import _required_field

        denied = self.denial(_required_field, {}, "title", LEAVES[("scope", "plan", "create")])
        self.assertEqual(denied.code, "DENIED_REQUIRED_FIELDS")
        self.assertEqual(denied.fields, {
            "fields": ["title"], "leaf": "scope plan create",
            "required_action": "supply a nonblank title in --input_json",
        })

    def test_real_spanish_request_denial_translates_wording_and_executable_flag(self):
        from kaizen_components.savmi.request import _required_field

        with catalogue.using_language("spanish"):
            denied = self.denial(_required_field, {}, "title", LEAVES[("scope", "plan", "create")])
        self.assertEqual(denied.code, "DENIED_REQUIRED_FIELDS")
        self.assertEqual(denied.fields, {
            "fields": ["title"], "leaf": "scope plan create",
            "required_action": "proporciona un valor no vacío para title en --entrada_json",
        })

    def test_field_captures_and_invalid_numeric_values_remain_exact(self):
        from kaizen_components import planning_support

        field = "field{literal} --id título"
        for language, prefix in (("english", "supply nonblank "), ("spanish", "proporciona un valor no vacío para ")):
            with self.subTest(language=language), catalogue.using_language(language):
                denied = self.denial(planning_support.required_text, {}, field)
                self.assertEqual(denied.fields["fields"], [field])
                self.assertEqual(denied.fields["required_action"], prefix + field)
                invalid = self.denial(planning_support.positive_int, {"count": True}, "count")
                self.assertEqual(invalid.code, "DENIED_FIELD_VALUE")
                self.assertIs(invalid.fields["value"], True)
                self.assertEqual(invalid.fields["field"], "count")
                self.assertEqual(invalid.fields["expected"], "positive integer" if language == "english" else "entero positivo")

    def test_explicit_field_lists_keep_nested_addresses_and_translate_conjunction(self):
        from kaizen_components.plan_task_support import _task_definition

        for language, expected in (
            ("english", "supply nonblank tasks[0].title and tasks[0].summary"),
            ("spanish", "proporciona valores no vacíos para tasks[0].title y tasks[0].summary"),
        ):
            with self.subTest(language=language), catalogue.using_language(language):
                denied = self.denial(_task_definition, {}, where="tasks[0]")
                self.assertEqual(denied.fields["fields"], ["tasks[0].title", "tasks[0].summary"])
                self.assertEqual(denied.fields["required_action"], expected)

    def test_answer_dispatch_translates_the_actual_attribution_validator(self):
        from kaizen_components.scope import service, plan_qa_records

        options = {"--id": "pqa_fixture", "--set": ("answer=Texto original {owner}", "answered_by=unknown")}
        with catalogue.using_language("spanish"), patch.object(plan_qa_records, "plan_qa") as writer:
            denied = self.denial(service.execute, LEAVES[("scope", "answer", "create")], options)
        writer.assert_not_called()
        self.assertEqual(denied.code, "DENIED_FIELD_VALUE")
        self.assertEqual(denied.fields["field"], "answered_by")
        self.assertIn("indica quién respondió", denied.fields["required_action"])

    def test_profile_shape_validation_uses_the_real_spanish_remedy(self):
        from kaizen_components.session_record_store.mode_profiles import _validate_designated_roots

        with catalogue.using_language("english"):
            english = self.denial(_validate_designated_roots, "work")
        with catalogue.using_language("spanish"):
            spanish = self.denial(_validate_designated_roots, "work")
        self.assertEqual(english.code, "DENIED_MODE_PROFILE_ROOTS")
        self.assertEqual(spanish.code, english.code)
        self.assertEqual(english.fields["required_action"],
                         "designated_write_roots must be a JSON list of data-root-relative paths")
        self.assertEqual(spanish.fields["required_action"],
                         "designated_write_roots debe ser una lista JSON de rutas relativas al directorio raíz de datos")

    def test_citation_shape_and_line_errors_translate_without_changing_citations(self):
        from kaizen_components.citation_grammar import parse_citation, format_citation

        source = "docs/README.md:2-4 @abcdef1 #abcdef"
        for language in ("english", "spanish"):
            with self.subTest(language=language), catalogue.using_language(language):
                self.assertEqual(format_citation(parse_citation(source)), source)
                invalid = self.denial(parse_citation, "docs/README.md:0")
                self.assertEqual(invalid.code, "DENIED_CITATION_INVALID")
                self.assertEqual(invalid.fields["citation"], "docs/README.md:0")
                self.assertEqual(invalid.fields["reason"], "line range is invalid" if language == "english"
                                 else "el rango de líneas no es válido")
                shape = self.denial(parse_citation, "docs/README.md @invalid", admit=("commit", "timestamp"))
                self.assertIn("path[:line[-line]] [@edition] [#pincite]", shape.fields["reason"])
                self.assertIn("a commit or an ISO timestamp" if language == "english"
                              else "un commit o una marca de tiempo ISO", shape.fields["reason"])

    def test_remedy_maps_switch_language_without_module_reimport(self):
        from kaizen_components import delegation_text, blocker_evaluation_text

        original = delegation_text.message("payload_object")
        self.assertEqual(original, "supply payload_json as a JSON object")
        with catalogue.using_language("spanish"):
            self.assertEqual(delegation_text.message("payload_object"), "proporciona payload_json como un objeto JSON")
            denied = self.denial(blocker_evaluation_text.deny, "DENIED_BLOCKER_EVALUATION_REQUIRED",
                                 evaluation_id="be_fixture", observations="Owner {text} --id")
            self.assertEqual(denied.fields["evaluation_id"], "be_fixture")
            self.assertEqual(denied.fields["observations"], "Owner {text} --id")
            self.assertEqual(denied.fields["required_action"],
                             "registra la investigación e indica evaluation_id al resolver esta falla terminal")
        self.assertEqual(delegation_text.message("payload_object"), original)

    def test_map_contract_matches_registered_templates_and_resolves_every_key(self):
        from kaizen_components import delegation_text, blocker_evaluation_text

        maps = (delegation_text.MESSAGES, blocker_evaluation_text.MESSAGES)
        for mapping in maps:
            self.assertTrue(mapping)
            for key in mapping.values():
                self.assertIn(key, catalogue.ENGLISH_PACK)
        for key, catalogue_key in delegation_text.MESSAGES.items():
            required = {field for _, field, _, _ in Formatter().parse(catalogue.ENGLISH_PACK[catalogue_key])
                        if field is not None}
            self.assertEqual(required, set(delegation_text._MESSAGE_ARGUMENTS.get(key, {})))
        for language in ("english", "spanish"):
            with self.subTest(language=language), catalogue.using_language(language):
                for key in delegation_text.MESSAGES:
                    self.assertIsInstance(delegation_text.message(key), str)
                    self.assertNotIn("{command_", delegation_text.message(key))
                    self.assertNotIn("{flag_", delegation_text.message(key))
                for code in blocker_evaluation_text.MESSAGES:
                    denied = self.denial(blocker_evaluation_text.deny, code)
                    self.assertEqual(denied.code, code)
                    self.assertTrue(denied.fields["required_action"])

    def test_gated_area_keeps_its_gate_and_gives_an_executable_spanish_read_route(self):
        from kaizen_components.adapt import service
        from kaizen_components.savmi import parser, request

        with catalogue.using_language("spanish"), patch.object(request, "prepare_options") as prepare:
            denied = self.denial(service.execute, LEAVES[("adapt", "source", "search")], {})
            route = "alcance fuente buscar"
            self.assertIn(route, denied.fields["required_action"])
            self.assertEqual(parser.parse(route.split()).leaf, LEAVES[("scope", "source", "search")])
        prepare.assert_not_called()
        self.assertEqual(denied.code, "DENIED_UNDER_DEVELOPMENT")

    def test_bootstrap_imports_never_resolve_a_language(self):
        for relative in ("language_text.py", "delegation_text.py", "blocker_evaluation_text.py",
                         "citation_grammar.py", "blocker_evaluation_schema.py"):
            with self.subTest(module=relative), patch.object(catalogue, "pack_name", side_effect=AssertionError("eager setting")), \
                    patch.object(catalogue, "fallback_word", side_effect=AssertionError("eager wording")):
                self.isolated_import(relative)

    def test_lazy_wrapper_does_not_import_catalogue_or_configuration_at_module_load(self):
        ordinary_import = builtins.__import__

        def guarded_import(name, *args, **kwargs):
            if name.startswith("kaizen_components.savmi.catalogue") or "configuration_settings" in name:
                self.fail("language wrapper imported configured text during module load: " + name)
            return ordinary_import(name, *args, **kwargs)

        with patch.object(builtins, "__import__", side_effect=guarded_import):
            self.isolated_import("language_text.py")

    def test_broken_language_configuration_retains_the_original_denial_in_english(self):
        from kaizen_components.citation_grammar import parse_citation

        catalogue.forget()
        configuration_error = KaizenDenied("DENIED_CONFIGURATION_MISSING", {"path": "configuration.toml"}, exit_code=2)
        with patch.object(catalogue, "pack_name", side_effect=configuration_error) as setting:
            denied = self.denial(parse_citation, "")
        setting.assert_called()
        self.assertEqual(denied.code, "DENIED_CITATION_INVALID")
        self.assertEqual(denied.fields, {"citation": "", "reason": "empty citation"})

    def test_purge_saved_plan_hash_and_tamper_check_are_language_independent(self):
        from kaizen_components.manage import record_purge_apply, record_purge_planning, record_purge_tables

        saved = {
            "status": "OK", "operation": "record-purge", "action": "plan", "plan_version": record_purge_tables.PLAN_VERSION,
            "planned_at": "2026-10-01T00:00:00+00:00", "targets": [{"table": "plans", "record_ids": ["p_fixture"]}],
            "required_action": "save this complete JSON plan",
            "advisory_findings": [{"columns": [{"reason": "canonical stored description"}]}],
        }
        saved["plan_sha256"] = record_purge_planning._plan_sha256(saved)
        applied = {**saved, "action": "apply", "confirm_plan": saved["plan_sha256"]}
        original = copy.deepcopy(applied)
        for language in ("english", "spanish"):
            with self.subTest(language=language), catalogue.using_language(language):
                self.assertIs(record_purge_apply._validate_saved_plan(applied, saved["plan_sha256"]), applied)
                self.assertEqual(record_purge_planning._saved_plan_identity(applied), saved)
                self.assertEqual(applied, original)
                tampered = {**applied, "required_action": "changed stored bytes"}
                denied = self.denial(record_purge_apply._validate_saved_plan, tampered, saved["plan_sha256"])
                self.assertEqual(denied.code, "DENIED_PURGE_PLAN_STALE")
                self.assertEqual(denied.fields["recorded_plan_sha256"], saved["plan_sha256"])

    def test_delegation_body_and_packet_hash_keep_canonical_labels_and_owner_text(self):
        from kaizen_components.adapt.delegation_payload import assemble_body
        from kaizen_components.delegation_hashes import packet_hash

        assignment = "Owner bytes: título {field} --id\nDo not rewrite this text."
        sources = {"target_kind": "plan", "task_ids": ["task_fixture"], "plans": [{"specification": {
            "core": "# Diseño\nPreserve original specification bytes.",
            "sections": [{"key": "code", "path": "work/código.md", "covers": "owner wording", "load_when": "when needed"}],
        }}]}
        outputs = []
        for language in ("english", "spanish"):
            with catalogue.using_language(language):
                body = assemble_body(assignment, sources)
                row = {"id": "sp_fixture", "created_at": "2026-10-01T00:00:00+00:00", "packet_type": "request",
                       "target_id": "p_fixture", "request_id": None, "title": "Owner title", "summary": "Owner summary",
                       "body": body, "payload_json": '{"metadata":{"título":"owner"}}'}
                outputs.append((body, packet_hash(row)))
        self.assertEqual(outputs[0], outputs[1])
        self.assertTrue(outputs[0][0].startswith(assignment))
        self.assertIn("## Bound design specification", outputs[0][0])
        self.assertIn("## Conditional specification sections", outputs[0][0])

    def test_schema_storage_literal_and_ddl_do_not_depend_on_active_language(self):
        from kaizen_components.blocker_evaluation_text import STORAGE_MESSAGES

        self.assertEqual(STORAGE_MESSAGES, {"immutable": "blocker evaluation evidence is append-only"})
        with catalogue.using_language("english"):
            english = self.isolated_import("blocker_evaluation_schema.py").BLOCKER_EVALUATION_DDL
        with catalogue.using_language("spanish"):
            spanish = self.isolated_import("blocker_evaluation_schema.py").BLOCKER_EVALUATION_DDL
        self.assertEqual(english, spanish)
        self.assertTrue(any("RAISE(ABORT, 'blocker evaluation evidence is append-only')" in statement for statement in spanish))

    def test_upstream_error_text_and_machine_envelopes_are_not_translated(self):
        from kaizen_components.manage import record_purge_apply, record_purge_planning, record_purge_tables

        detail = "Provider detail: título {placeholder} --id unchanged"
        for language in ("english", "spanish"):
            with self.subTest(language=language), catalogue.using_language(language):
                date_parser = SimpleNamespace(fromisoformat=Mock(side_effect=ValueError(detail)))
                with patch.object(record_purge_apply, "datetime", date_parser):
                    denied = self.denial(record_purge_apply._parse_time, "opaque", field="planned_at")
                self.assertEqual(denied.fields, {"field": "planned_at", "reason": detail})
                upstream = KaizenDenied("DENIED_UPSTREAM_FIXTURE", {"reason": detail, "id": "p_fixture"}, exit_code=2)
                wrapped = record_purge_apply._stale_from(upstream, "a" * 64)
                self.assertEqual(wrapped.fields["reason"], f"{upstream.code}: {upstream.fields}")
                self.assertEqual(wrapped.fields["expected_plan_sha256"], "a" * 64)

    def test_configuration_health_retains_none_when_no_recovery_is_needed(self):
        import hashlib

        from kaizen_components import configuration_settings, db
        from kaizen_components.verify import service

        raw = b"[fixture]\nkey = 1\n"
        read = SimpleNamespace(raw=raw, values={"fixture.key": 1})
        for language in ("english", "spanish"):
            with self.subTest(language=language), catalogue.using_language(language), \
                    patch.object(configuration_settings, "source", return_value=Path("configuration.toml")), \
                    patch.object(configuration_settings, "document", return_value=read), \
                    patch.object(db, "fetch_one", return_value=("sync_fixture", hashlib.sha256(raw).hexdigest(), "fixed")), \
                    patch.object(db, "fetch_all", return_value=[("fixture.key",)]):
                result = service._configuration(LEAVES[("verify", "configuration", "check")], "check", {})
                self.assertIsNone(result["required_action"])
                self.assertTrue(result["recorded"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.language_text", "kaizen_components.planning_support",
                 "kaizen_components.citation_grammar", "kaizen_components.delegation_text",
                 "kaizen_components.blocker_evaluation_text", "kaizen_components.manage.record_purge", "kaizen_components.manage.record_purge_apply",
                 "kaizen_components.session_record_store.mode_profiles"],
}
