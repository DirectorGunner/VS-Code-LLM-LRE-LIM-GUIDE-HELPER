"""Real neutral-record refusal paths keep canonical evidence and translate owned display."""
import argparse
import io
import json
from contextlib import redirect_stderr
import unittest
from unittest.mock import Mock, patch

from kaizen_components import delegation_conversion as delegation
from kaizen_components import intake_store_schema as intake
from kaizen_components import plan_revision_archive as archive
from kaizen_components import planning_support as planning
from kaizen_components import redaction
from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.message_display import render_error
from kaizen_components.savmi import catalogue, runner


OPAQUE = 'identificador {ñ} --help'


class NeutralLanguageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def load_error(self, raw):
        args = argparse.Namespace(payload_json_file='fixture.json')
        with patch.object(planning.Path, 'stat', side_effect=OSError), patch.object(planning, 'read_text_file', return_value=raw):
            with self.assertRaises(KaizenDenied) as caught:
                planning.load_payload(args)
        return caught.exception

    def test_duplicate_keys_preserve_payload_and_translate_through_public_boundary(self):
        raw = json.dumps({OPAQUE: 1})[:-1] + ', ' + json.dumps(OPAQUE) + ': 2}'
        error = self.load_error(raw)
        self.assertEqual(error.code, 'DENIED_PAYLOAD_JSON_INVALID')
        self.assertEqual(error.fields['reason'], 'duplicate JSON key: ' + OPAQUE)
        for structured in (False, True):
            output = io.StringIO()
            with catalogue.using_language('spanish'), redirect_stderr(output), patch.object(runner, '_resolve_service', side_effect=error):
                self.assertEqual(runner.savmi_main(['scope', 'source', 'assess'] + (['--output_json'] if structured else [])), 2)
            if structured:
                self.assertEqual(json.loads(output.getvalue())['reason'], error.fields['reason'])
            else:
                self.assertIn('clave JSON duplicada: ' + OPAQUE, output.getvalue())

    def test_nonfinite_values_keep_canonical_cause_and_late_language_selection(self):
        for value in ('NaN', 'Infinity', '-Infinity'):
            error = self.load_error('{"value": ' + value + '}')
            original = error.payload()
            self.assertEqual(error.__cause__.args, ('non-finite number: ' + value,))
            for language in ('spanish', 'english', 'spanish'):
                with catalogue.using_language(language):
                    expected = ('número no finito: ' if language == 'spanish' else 'non-finite number: ') + value
                    self.assertEqual(render_denial(error)['reason'], expected)
                self.assertEqual(error.payload(), original)

    def test_native_json_errors_remain_opaque_and_valid_input_stays_exact(self):
        error = self.load_error('{bad}')
        with catalogue.using_language('spanish'):
            self.assertEqual(render_denial(error)['reason'], str(error.__cause__))
        raw = json.dumps({'opaque': OPAQUE, 'nested': {'number': 3}})
        args = argparse.Namespace(payload_json_file='fixture.json')
        with patch.object(planning.Path, 'stat', side_effect=OSError), patch.object(planning, 'read_text_file', return_value=raw):
            self.assertEqual(planning.load_payload(args), json.loads(raw))

    def test_redaction_still_refuses_nested_secret_before_storing_values(self):
        sample = 'ghp_' + 'x' * 25
        for language in ('english', 'spanish'):
            with catalogue.using_language(language), self.assertRaises(KaizenDenied) as caught:
                redaction.assert_redacted({'body': [{'nested': sample}]})
            error = caught.exception
            self.assertEqual(error.fields['fields'], {'body': ['github_token']})
            self.assertNotIn(sample, json.dumps(error.payload()))
            self.assertEqual(error.fields['required_action'].startswith('elimina'), language == 'spanish')
        redaction.assert_redacted({'body': ['safe', 12, None]})

    def test_receipt_reader_maps_preserve_canonical_defaults_and_project_each_reason(self):
        for module in (delegation, archive):
            for name in module.TEXT:
                if name in {'repair', 'retain'}:
                    continue
                error = module._deny(name)
                original = error.payload()
                for language in ('english', 'spanish'):
                    with catalogue.using_language(language):
                        rendered = render_denial(error)
                    self.assertEqual(rendered['reason'] == module.TEXT[name], language == 'english')
                    if module is archive:
                        self.assertEqual(rendered['required_action'] == original['required_action'], language == 'english')
                self.assertEqual(error.payload(), original)

    def test_custom_maps_members_and_explicit_field_overrides_remain_opaque(self):
        for module in (delegation, archive):
            name = next(iter(module.TEXT))
            with patch.dict(module.TEXT, {name: OPAQUE}):
                error = module._deny(name)
            with catalogue.using_language('spanish'):
                self.assertEqual(render_denial(error)['reason'], OPAQUE)
            with patch.object(module, 'TEXT', dict(module.TEXT)):
                error = module._deny(name)
            with catalogue.using_language('spanish'):
                self.assertEqual(render_denial(error)['reason'], module.TEXT[name])
            error = module._deny(name, required_action=OPAQUE)
            with catalogue.using_language('spanish'):
                expected = OPAQUE if module is delegation else render_denial(module._deny(name))['required_action']
                self.assertEqual(render_denial(error)['required_action'], expected)

    def test_hash_vector_failure_retains_three_ledger_operations_and_canonical_error(self):
        connection = Mock()
        with patch.object(intake, 'read_test_ledger', return_value=[]), patch.object(intake, 'utc_text_hash', return_value='bad'):
            with self.assertRaises(ValueError) as caught:
                intake.append_hash_vector(connection)
        self.assertEqual(connection.execute.call_count, 3)
        self.assertEqual(caught.exception.args, ('canonical hash vector failed',))
        with catalogue.using_language('spanish'):
            self.assertEqual(render_error(caught.exception), 'falló el vector de prueba del hash canónico')


    def test_redaction_type_keeps_canonical_args_and_late_selected_language(self):
        for value in (0, False, [], {"owner": OPAQUE}):
            with self.subTest(value=value), self.assertRaises(TypeError) as caught:
                redaction.scan_for_secrets(value)
            error = caught.exception
            self.assertEqual(error.args, ('text must be str',))
            for language in ('spanish', 'english', 'spanish'):
                with catalogue.using_language(language):
                    expected = 'el texto debe ser una cadena' if language == 'spanish' else 'text must be str'
                    self.assertEqual(render_error(error), expected)
                self.assertEqual(str(error), 'text must be str')
            error.args = (OPAQUE,)
            with catalogue.using_language('spanish'):
                self.assertEqual(render_error(error), OPAQUE)
        self.assertEqual(redaction.scan_for_secrets('ordinary safe text'), [])

    def test_public_pii_prompt_and_body_refuse_before_backend_or_database_effects(self):
        from kaizen_components import backends
        from kaizen_components.verify import pii_scan, service
        for field in ('prompt', 'body'):
            for value in (0, False, [], {"owner": OPAQUE}):
                for structured in (False, True):
                    with self.subTest(field=field, value=value, structured=structured):
                        payload = {field: value}
                        output = io.StringIO()
                        with patch.object(service, '_payload', return_value=payload), \
                                patch.object(runner, '_resolve_service', return_value=service.execute), \
                                patch.object(backends, 'get_pii_backend') as backend, \
                                patch.object(pii_scan, 'write_tx') as write, patch.object(pii_scan, 'new_id') as identify, \
                                patch.object(pii_scan, 'now') as clock, patch.object(pii_scan, 'validate_record') as validate, \
                                catalogue.using_language('spanish'), redirect_stderr(output):
                            argv = ['verify', 'audit', 'pii_scan'] + (['--output_json'] if structured else [])
                            self.assertEqual(runner.savmi_main(argv), 1)
                        for effect in (backend, write, identify, clock, validate):
                            effect.assert_not_called()
                        if structured:
                            result = json.loads(output.getvalue())
                            self.assertEqual(result['code'], 'ERROR_UNEXPECTED')
                            self.assertEqual(result['message'], 'text must be str')
                        else:
                            self.assertIn('ERROR_UNEXPECTED: el texto debe ser una cadena', output.getvalue())
                        self.assertEqual(payload, {field: value})


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.verify.service', 'kaizen_components.verify.pii_scan',
                 'kaizen_components.delegation_conversion', 'kaizen_components.plan_revision_archive',
                 'kaizen_components.planning_support', 'kaizen_components.redaction', 'kaizen_components.intake_store_schema'],
}
