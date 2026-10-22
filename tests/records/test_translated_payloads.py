"""Translated payload keys keep domain validation and opaque data intact."""
import copy
import importlib
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi import catalogue
from kaizen_components.savmi.contract import LEAVES
from kaizen_components.savmi.input_translation import normalize_payload
from kaizen_components.savmi.request import _payload, prepare_options

WORDS = {
    "field.title": "título", "field.summary": "resumen", "field.body": "cuerpo",
    "field.answer": "respuesta", "field.answered_by": "respondido_por", "field.tasks": "tareas",
    "field.members": "miembros", "field.plan_id": "id_del_plan", "field.plan_revision_id": "revisión_del_plan",
    "field.skill_bindings": "vínculos", "field.skill": "habilidad", "field.path": "ruta",
    "field.content_sha256": "sha256_del_contenido", "field.reason": "motivo", "field.line_start": "línea_inicial",
    "field.line_end": "línea_final", "field.payload_json": "datos_json", "field.action": "acción",
    "field.targets": "destinos", "field.confirm_plan": "confirmar_plan",
    "field.permission_mode": "modo_de_permiso", "field.name": "nombre",
    "field.backup_dir": "directorio_de_respaldo",
}


class TranslatedPayloadChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, "pack_name", return_value="english"))
        self.root = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"]) / self._testMethodName
        self.root.mkdir()

        def load(owner, language):
            name = f"{owner}.languages.{language}"
            if name == "kaizen_components.savmi.languages.fixture":
                return (WORDS,)
            raise ModuleNotFoundError(name=name)

        with patch.object(catalogue, "load_parts", side_effect=load):
            self.enterContext(catalogue.using_language("fixture"))

    def leaf(self, family="scope", area="plan", verb="create"):
        return LEAVES[(family, area, verb)]

    def file_options(self, payload, leaf=None):
        path = self.root / "input.json"
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return prepare_options(leaf or self.leaf(), {"--input_json": str(path)})

    def test_json_and_set_reach_identical_canonical_fields(self):
        leaf = self.leaf(area="answer")
        expected = {"answer": "Texto con --ruta y título, sin cambios", "answered_by": "owner"}
        actual = {"respuesta": expected["answer"], "respondido_por": "owner"}
        from_file = _payload(self.file_options(actual, leaf))
        from_set = _payload(prepare_options(leaf, {"--set": tuple(f"{key}={value}" for key, value in actual.items())}))
        self.assertEqual(from_file, expected)
        self.assertEqual(from_set, expected)

    def test_alias_duplicate_rejects_before_writer_with_field_example_and_action(self):
        for payload in ({"title": "one", "título": "two"}, {"título": "one", "TI\u0301TULO": "two"}):
            with self.subTest(payload=payload), self.assertRaises(KaizenDenied) as caught:
                normalize_payload(self.leaf(), payload)
            self.assertEqual(caught.exception.code, "DENIED_PAYLOAD_FIELD_DUPLICATE")
            self.assertEqual(caught.exception.fields["field"], "title")
            self.assertIn("título", caught.exception.fields["example"])
            self.assertTrue(caught.exception.fields["required_action"])

    def test_set_alias_duplicate_also_refuses(self):
        with self.assertRaises(KaizenDenied) as caught:
            _payload(prepare_options(self.leaf(), {"--set": ("title=one", "título=two")}))
        self.assertEqual(caught.exception.code, "DENIED_PAYLOAD_FIELD_DUPLICATE")

    def test_nested_tasks_members_and_skill_addresses_translate_explicitly(self):
        payload = {"título": "owner text", "tareas": [{"título": "child", "resumen": None, "cuerpo": False}],
                   "vínculos": [{"habilidad": "s", "ruta": "ruta/título.md", "sha256_del_contenido": "a" * 64,
                                 "motivo": "motivo", "línea_inicial": 1, "línea_final": 5}]}
        before = copy.deepcopy(payload)
        result = normalize_payload(self.leaf(), payload)
        self.assertEqual(result["tasks"], [{"title": "child", "summary": None, "body": False}])
        self.assertEqual(result["skill_bindings"][0]["path"], "ruta/título.md")
        self.assertEqual(result["skill_bindings"][0]["reason"], "motivo")
        self.assertEqual(payload, before)
        program = normalize_payload(self.leaf(area="program"),
                                    {"miembros": [{"id_del_plan": "p_123", "revisión_del_plan": "pr_123"}]})
        self.assertEqual(program, {"members": [{"plan_id": "p_123", "plan_revision_id": "pr_123"}]})

    def test_nested_duplicate_reports_its_location(self):
        with self.assertRaises(KaizenDenied) as caught:
            normalize_payload(self.leaf(), {"tareas": [{"title": "one", "título": "two"}]})
        self.assertEqual(caught.exception.fields["location"], "tasks[0]")

    def test_opaque_delegation_metadata_and_unknown_keys_are_preserved(self):
        metadata = {"título": "texto", "title": "distinct", "datos_json": {"título": [None, 4, True]}}
        source = {"datos_json": metadata, "título": "packet", "unknown": {"título": "opaque"}}
        result = normalize_payload(self.leaf("adapt", "delegation", "prepare"), source)
        self.assertIs(result["payload_json"], metadata)
        self.assertIs(result["unknown"], source["unknown"])
        self.assertEqual(result["title"], "packet")

    def test_missing_null_invalid_shapes_and_list_order_reach_domain_unchanged(self):
        for value in (None, "wrong shape", [None, 1, False, {"extra": 5}, {"título": "last"}]):
            result = normalize_payload(self.leaf(), {"tareas": value})
            self.assertNotIn("summary", result)
            self.assertEqual(result["tasks"], [None, 1, False, {"extra": 5}, {"title": "last"}]
                             if isinstance(value, list) else value)

    def test_payload_is_lazy_reads_once_and_does_not_change_source_file(self):
        options = self.file_options({"título": "unchanged"})
        path = Path(options["--input_json"])
        original = path.read_bytes()
        from kaizen_components import planning_support
        with patch.object(planning_support, "load_payload", wraps=planning_support.load_payload) as loader:
            self.assertEqual(loader.call_count, 0)
            first = _payload(options)
            second = _payload(options)
        self.assertIs(first, second)
        self.assertEqual(loader.call_count, 1)
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(dict(options), {"--input_json": str(path)})

    def test_strict_json_duplicate_and_nonfinite_numbers_still_refuse(self):
        options = self.file_options({})
        for text in ('{"título":"a","título":"b"}', '{"título":NaN}'):
            Path(options["--input_json"]).write_text(text, encoding="utf-8")
            with self.assertRaises(KaizenDenied) as caught:
                _payload(options)
            self.assertEqual(caught.exception.code, "DENIED_PAYLOAD_JSON_INVALID")

    def test_mixed_input_channels_refuse_even_for_empty_object(self):
        options = self.file_options({})
        options["--set"] = ("título=value",)
        with self.assertRaises(KaizenDenied) as caught:
            _payload(options)
        self.assertEqual(caught.exception.code, "DENIED_PAYLOAD_CHANNEL_CONFLICT")

    def test_all_family_dispatchers_prepare_their_payloads(self):
        for family in ("scope", "adapt", "verify", "manage", "improve"):
            leaf = self.leaf(family, "annotation", "add")
            module = importlib.import_module(f"kaizen_components.{family}.service")
            with self.subTest(family=family), patch.dict(module.AREA_HANDLERS,
                                                       annotation=lambda leaf, verb, options: _payload(options)):
                result = module.execute(leaf, {"--set": ("cuerpo=Texto",)})
            self.assertEqual(result, {"body": "Texto"})

    def test_blocker_dispatch_preserves_typed_validator_inputs(self):
        from kaizen_components.adapt import service
        leaf = self.leaf("adapt", "blocker", "resolve")
        options = dict(self.file_options({"resumen": "owner summary"}, leaf), **{"--id": "b_fixture"})
        with patch("kaizen_components.adapt.blocker_records.resolve_blocker", return_value={"status": "OK"}) as writer:
            service.execute(leaf, options)
        writer.assert_called_once_with("b_fixture", {"summary": "owner summary"})

    def test_blocker_return_still_calls_the_existing_reader(self):
        from kaizen_components.adapt import service
        leaf = self.leaf("adapt", "blocker", "return")
        with patch("kaizen_components.adapt.blocker_records.read_blocker", return_value={"status": "OK"}) as reader:
            self.assertEqual(service.execute(leaf, {"--id": "b_fixture"}), {"status": "OK"})
        reader.assert_called_once_with("b_fixture")

    def test_blocker_ids_retain_the_existing_whitespace_and_blank_validation(self):
        from kaizen_components.adapt import service
        leaf = self.leaf("adapt", "blocker", "return")
        with patch("kaizen_components.adapt.blocker_records.read_blocker", return_value={"status": "OK"}) as reader:
            service.execute(leaf, {"--id": "  b_fixture  "})
        reader.assert_called_once_with("b_fixture")
        with self.assertRaises(KaizenDenied) as caught:
            service.execute(leaf, {"--id": "   "})
        self.assertEqual(caught.exception.code, "DENIED_ID_REQUIRED")

    def test_profile_dispatch_passes_canonical_prepared_payload_once(self):
        from kaizen_components.manage import service
        leaf = self.leaf("manage", "profile", "create")
        payload = {"acción": "set", "nombre": "fixture", "modo_de_permiso": "plan", "resumen": "Resumen del propietario"}
        with patch("kaizen_components.session_record_store.mode_profiles.mode_profile",
                   return_value={"status": "OK"}) as writer:
            service.execute(leaf, dict(self.file_options(payload, leaf)))
        self.assertEqual(writer.call_args.kwargs["prepared_payload"],
                         {"action": "set", "name": "fixture", "permission_mode": "plan", "summary": "Resumen del propietario"})

    def test_profile_return_reads_the_profile_its_id_names(self):
        from kaizen_components.manage import service
        from kaizen_components.session_record_store import mode_profiles
        leaf = self.leaf("manage", "profile", "return")
        with patch.object(mode_profiles, "_fetch_mode_profile_row", return_value=None):
            self.assertEqual(service.execute(leaf, {"--id": "plan"})["profile"]["name"], "plan")
            with self.assertRaises(KaizenDenied) as missing:
                service.execute(leaf, {"--id": "fixture_absent"})
        self.assertEqual(missing.exception.code, "DENIED_MODE_PROFILE_NOT_FOUND")
        with self.assertRaises(KaizenDenied) as unnamed:
            service.execute(leaf, {})
        self.assertEqual(unnamed.exception.code, "DENIED_ID_REQUIRED")

    def test_purge_generated_identity_and_nested_data_remain_canonical(self):
        from kaizen_components.manage import service
        from kaizen_components.manage.record_purge_planning import _plan_sha256
        leaf = self.leaf("manage", "database", "purge")
        nested = [{"table": "records", "title": "opaque", "título": "also opaque"}]
        canonical = {"action": "plan", "targets": nested, "created_at": "fixed", "plan_version": 1}
        translated = {"acción": "plan", "destinos": nested, "created_at": "fixed", "plan_version": 1}
        with patch("kaizen_components.manage.record_purge.record_purge", return_value={"status": "OK"}) as writer:
            service.execute(leaf, dict(self.file_options(translated, leaf)))
        actual = writer.call_args.kwargs["prepared_payload"]
        self.assertEqual(actual, canonical)
        self.assertEqual(_plan_sha256(actual), _plan_sha256(canonical))

    def test_translated_purge_apply_preserves_saved_identity(self):
        from kaizen_components.manage import service
        from kaizen_components.manage.record_purge_planning import _saved_plan_identity
        leaf = self.leaf("manage", "database", "purge")
        saved = {"action": "plan", "targets": [{"table": "plans", "record_ids": ["p_fixture"]}],
                 "plan_sha256": "a" * 64, "created_at": "fixed"}
        authored = {**saved, "acción": "apply", "confirmar_plan": "a" * 64}
        del authored["action"]
        with patch("kaizen_components.manage.record_purge.record_purge", return_value={"status": "OK"}) as writer:
            service.execute(leaf, dict(self.file_options(authored, leaf)))
        actual = writer.call_args.kwargs["prepared_payload"]
        self.assertEqual(_saved_plan_identity(actual), saved)

    def test_profile_owner_uses_prepared_payload_without_rereading(self):
        from kaizen_components.session_record_store import mode_profiles
        args = SimpleNamespace(action="set", name="fixture", summary="Fixture summary")
        payload = {"permission_mode": "plan", "designated_write_roots": []}
        with patch.object(mode_profiles, "_payload", side_effect=AssertionError("reread")), \
                patch.object(mode_profiles, "_validate_designated_roots", return_value=[]) as roots, \
                patch.object(mode_profiles, "_upsert_mode_profile", return_value={"id": "fixture"}) as writer:
            result = mode_profiles.mode_profile(args, prepared_payload=payload)
        roots.assert_called_once_with([])
        writer.assert_called_once_with("fixture", payload, summary="Fixture summary")
        self.assertEqual(result, {"status": "OK", "id": "fixture"})

    def test_purge_owner_uses_prepared_payload_and_retains_direct_file_entry(self):
        from kaizen_components.manage import record_purge
        args = SimpleNamespace(action="plan", payload_json_file="fixture.json")
        payload = {"action": "plan", "targets": [{"table": "plans", "record_ids": ["p_fixture"]}]}
        with patch.object(record_purge, "_read_payload", side_effect=AssertionError("reread")), \
                patch.object(record_purge, "plan_purge", return_value={"status": "OK"}) as writer:
            record_purge.record_purge(args, prepared_payload=payload)
        writer.assert_called_once_with(payload)
        with patch.object(record_purge, "_read_payload", return_value=payload) as loader, \
                patch.object(record_purge, "plan_purge", return_value={"status": "OK"}):
            record_purge.record_purge(args)
        loader.assert_called_once_with(args)

    def test_field_collision_falls_back_to_english_names_with_a_warning(self):
        def load(owner, language):
            name = f"{owner}.languages.{language}"
            if name == "kaizen_components.savmi.languages.collision":
                return ({"field.title": "summary"},)
            raise ModuleNotFoundError(name=name)

        payload = {"title": "Título con --ruta", "summary": "Resumen"}
        with patch.object(catalogue, "load_parts", side_effect=load), catalogue.using_language("collision"):
            normalized = normalize_payload(self.leaf(), copy.deepcopy(payload))
            warnings = catalogue.language_warnings()
        self.assertEqual(normalized, payload)
        warning = next(warning for warning in warnings if warning["key"] == "field.title")
        self.assertEqual((warning["language"], warning["reason"]), ("collision", "collision"))
        self.assertTrue(warning["repair"])


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "filesystem",
    "subjects": ["kaizen_components.savmi.input_translation", "kaizen_components.savmi.request",
                 "kaizen_components.adapt.service", "kaizen_components.manage.service"],
}
