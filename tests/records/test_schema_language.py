"""Record schema recovery changes language without rewriting machine fields or upstream errors."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi import catalogue
from kaizen_components.schemas import validator


class SchemaLanguageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, "pack_name", return_value="english"))

    def denied(self, payload, spec):
        with self.assertRaises(KaizenDenied) as caught:
            validator.validate_against_spec(payload, spec, record_type="owner-{ñ}")
        self.assertEqual(caught.exception.fields["record_type"], "owner-{ñ}")
        self.assertEqual(caught.exception.exit_code, 2)
        return caught.exception

    def test_required_known_fields_translate_but_unknown_fields_remain_exact(self):
        spec = {"required": ["title", "owner-{ñ}"], "fields": {"title": {}, "owner-{ñ}": {}}}
        for language, expected in (
                ("english", "name title, owner-{ñ} in the --input_json payload"),
                ("spanish", "indica título, owner-{ñ} en los datos de --entrada_json")):
            with self.subTest(language=language), catalogue.using_language(language):
                error = self.denied({}, spec)
            self.assertEqual(error.code, "DENIED_SCHEMA_REQUIRED")
            self.assertEqual(error.fields["fields"], ["title", "owner-{ñ}"])
            self.assertEqual(error.fields["required_action"], expected)

    def test_json_shape_and_unknown_keys_do_not_mutate_payload(self):
        payload = {"owner-{ñ}": {"title": "opaque"}}
        with catalogue.using_language("spanish"):
            shape = self.denied([], {})
            unknown = self.denied(payload, {"fields": {}})
        self.assertEqual(shape.fields["reason"], "los datos deben ser un objeto JSON")
        self.assertEqual(unknown.fields["fields"], ["owner-{ñ}"])
        self.assertEqual(payload, {"owner-{ñ}": {"title": "opaque"}})

    def test_types_ranges_and_enums_keep_protocol_values(self):
        with catalogue.using_language("spanish"):
            wrong_type = self.denied({"title": True}, {"fields": {"title": {"type": "int"}}})
            unsupported = self.denied({}, {"fields": {"title": {"type": "owner-type"}}})
            enum = self.denied({"status": "owner-value"}, {"fields": {"status": {"enum": ["ready", "active"]}}})
            minimum = self.denied({"priority": 1}, {"fields": {"priority": {"type": "int", "min": 2}}})
            maximum = self.denied({"priority": 3}, {"fields": {"priority": {"type": "int", "max": 2}}})
        self.assertEqual(wrong_type.fields["field"], "title")
        self.assertEqual(wrong_type.fields["expected"], "int")
        self.assertEqual(wrong_type.fields["required_action"], "vuelve a enviar título con el tipo int")
        self.assertEqual(unsupported.fields["expected"], "owner-type")
        self.assertEqual(enum.fields["allowed"], ["ready", "active"])
        self.assertEqual(enum.fields["value"], "owner-value")
        self.assertEqual((minimum.fields["min"], maximum.fields["max"]), (2, 2))
        self.assertIn(">= 2", minimum.fields["required_action"])
        self.assertIn("<= 2", maximum.fields["required_action"])

    def test_invalid_schema_constraints_keep_technical_rule_names(self):
        with catalogue.using_language("spanish"):
            words = self.denied({"title": "opaque"}, {"fields": {"title": {"type": "str", "max_words": -1}}})
            bound = self.denied({"priority": 1}, {"fields": {"priority": {"type": "int", "min": True}}})
        self.assertEqual(words.fields["reason"], "max_words debe ser un entero no negativo")
        self.assertEqual(bound.fields["reason"], "min debe ser numérico")

    def test_valid_payload_preserves_object_identity_and_optional_empty_values(self):
        payload = {"priority": 0, "body": "", "metadata": {"título": "owner"}}
        spec = {"fields": {"priority": {"type": "int", "min": 0}, "body": {"type": "str", "max_words": 1},
                           "metadata": {"type": "dict"}}}
        for language in ("english", "spanish"):
            with catalogue.using_language(language):
                self.assertIs(validator.validate_against_spec(payload, spec, record_type="fixture"), payload)

    def test_accelerator_diagnostic_is_opaque_and_only_recovery_translates(self):
        from kaizen_components import schemas

        class UpstreamError(Exception):
            absolute_path = ("owner-{ñ}", 3)
            message = "opaque provider {message} --help"

        upstream = UpstreamError()
        def fail(**kwargs):
            raise upstream
        fake = SimpleNamespace(validate=fail, ValidationError=UpstreamError, SchemaError=UpstreamError)
        with catalogue.using_language("spanish"), patch.object(schemas, "_jsonschema_module", return_value=fake), \
                patch.object(schemas, "_accelerated_schema", return_value={}):
            with self.assertRaises(KaizenDenied) as caught:
                schemas._accelerate("owner-{ñ}", {})
        self.assertIs(caught.exception.__cause__, upstream)
        self.assertEqual(caught.exception.fields["message"], upstream.message)
        self.assertEqual(caught.exception.fields["field"], "owner-{ñ}.3")
        self.assertEqual(caught.exception.fields["required_action"], "corrige los datos para que cumplan el esquema del registro")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.schemas", "kaizen_components.schemas.validator"],
}
