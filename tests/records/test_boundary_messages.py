"""Shared remedies localize without changing data or hiding startup path denials."""
import builtins
import hashlib
import importlib.util
import os
from pathlib import Path
from string import Formatter
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import kaizen_components
from kaizen_components import glld_promotion, hashing, language_text, paths, project_selection
from kaizen_components.denials import KaizenDenied
from kaizen_components.language_pack_data import read_topic
from kaizen_components.savmi import catalogue
from kaizen_components.savmi.catalogue import validation


COMPONENT_ROOT = Path(catalogue.__file__).resolve().parents[2]
PREFIX = "runtime.savmi.boundary."
UNSET_KAIZEN = {"variable": "KAIZEN", "reason": "unset"}
UNSET_DEVROOT = {"variable": "DEVROOT", "reason": "unset"}


class BoundaryMessageChecks(unittest.TestCase):
    def setUp(self):
        self.pack_name = catalogue.pack_name
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, "pack_name", return_value="english"))
        self.fixture = Path(os.environ["KAIZEN_TEST_FIXTURE_ROOT"]).resolve() / "boundary-messages"

    def denial(self, operation, *args, code, fields, **kwargs):
        with self.assertRaises(KaizenDenied) as caught:
            operation(*args, **kwargs)
        denied = caught.exception
        self.assertEqual((denied.code, denied.args, denied.exit_code), (code, (code,), 2))
        self.assertEqual({key: value for key, value in denied.fields.items() if key != "required_action"}, fields)
        return denied

    def reference(self, slug, **values):
        PACK = read_topic('kaizen_components', 'english', 'english_help')

        return PACK[PREFIX + slug].format(**values)

    def test_promotions_localize_prose_and_flags_but_keep_ids_and_schema(self):
        for language in ("english", "spanish"):
            with self.subTest(language=language), catalogue.using_language(language):
                expected = "name learning_id in the --input_json payload, the LEARNING being promoted"
                if language == "spanish":
                    expected = "indica learning_id en la carga de --entrada_json: LEARNING siendo promovido"
                what = "LEARNING being promoted" if language == "english" else "LEARNING siendo promovido"
                denied = self.denial(glld_promotion._required_id, SimpleNamespace(), "learning_id", what,
                                     code="DENIED_ID_REQUIRED", fields={"field": "learning_id"})
                self.assertEqual(denied.fields["required_action"], expected)
                denied = self.denial(glld_promotion._optional_id, SimpleNamespace(fix_plan_id=" "), "fix_plan_id",
                                     code="DENIED_FIELD_VALUE", fields={"field": "fix_plan_id", "expected": "nonblank identifier or null"
                                                                        if language == "english" else "identificador no vacío o null"})
                self.assertEqual(denied.fields["required_action"],
                                 "supply fix_plan_id as a nonblank identifier or omit it" if language == "english"
                                 else "proporciona fix_plan_id como identificador no vacío u omítelo")
                denied = self.denial(glld_promotion._required_text, SimpleNamespace(body=" "), "body",
                                     code="DENIED_REQUIRED_FIELDS", fields={"fields": ["body"]})
                self.assertEqual(denied.fields["required_action"],
                                 "supply nonblank body" if language == "english" else "proporciona un valor no vacío para body")
                self.assertIsNone(glld_promotion._optional_id(SimpleNamespace(fix_plan_id=None), "fix_plan_id"))
                self.assertEqual(glld_promotion._required_id(SimpleNamespace(id="  ID_Ñ {keep}  "), "id", what), "ID_Ñ {keep}")

    def test_summary_and_word_bounds_keep_counts_and_admission(self):
        for language in ("english", "spanish"):
            with self.subTest(language=language), catalogue.using_language(language), patch.object(hashing, "integer", return_value=20) as bound:
                denied = self.denial(hashing.validate_summary, "", where="plan", code="DENIED_SUMMARY_REQUIRED", fields={"field": "plan.summary"})
                self.assertEqual(denied.fields["required_action"], "resubmit with a short summary" if language == "english"
                                 else "vuelve a enviar la solicitud con un resumen breve")
                self.assertIsNone(hashing.validate_summary("One. Two. Three. Ok.", where="plan"))
                denied = self.denial(hashing.validate_summary, "ñ" * 21, where="plan", code="DENIED_FIELD_CHARACTER_LIMIT",
                                     fields={"field": "plan.summary", "characters": 21, "limit": 20})
                self.assertEqual(denied.fields["required_action"],
                                 "resubmit a shorter plan.summary of at most 20 characters" if language == "english"
                                 else "vuelve a enviar un valor más breve para plan.summary, de hasta 20 caracteres")
                bound.assert_called_with("record_text.summary_character_limit")
                self.assertIsNone(hashing.validate_word_limit("body", "word " * 10, limit=10))
                denied = self.denial(hashing.validate_word_limit, "tasks[0].body", "word " * 13, limit=10,
                                     code="DENIED_FIELD_WORD_LIMIT", fields={"field": "tasks[0].body", "words": 13, "limit": 10})
                self.assertEqual(denied.fields["required_action"], "resubmit a shorter tasks[0].body under 10 words" if language == "english"
                                 else "vuelve a enviar un valor más breve para tasks[0].body, de menos de 10 palabras")
                denied = self.denial(hashing.validate_word_limit, "tasks[0].body", "word " * 14, limit=10,
                                     code="DENIED_FIELD_SPLIT_REQUIRED", fields={"field": "tasks[0].body", "words": 14, "limit": 10})
                self.assertEqual(denied.fields["required_action"], "split into 2 child entries" if language == "english"
                                 else "divide el contenido en 2 entradas hijas")
                self.denial(hashing.validate_word_limit, "title", "word " * 14, limit=10,
                            code="DENIED_FIELD_WORD_LIMIT", fields={"field": "title", "words": 14, "limit": 10})
                self.assertIsNone(hashing.validate_character_limit("body", "aaaa bbbbb", limit=10))
                denied = self.denial(hashing.validate_character_limit, "tasks[0].body", "aaaa bbbb ccc", limit=10,
                                     code="DENIED_FIELD_CHARACTER_LIMIT", fields={"field": "tasks[0].body", "characters": 13, "limit": 10})
                self.assertEqual(denied.fields["required_action"],
                                 "resubmit a shorter tasks[0].body of at most 10 characters" if language == "english"
                                 else "vuelve a enviar un valor más breve para tasks[0].body, de hasta 10 caracteres")
                denied = self.denial(hashing.validate_character_limit, "tasks[0].body", "aaaa bbbb cccc dddd eeee", limit=10,
                                     code="DENIED_FIELD_SPLIT_REQUIRED",
                                     fields={"field": "tasks[0].body", "characters": 24, "words": 5, "limit": 10})
                self.assertEqual(denied.fields["required_action"], "split into 3 child entries" if language == "english"
                                 else "divide el contenido en 3 entradas hijas")
                self.denial(hashing.validate_character_limit, "tasks[0].body", "a" * 24, limit=10,
                            code="DENIED_FIELD_CHARACTER_LIMIT", fields={"field": "tasks[0].body", "characters": 24, "limit": 10})
                self.denial(hashing.validate_character_limit, "title", "aaaa bbbb cccc dddd eeee", limit=10,
                            code="DENIED_FIELD_CHARACTER_LIMIT", fields={"field": "title", "characters": 24, "limit": 10})

    def test_hashes_and_stored_promotion_fields_do_not_depend_on_language(self):
        value = {"id": "opaque_Ñ", "body": "Owner bytes {keep} --input_json", "count": 17}
        original = dict(value)
        expected_hash = hashlib.sha256(b'{"body":"Owner bytes {keep} --input_json","count":17,"id":"opaque_\xc3\x91"}').hexdigest()
        for language in ("english", "spanish"):
            with self.subTest(language=language), catalogue.using_language(language), patch.object(glld_promotion, "validate_text_fields"):
                self.assertEqual(hashing.utc_text_hash(value), expected_hash)
                row = glld_promotion._fields(SimpleNamespace(), kind="gotcha", scope="project", task_id="t_opaque",
                                            title="Owner title", summary="Owner summary", body=value["body"], leaf="manage gotcha create")
            self.assertEqual(row, {"scope": "project", "status": "active", "title": "Owner title", "summary": "Owner summary",
                                   "body": value["body"], "source_task_id": "t_opaque", "source_command": "manage gotcha create", "writer_role": "agent"})
        self.assertEqual(value, original)

    def test_project_selection_words_resolve_with_exactly_their_values(self):
        values = {"project_busy": {"data_root": "Kaizen_app", "project": "app"},
                  "project_folder_missing": {"project": "app", "data_root": "Kaizen_app"},
                  "project_folders_missing": {"missing": "work/, db/"},
                  "project_mismatch": {"project": "app", "data_root": "Kaizen_app"},
                  "project_outside": {},
                  "project_uninitialized": {"project": "app"},
                  "project_unregistered": {"data_root": "Kaizen_app"},
                  "registry_unavailable": {},
                  "variable_unresolved": {"variable": "DEVROOT"}}
        english = read_topic('kaizen_components', 'english', 'english_help')
        spanish = read_topic('kaizen_components', 'spanish', 'spanish_help')
        for slug, filled in values.items():
            with self.subTest(word=slug):
                for pack in (english, spanish):
                    fields = {field for _, field, _, _ in Formatter().parse(pack[PREFIX + slug]) if field is not None}
                    self.assertEqual(fields, set(filled))
                self.assertEqual(language_text.boundary_word(PREFIX + slug, **filled), self.reference(slug, **filled))
                with catalogue.using_language("spanish"):
                    self.assertEqual(language_text.boundary_word(PREFIX + slug, **filled),
                                     spanish[PREFIX + slug].format(**filled))

    def test_runtime_path_denials_translate_without_rewriting_paths_or_flags(self):
        target = self.fixture / "outside" / "file.txt"
        allowed = self.fixture / "allowed"
        for language in ("english", "spanish"):
            with self.subTest(language=language), catalogue.using_language(language):
                with patch.object(paths.os.path, "relpath", side_effect=ValueError("different volume")):
                    denied = self.denial(paths.relative_posix, allowed, target, code="DENIED_PATH_NOT_RELATIVE", fields={"path": "file.txt"})
                self.assertEqual(denied.fields["required_action"], "keep the file on the volume that holds the tool root" if language == "english"
                                 else "mantén el archivo en el volumen que contiene la raíz de la herramienta")
                with patch.object(paths, "_named_roots", return_value={allowed: "DEVROOT"}), patch.object(paths, "declared_roots", return_value=(allowed,)):
                    denied = self.denial(paths.resolve_declared_path, str(target), code="DENIED_PATH_OUTSIDE_ROOTS",
                                         fields={"field": "path", "path": paths.shown_path(target), "roots": ["DEVROOT"]})
                self.assertEqual(denied.fields["required_action"], "place the file under one of the declared roots and resubmit" if language == "english"
                                 else "coloca el archivo dentro de una de las raíces declaradas y vuelve a enviar la solicitud")
                denied = self.denial(paths.resolve_user_path, None, code="DENIED_PATH_REQUIRED", fields={})
                self.assertEqual(denied.fields["required_action"], "name path in the --input_json payload" if language == "english"
                                 else "indica path en la carga de --entrada_json")

    def test_file_recovery_keeps_cause_and_encoding(self):
        target = self.fixture / "owner_Ñ.txt"
        error = UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid")
        for language in ("english", "spanish"):
            with catalogue.using_language(language), patch.object(paths, "resolve_declared_path", return_value=target):
                with patch.object(Path, "is_file", return_value=False):
                    denied = self.denial(paths.read_text_file, str(target), code="DENIED_FILE_NOT_FOUND", fields={"path": paths.shown_path(target)})
                self.assertEqual(denied.fields["required_action"], "pass a path to an existing file" if language == "english"
                                 else "proporciona la ruta de un archivo existente")
                with patch.object(Path, "is_file", return_value=True), patch.object(Path, "read_text", side_effect=error) as read:
                    denied = self.denial(paths.read_text_file, str(target), code="DENIED_FILE_NOT_UTF8", fields={"path": paths.shown_path(target)})
                read.assert_called_once_with(encoding="utf-8-sig")
                self.assertIs(denied.__cause__, error)
                self.assertEqual(denied.fields["required_action"], "re-encode the file as UTF-8 and resubmit" if language == "english"
                                 else "vuelve a codificar el archivo como UTF-8 y envía nuevamente la solicitud")

    def cold_selection(self):
        name = "kaizen_components._boundary_selection_import_fixture"
        spec = importlib.util.spec_from_file_location(name, COMPONENT_ROOT / "project_selection.py")
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {name: module}), patch.object(sys, "dont_write_bytecode", True):
            spec.loader.exec_module(module)

    def test_cold_selection_without_kaizen_preserves_denial_without_writes(self):
        with patch.dict(os.environ, {}, clear=True), \
                patch.object(Path, "mkdir", side_effect=AssertionError("unexpected folder")) as mkdir, \
                patch.object(builtins, "open", side_effect=AssertionError("unexpected write")) as opened:
            denied = self.denial(self.cold_selection, code="DENIED_PATH_VARIABLE_UNRESOLVED", fields=UNSET_KAIZEN)
        self.assertEqual(denied.fields["required_action"], self.reference("variable_unresolved", variable="KAIZEN"))
        mkdir.assert_not_called()
        opened.assert_not_called()

    def test_partial_configuration_during_cold_selection_import_falls_back(self):
        partial = ModuleType("kaizen_components.configuration_settings")
        with patch.dict(sys.modules, {partial.__name__: partial}), patch.object(kaizen_components, "configuration_settings", partial), \
                patch.object(catalogue, "pack_name", self.pack_name), patch.dict(os.environ, {}, clear=True), \
                patch.object(Path, "mkdir", side_effect=AssertionError("unexpected folder")):
            denied = self.denial(self.cold_selection, code="DENIED_PATH_VARIABLE_UNRESOLVED", fields=UNSET_KAIZEN)
        self.assertEqual(denied.fields["required_action"], self.reference("variable_unresolved", variable="KAIZEN"))

    def test_failed_and_partial_catalogue_import_cannot_mask_path_denial(self):
        ordinary = builtins.__import__
        for failure in (ImportError("catalogue import failed"), ModuleType("kaizen_components.savmi.catalogue")):
            def importing(name, *args, **kwargs):
                if name == "kaizen_components.savmi.catalogue":
                    if isinstance(failure, Exception):
                        raise failure
                    return failure
                return ordinary(name, *args, **kwargs)

            with self.subTest(failure=type(failure).__name__), patch.object(builtins, "__import__", side_effect=importing):
                denied = self.denial(project_selection.resolve_variable, "DEVROOT", {}, code="DENIED_PATH_VARIABLE_UNRESOLVED", fields=UNSET_DEVROOT)
            self.assertEqual(denied.fields["required_action"], self.reference("variable_unresolved", variable="DEVROOT"))

    def test_configuration_refusal_and_nested_lookup_reset_the_guard(self):
        broken = KaizenDenied("DENIED_CONFIGURATION_UNREADABLE", {"reason": "fixture"}, exit_code=2)
        with patch.object(catalogue, "pack_name", side_effect=broken):
            denied = self.denial(project_selection.resolve_variable, "DEVROOT", {}, code="DENIED_PATH_VARIABLE_UNRESOLVED", fields=UNSET_DEVROOT)
        self.assertEqual(denied.fields["required_action"], self.reference("variable_unresolved", variable="DEVROOT"))
        with patch.object(catalogue, "fallback_word", side_effect=lambda key, **values: language_text.boundary_word(key, **values)) as nested:
            self.assertEqual(language_text.boundary_word(PREFIX + "project_unregistered", data_root="opaque_Ñ"),
                             self.reference("project_unregistered", data_root="opaque_Ñ"))
        nested.assert_called_once()

    def test_declarations_and_formatted_metadata_are_registered(self):
        english = read_topic('kaizen_components', 'english', 'english_help')
        english = {key: value for key, value in english.items() if key.startswith(PREFIX)}
        spanish = read_topic('kaizen_components', 'spanish', 'spanish_help')
        spanish = {key: value for key, value in spanish.items() if key.startswith(PREFIX)}
        self.assertEqual(len(english), 23)
        self.assertEqual(set(english), set(spanish))
        formatted = {key for key, value in english.items() if any(field is not None for _, field, _, _ in Formatter().parse(value))}
        self.assertEqual(len(formatted), 14)
        self.assertLessEqual(formatted, validation.EXPLICIT_FORMAT_KEYS)
        for language, pack in (("english", english), ("spanish", spanish)):
            with self.subTest(language=language), catalogue.using_language(language):
                for key, value in pack.items():
                    self.assertEqual(catalogue.word(key), value)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.glld_promotion", "kaizen_components.hashing", "kaizen_components.paths",
                 "kaizen_components.project_selection", "kaizen_components.language_text", "kaizen_components.savmi.catalogue"],
}
