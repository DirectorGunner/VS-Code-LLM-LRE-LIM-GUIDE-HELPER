"""Source admission uses localized guidance without changing source records."""
import io
import json
from contextlib import redirect_stderr
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi import catalogue, runner
from kaizen_components.scope import service, source_records as sources


class SourceLanguageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def payload(self):
        return {'source_id': 'opaque/{ñ}', 'authority_tier': 'normative', 'url_or_repository': 'opaque://{source}',
                'summary': 'A source summary with sufficient original authored detail.', 'body': 'Original {owner} body.',
                'version_or_commit': None, 'retrieved_at': None, 'content_hash': None, 'license': None, 'supersedes': None}

    def test_each_required_field_uses_active_spelling_but_keeps_machine_identity(self):
        for field, spanish in (('source_id', 'id_de_fuente'), ('authority_tier', 'nivel_de_autoridad'),
                               ('url_or_repository', 'url_o_repositorio'), ('summary', 'resumen')):
            for language in ('english', 'spanish', 'english'):
                payload = self.payload()
                payload[field] = None
                with self.subTest(field=field, language=language), catalogue.using_language(language), patch.object(sources.db, 'write_tx') as writes:
                    with self.assertRaises(KaizenDenied) as caught:
                        sources.source_add(SimpleNamespace(**payload))
                    flag = catalogue.word('flag.input_json')
                error = caught.exception
                self.assertEqual((error.code, error.exit_code), ('DENIED_REQUIRED_FIELDS', 2))
                self.assertEqual(error.fields['fields'], [field])
                if language == 'english':
                    self.assertEqual(error.fields['required_action'], f'name {field} in the --input_json payload')
                else:
                    self.assertEqual(error.fields['required_action'], f'indica {spanish} en la carga de {flag}')
                writes.assert_not_called()

    def test_public_assess_refuses_before_record_writes_in_both_output_modes(self):
        for structured in (False, True):
            output = io.StringIO()
            payload = self.payload()
            payload['source_id'] = None
            argv = ['scope', 'source', 'assess'] + (['--output_json'] if structured else [])
            with catalogue.using_language('spanish'), patch.object(service, '_payload', return_value=payload), \
                    patch.object(sources.db, 'write_tx') as writes, redirect_stderr(output):
                self.assertEqual(runner.savmi_main(argv), 2)
            writes.assert_not_called()
            if structured:
                result = json.loads(output.getvalue())
                self.assertEqual(result['code'], 'DENIED_REQUIRED_FIELDS')
                self.assertEqual(result['fields'], ['source_id'])
            self.assertIn('id_de_fuente', output.getvalue())

    def test_admitted_source_parameters_and_return_value_are_language_invariant(self):
        from kaizen_components import schemas
        answers, calls = [], []
        for language in ('english', 'spanish'):
            connection = Mock()
            def write(operation):
                operation(connection, 0)
            with catalogue.using_language(language), patch.object(sources.db, 'write_tx', side_effect=write), \
                    patch.object(sources.db, 'new_id', return_value='s_fixed'), patch.object(sources.db, 'now', return_value='2000-01-01T00:00:00Z'), \
                    patch.object(schemas, 'validate_record'), patch.object(sources, 'validate_text_fields'):
                answers.append(sources.source_add(SimpleNamespace(**self.payload())))
            calls.append(connection.execute.call_args_list)
        self.assertEqual(calls[0], calls[1])
        self.assertEqual(answers[0], answers[1])
        self.assertIn('opaque/{ñ}', str(calls[0]))
        self.assertIn('Original {owner} body.', str(calls[0]))


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.scope.source_records', 'kaizen_components.scope.service'],
}
