"""Public text admission translates display without changing canonical validation evidence."""
import argparse
import io
import json
from contextlib import redirect_stderr
import unittest
from unittest.mock import patch

from kaizen_components import hashing
from kaizen_components.message_display import render_error
from kaizen_components.scope import source_records
from kaizen_components.savmi import catalogue, runner


class HashLanguageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def source_failure(self):
        args = argparse.Namespace(source_id='opaque {ñ}', authority_tier='owner',
                                  url_or_repository='opaque-path', summary=42, body='')
        with patch.object(source_records.db, 'write_tx') as transaction:
            with self.assertRaises(TypeError) as caught:
                source_records.source_add(args)
        transaction.assert_not_called()
        return caught.exception

    def test_source_admission_refuses_before_database_and_keeps_original_exception(self):
        for language in ('english', 'spanish', 'english'):
            with self.subTest(language=language), catalogue.using_language(language):
                error = self.source_failure()
                self.assertEqual(error.args, ('text must be a string',))
                expected = 'el texto debe ser una cadena' if language == 'spanish' else str(error)
                self.assertEqual(render_error(error), expected)

    def test_word_and_character_counters_have_same_type_guard_and_display(self):
        for counter in (hashing.word_count, hashing.character_count):
            for value in (42, ['opaque'], {'opaque': 'value'}, None):
                with self.subTest(counter=counter.__name__, value=value), catalogue.using_language('spanish'):
                    with self.assertRaises(TypeError) as caught:
                        counter(value)
                    self.assertEqual(caught.exception.args, ('text must be a string',))
                    self.assertEqual(render_error(caught.exception), 'el texto debe ser una cadena')

    def test_valid_counts_and_canonical_hash_are_language_independent(self):
        payload = {'summary': 'Texto opaco. Dos frases.', 'body': 'a {b} ñ'}
        results = []
        for language in ('english', 'spanish'):
            with catalogue.using_language(language):
                results.append((hashing.word_count(payload['summary']),
                                hashing.character_count(payload['summary']), hashing.utc_text_hash(payload)))
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0][:2], (4, 24))

    def test_public_error_projection_keeps_json_message_canonical(self):
        error = self.source_failure()
        for structured in (False, True):
            output = io.StringIO()
            argv = ['scope', 'source', 'assess'] + (['--output_json'] if structured else [])
            with catalogue.using_language('spanish'), redirect_stderr(output), \
                    patch.object(runner, '_resolve_service', side_effect=error):
                self.assertEqual(runner.savmi_main(argv), 1)
            if structured:
                self.assertEqual(json.loads(output.getvalue())['message'], 'text must be a string')
            else:
                self.assertIn('el texto debe ser una cadena', output.getvalue())


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.hashing', 'kaizen_components.scope.source_records', 'kaizen_components.savmi.runner'],
}
