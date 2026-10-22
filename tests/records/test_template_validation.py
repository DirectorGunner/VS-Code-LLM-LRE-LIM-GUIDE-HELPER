"""Template refusal display preserves source authority, validation and opaque diagnostics."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components.denial_display import render_denial
from kaizen_components.denials import KaizenDenied
from kaizen_components.manage import engine_templates
from kaizen_components.message_display import render_error
from kaizen_components.reprose_engine.classification import authoring_definitions as authoring
from kaizen_components.reprose_engine.classification import bounded_regex as regex
from kaizen_components.reprose_engine.classification import catalog, matchers, schema
from kaizen_components.savmi import catalogue


OPAQUE = 'owner ñ {literal} --help'
FILES = {
    'schema.json': '{}',
    'profiles.toml': 'schema_version = 1\ndefault = "common"\nmandatory_rules = []\n[profiles]\ncommon = ["common"]\n',
    'common/minimal.toml': 'schema_version = 1\n',
}


class TemplateValidationChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))
        regex.compile_pattern.cache_clear()
        self.addCleanup(regex.compile_pattern.cache_clear)

    def failure(self, callback, *args, **kwargs):
        with self.assertRaises(regex.ClassificationError) as caught:
            callback(*args, **kwargs)
        self.assertIs(type(caught.exception), regex.ClassificationError)
        return caught.exception

    def languages(self, error, canonical, *opaque):
        self.assertEqual((str(error), error.args), (canonical, (canonical,)))
        for language in ('spanish', 'english', 'spanish'):
            with catalogue.using_language(language):
                display = render_error(error)
            self.assertEqual(display == canonical, language == 'english')
            for value in opaque:
                self.assertIn(value, display)
            self.assertEqual((str(error), error.args), (canonical, (canonical,)))
        return display

    def test_schema_bounds_fields_and_machine_types_are_unchanged(self):
        cases = [
            (0, {}, {'depth': 25}, 'definition nesting exceeds 24'),
            (True, {'type': 'integer'}, {}, 'expected integer'),
            ('x', {'enum': ['a', 'b']}, {}, "expected one of ['a', 'b']"),
            ({}, {'required': ['field']}, {}, "missing fields ['field']"),
            ({'field': 1}, {'additionalProperties': False}, {}, 'unknown field'),
            ([], {'minItems': 1}, {}, 'invalid item count'),
            ('abc', {'maxLength': 2}, {}, 'invalid string length'),
            (3, {'maximum': 2}, {}, 'value outside bounds'),
        ]
        for value, definition, extra, message in cases:
            with self.subTest(message=message):
                error = self.failure(schema.validate, value, definition, location=OPAQUE, **extra)
                location = OPAQUE + '.field' if message == 'unknown field' else OPAQUE
                self.languages(error, location + ': ' + message, location)
        self.assertIsNone(schema.validate(2, {'type': 'integer', 'minimum': 1, 'maximum': 2}, location='value'))
        self.assertIsNone(schema.validate({'field': [1]}, {'type': 'object', 'required': ['field']}, location='value'))

    def test_regex_flags_and_external_compile_diagnostic_are_preserved(self):
        error = self.failure(regex.compile_pattern, 'a', True)
        self.languages(error, 'content pattern flags are unsupported')
        error = self.failure(regex.compile_pattern, '(')
        self.assertIsInstance(error.__cause__, regex.regex.error)
        opaque = str(error.__cause__)
        self.languages(error, 'invalid content pattern: ' + opaque, opaque)
        self.assertEqual(regex.Pattern('a+').findall('aa b a'), ['aa', 'a'])

    def test_regex_input_timeout_and_substitution_guards_remain(self):
        class Oversize:
            def __len__(self):
                return 2_000_001
        engine = Mock()
        error = self.failure(regex.execute, engine, 'search', Oversize(), rule_id=OPAQUE)
        self.languages(error, OPAQUE + ': pattern input exceeds 2000000 characters', OPAQUE)
        engine.search.assert_not_called()
        engine.search.side_effect = TimeoutError('upstream')
        error = self.failure(regex.execute, engine, 'search', 'a', rule_id=OPAQUE)
        self.languages(error, OPAQUE + ': pattern execution exceeded its bound', OPAQUE)
        subject = regex.Pattern('a', rule_id=OPAQUE)
        subject._compiled = Mock()
        error = self.failure(subject.sub, 'b', Oversize())
        self.languages(error, OPAQUE + ': substitution input exceeds its bound', OPAQUE)
        subject._compiled.sub.assert_not_called()
        subject._compiled.sub.side_effect = TimeoutError('upstream')
        error = self.failure(subject.sub, 'b', 'a')
        self.languages(error, OPAQUE + ': substitution exceeded its bound', OPAQUE)

    def test_a_stalled_match_and_substitution_get_one_wider_retry(self):
        engine = Mock()
        engine.search.side_effect = [TimeoutError('stall'), 'match']
        self.assertEqual(regex.execute(engine, 'search', 'a', rule_id=OPAQUE), 'match')
        self.assertEqual([call.kwargs['timeout'] for call in engine.search.call_args_list], [0.1, 2.0])
        subject = regex.Pattern('a', rule_id=OPAQUE)
        subject._compiled = Mock()
        subject._compiled.sub.side_effect = [TimeoutError('stall'), 'b']
        self.assertEqual(subject.sub('b', 'a'), 'b')
        self.assertEqual([call.kwargs['timeout'] for call in subject._compiled.sub.call_args_list], [0.1, 2.0])

    def test_matcher_declaration_refusals_keep_exact_schema_tokens(self):
        cases = [
            ({'kind': 'regex', 'pattern_ref': 'missing'}, 'pattern or known pattern_ref is required'),
            ({'kind': 'regex', 'pattern': 'a', 'pattern_ref': 'b'}, 'exactly one pattern or pattern_ref is required'),
            ({'kind': 'regex', 'pattern': 'a*'}, 'an ownership expression must not match empty input'),
            ({'kind': 'not', 'children': []}, 'not has an invalid child count'),
            ({'kind': 'block', 'open': 'a'}, 'explicit open and close delimiters are required'),
            ({'kind': 'balanced', 'open': 'a', 'close': 'a'}, 'balanced delimiters must differ'),
            ({'kind': 'literal', 'values': []}, 'nonempty literal values are required'),
        ]
        for node, message in cases:
            with self.subTest(message=message):
                original = deepcopy(node)
                error = self.failure(matchers.validate_match, node, {}, OPAQUE)
                self.languages(error, OPAQUE + ': ' + message, OPAQUE)
                self.assertEqual(node, original)
        node = {'kind': 'literal', 'values': ['TOKEN']}
        self.assertIsNone(matchers.validate_match(node, {}, 'rule'))
        self.assertEqual(matchers.match_ranges(node, 'TOKEN value', {}, 'rule'), [(0, 5)])

    def test_matcher_capture_field_does_not_shadow_display_capture(self):
        cases = [
            ({'kind': 'literal', 'values': ['a'], 'extra': True}, "fields do not apply to literal: ['extra']"),
            ({'kind': 'regex', 'pattern': 'a', 'capture': 'missing'}, 'unknown capture missing'),
        ]
        for language in ('english', 'spanish'):
            for node, message in cases:
                with self.subTest(language=language, message=message), catalogue.using_language(language):
                    original = deepcopy(node)
                    error = self.failure(matchers.validate_match, node, {}, OPAQUE)
                    self.languages(error, OPAQUE + ': ' + message, OPAQUE)
                    self.assertEqual(node, original)

    def test_matcher_runtime_guards_preserve_ranges(self):
        node = {'kind': 'block', 'open': 'BEGIN', 'close': 'END'}
        error = self.failure(matchers.match_ranges, node, 'BEGIN value', {}, OPAQUE)
        self.languages(error, OPAQUE + ': unmatched or over-limit delimited range at 0', OPAQUE)
        error = self.failure(matchers.match_ranges, {'kind': 'literal', 'max_chars': 1}, 'xx', {}, OPAQUE)
        self.languages(error, OPAQUE + ': match unit exceeds configured character bound', OPAQUE)
        match = SimpleNamespace(span=lambda *args: (-1, -1), end=lambda: 1)
        expression = SimpleNamespace(finditer=lambda value: iter([match]))
        with patch.object(matchers, '_regex', return_value=expression):
            error = self.failure(matchers._repeated, {'kind': 'repeated_regex'}, 'a', {}, OPAQUE)
            self.languages(error, OPAQUE + ': ownership capture is absent or empty', OPAQUE)
            error = self.failure(matchers.match_ranges, {'kind': 'regex'}, 'a', {}, OPAQUE)
            self.languages(error, OPAQUE + ': ownership match is absent or empty', OPAQUE)

    def test_authoring_presentation_files_and_placeholders_are_validated(self):
        presentation = {'id': OPAQUE, 'instructions_file': 'instructions.md', 'request_file': 'request.md',
                        'repair_file': 'repair.md'}
        subject = SimpleNamespace(presentations={'view': presentation}, files={}, authoring=(), patterns={})
        error = self.failure(authoring.validate_definitions, subject)
        self.languages(error, OPAQUE + ': missing catalog Markdown file instructions.md', OPAQUE)
        subject.files['instructions.md'] = ''
        error = self.failure(authoring.validate_definitions, subject)
        self.languages(error, 'instructions.md: empty or oversized presentation', 'instructions.md')
        subject.files.update({'instructions.md': 'instructions', 'request.md': '$unknown'})
        error = self.failure(authoring.validate_definitions, subject)
        expected = str(sorted(authoring.FIELDS))
        self.languages(error, 'request.md: placeholders must be exactly ' + expected, expected)

    def test_authoring_definition_identity_and_fixture_polarity_stay_canonical(self):
        policy = {'id': OPAQUE, 'word_pattern': 'word', 'presentation': 'view', 'scope': {}, 'fixtures': []}
        subject = SimpleNamespace(presentations={}, files={}, patterns={}, authoring=[policy])
        error = self.failure(authoring.validate_definitions, subject)
        self.languages(error, OPAQUE + ': missing word pattern', OPAQUE)
        subject.patterns['word'] = {}
        error = self.failure(authoring.validate_definitions, subject)
        self.languages(error, OPAQUE + ': missing presentation', OPAQUE)
        subject.presentations = {'view': {'id': 'view', 'instructions_file': 'i.md', 'request_file': 'q.md', 'repair_file': 'r.md'}}
        subject.files = {'i.md': 'instructions', 'q.md': ' '.join('$' + name for name in sorted(authoring.FIELDS)),
                         'r.md': ' '.join('$' + name for name in sorted(authoring.FIELDS | {'defects_json'}))}
        policy['fixtures'] = [{'name': 'same', 'units': []}, {'name': 'same', 'units': [[]]}]
        error = self.failure(authoring.validate_definitions, subject)
        self.languages(error, OPAQUE + ': duplicate fixture name', OPAQUE)
        policy['fixtures'] = [{'name': 'empty', 'units': []}]
        error = self.failure(authoring.validate_definitions, subject)
        self.languages(error, OPAQUE + ': authoring requires positive and negative fixtures', OPAQUE)
        policy['fixtures'].append({'name': 'positive', 'units': [['text']]})
        self.assertIsNone(authoring.validate_definitions(subject))

    def test_catalogue_identity_files_and_profile_survive_language_switch(self):
        expected = sha256(json.dumps({'profile': 'common', 'files': FILES}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        for language in ('spanish', 'english'):
            with catalogue.using_language(language):
                result = catalog.load_catalog(files=deepcopy(FILES))
            self.assertEqual((result.digest, result.profile, dict(result.files)), (expected, 'common', FILES))
            self.assertEqual((result.rules, result.authoring), ((), ()))

    def test_catalogue_path_profile_and_pattern_refusals_own_only_their_prose(self):
        with patch.object(Path, 'is_dir', return_value=False):
            error = self.failure(catalog.load_catalog, Path('missing'))
        self.languages(error, 'content template directory missing: missing', 'missing')
        cases = [
            ({'../escape': ''}, 'unsafe content catalog file entry'),
            ({'A': '', 'a': ''}, 'case-colliding content catalog paths'),
            ({'schema.json': '{}', 'profiles.toml': 'schema_version = true'}, 'profiles.toml: invalid profile schema'),
            ({**FILES, 'profiles.toml': FILES['profiles.toml'].replace('["common"]', '[]')},
             'profiles.toml: every profile requires the common pack'),
        ]
        for files, message in cases:
            with self.subTest(message=message):
                self.languages(self.failure(catalog.load_catalog, files=files), message)
        with catalog.using_catalog(SimpleNamespace(patterns={})):
            error = self.failure(getattr, catalog.pattern(OPAQUE), 'search')
        self.languages(error, 'missing content pattern ' + OPAQUE, OPAQUE)

    def test_catalogue_wraps_upstream_parse_error_without_translation(self):
        error = self.failure(catalog.load_catalog, files={**FILES, 'schema.json': '{'})
        self.assertIsInstance(error.__cause__, json.JSONDecodeError)
        diagnostic = str(error.__cause__)
        self.languages(error, 'invalid content catalog: ' + diagnostic, diagnostic)

    def test_manage_template_denial_keeps_canonical_bytes_and_displays_owned_error(self):
        error = self.failure(schema.validate, True, {'type': 'integer'}, location=OPAQUE)
        for language in ('english', 'spanish'):
            with patch.object(catalog, 'load_catalog', side_effect=error), catalogue.using_language(language):
                with self.assertRaises(KaizenDenied) as caught:
                    engine_templates.dispatch('--list_templates', {})
                denied = caught.exception
                self.assertEqual((denied.code, denied.exit_code), ('DENIED_CONTENT_TEMPLATES', 2))
                self.assertEqual(denied.payload()['message'], OPAQUE + ': expected integer')
                self.assertEqual(render_denial(denied)['message'], render_error(error))
                self.assertIs(denied.__cause__, error)
            self.assertEqual(denied.payload()['message'], str(error))

    def test_manage_custom_error_formats_once_and_remains_opaque(self):
        class ChangingError(ValueError):
            calls = 0
            def __str__(self):
                self.calls += 1
                return OPAQUE + str(self.calls)
        error = ChangingError()
        with patch.object(catalog, 'load_catalog', side_effect=error), catalogue.using_language('spanish'):
            with self.assertRaises(KaizenDenied) as caught:
                engine_templates.dispatch('--list_templates', {})
            self.assertEqual(render_denial(caught.exception)['message'], OPAQUE + '1')
            self.assertEqual(error.calls, 1)


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.reprose_engine.classification.catalog',
                 'kaizen_components.reprose_engine.classification.schema',
                 'kaizen_components.reprose_engine.classification.bounded_regex',
                 'kaizen_components.reprose_engine.classification.matchers',
                 'kaizen_components.reprose_engine.classification.authoring_definitions',
                 'kaizen_components.manage.engine_templates'],
}
