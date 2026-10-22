"""Feature language data is validated without executing feature packages or data."""
import builtins
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from kaizen_components import language_pack_data as data


class PackDataChecks(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(
            prefix='pack_data_', dir=os.environ['KAIZEN_TEST_FIXTURE_ROOT'])
        self.root = Path(self.temporary.name)
        self.addCleanup(self._remove_root)
        self.enterContext(patch.object(data, 'ROOT', self.root))

    def _remove_root(self):
        self.temporary.cleanup()
        self.assertFalse(self.root.exists())

    def write(self, relative, content):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode('utf-8'))
        return path

    def package(self, owner='fixture.feature', language='english', *, manifest=None, topics=None):
        directory = '/'.join(owner.split('.')) + '/languages/' + language
        self.write(directory + '/__init__.py', manifest if manifest is not None else
                   'from .english_words import PACK as WORDS\nPARTS = (WORDS,)\n')
        for topic, content in (topics or {'english_words': "PACK = {'word': 'value'}\n"}).items():
            self.write(directory + '/' + topic + '.py', content)
        return self.root / directory

    def refused(self, reason, operation, *args):
        with self.assertRaises(data.PackDataError) as caught:
            operation(*args)
        self.assertEqual(caught.exception.reason, reason)
        return caught.exception.fields

    def test_literal_values_and_manifest_order_are_exact_and_results_are_fresh(self):
        owner = 'fixture.feature'
        self.package(owner, manifest='"""Reference data."""\nfrom .english_first import PACK as FIRST\n'
                     'from .english_second import PACK as SECOND\nPARTS = (SECOND, FIRST)\n', topics={
                         'english_first': '"""Annotated reference topic."""\nfrom __future__ import annotations\n'
                                          "PACK: dict[str, str] = {'first': 'á {opaque} %!\\n'}\n",
                         'english_second': "PACK = {'second': 'two'}\n"})
        parts = data.load_parts(owner, 'english')
        self.assertIsInstance(parts, tuple)
        self.assertEqual(parts, ({'second': 'two'}, {'first': 'á {opaque} %!\n'}))
        parts[1]['first'] = 'caller changed copy'
        self.assertEqual(data.read_topic(owner, 'english', 'english_first'), {'first': 'á {opaque} %!\n'})
        self.assertEqual(data.load_parts(owner, 'english')[1]['first'], 'á {opaque} %!\n')

    def test_empty_manifest_is_a_present_valid_package(self):
        self.package(manifest='PARTS = ()\n')
        self.assertEqual(data.load_parts('fixture.feature', 'english'), ())

    def test_only_missing_language_directory_raises_exact_module_absence(self):
        with self.assertRaises(ModuleNotFoundError) as caught:
            data.load_parts('fixture.feature', 'spanish')
        self.assertEqual(caught.exception.name, 'fixture.feature.languages.spanish')
        (self.root / 'fixture/feature/languages/spanish').mkdir(parents=True)
        fields = self.refused('parts', data.load_parts, 'fixture.feature', 'spanish')
        self.assertEqual(fields['issue'], 'read')
        self.write('fixture/feature/languages/spanish/__init__.py', 'PARTS = ()\n')
        self.assertEqual(data.load_parts('fixture.feature', 'spanish'), ())
        self.refused('mapping', data.read_topic, 'fixture.feature', 'spanish', 'spanish_missing')

    def test_known_directory_file_and_invalid_utf8_are_malformed(self):
        self.write('fixture/file/languages/english', 'not a directory')
        self.refused('parts', data.load_parts, 'fixture.file', 'english')
        self.package()
        self.write('fixture/feature/languages/english/__init__.py', b'\xff')
        self.refused('parts', data.load_parts, 'fixture.feature', 'english')
        self.package()
        self.write('fixture/feature/languages/english/english_words.py', b'\xff')
        self.refused('mapping', data.load_parts, 'fixture.feature', 'english')

    def test_manifest_rejects_executable_or_ambiguous_declarations(self):
        invalid = (
            'import os\nPARTS = ()\n',
            'from fixture import PACK as WORDS\nPARTS = (WORDS,)\n',
            'from ..english_words import PACK as WORDS\nPARTS = (WORDS,)\n',
            'from .english_words import OTHER as WORDS\nPARTS = (WORDS,)\n',
            'from .english_words import PACK as WORDS\nPARTS = ()\n',
            'from .english_words import PACK as WORDS\nPARTS = (WORDS, WORDS)\n',
            'from .english_words import PACK as WORDS\nfrom .english_words import PACK as AGAIN\nPARTS = (WORDS, AGAIN)\n',
            'from .english_words import PACK as WORDS\nfrom .english_other import PACK as WORDS\nPARTS = (WORDS,)\n',
            'PARTS = []\n', 'PARTS = tuple()\n', 'PARTS = ()\nPARTS = ()\n',
            'PARTS = (MISSING,)\n', 'raise RuntimeError("must not execute")\n',
        )
        for manifest in invalid:
            with self.subTest(manifest=manifest):
                self.package(manifest=manifest)
                self.refused('parts', data.load_parts, 'fixture.feature', 'english')

    def test_topic_rejects_executable_values_and_invalid_declarations(self):
        invalid = (
            ('mapping', 'PACK = dict(word="value")\n'),
            ('mapping', 'PACK = {}\nraise RuntimeError("must not execute")\n'),
            ('mapping', 'from os import environ\nPACK = {}\n'),
            ('mapping', 'from __future__ import division\nPACK = {}\n'),
            ('mapping', 'from __future__ import annotations as alternate\nPACK = {}\n'),
            ('mapping', 'from __future__ import annotations\nfrom __future__ import annotations\nPACK = {}\n'),
            ('mapping', 'PACK = {}\nfrom __future__ import annotations\n'),
            ('mapping', 'PACK = {}\nPACK = {}\n'),
            ('mapping', 'PACK = [\n'),
            ('key_type', 'PACK = {1: "value"}\n'),
            ('key_type', 'PACK = {**{"word": "value"}}\n'),
            ('value_type', 'PACK = {"word": 1}\n'),
            ('value_type', 'PACK = {"word": None}\n'),
            ('value_type', 'PACK = {"word": f"value"}\n'),
            ('value_type', 'PACK = {"word": str("value")}\n'),
        )
        for reason, content in invalid:
            with self.subTest(content=content):
                self.package(topics={'english_words': content})
                self.refused(reason, data.load_parts, 'fixture.feature', 'english')

    def test_duplicate_literal_key_is_refused_before_literal_evaluation(self):
        self.package(topics={'english_words': 'PACK = {\n "same": "one",\n "same": "two",\n}\n'})
        with patch.object(data.ast, 'literal_eval', side_effect=AssertionError('duplicate reached evaluation')) as evaluate:
            fields = self.refused('duplicate_key', data.load_parts, 'fixture.feature', 'english')
        evaluate.assert_not_called()
        self.assertEqual((fields['key'], fields['first_line'], fields['line']), ('same', 2, 3))

    def test_manifest_and_topic_syntax_cannot_escape_the_data_directory(self):
        self.package()
        outside = self.write('outside.py', "PACK = {'outside': 'unchanged'}\n")
        before = outside.read_bytes()
        for owner in ('../outside', 'fixture/feature', 'fixture\\feature', 'fixture..feature', '', None):
            with self.subTest(owner=owner):
                self.refused('parts', data.load_parts, owner, 'english')
        for language in ('../english', 'english/other', 'english\\other', 'English', '', None):
            with self.subTest(language=language):
                self.refused('name', data.load_parts, 'fixture.feature', language)
        for topic in ('../outside', 'english_words.py', 'other/file', 'other\\file', '__init__', '', None):
            with self.subTest(topic=topic):
                self.refused('mapping', data.read_topic, 'fixture.feature', 'english', topic)
        self.assertEqual(outside.read_bytes(), before)

    def test_feature_and_language_initializers_never_execute_or_import(self):
        owners = ('kaizen_components.orchestration', 'kaizen_components.backends',
                  'kaizen_components.skill_management', 'setup', 'kaizen_components.transcriptor')
        for owner in owners:
            self.package(owner)
            segments = owner.split('.')
            for count in range(1, len(segments) + 1):
                self.write('/'.join(segments[:count]) + '/__init__.py',
                           'raise RuntimeError("feature initialization must not execute")\n')
            self.write('/'.join(segments) + '/languages/__init__.py',
                       'raise RuntimeError("language parent must not execute")\n')
        original_import = builtins.__import__
        attempts = []

        def guarded_import(name, *args, **kwargs):
            if any(name == owner or name.startswith(owner + '.') for owner in owners):
                attempts.append(name)
                raise AssertionError('feature import attempted: ' + name)
            return original_import(name, *args, **kwargs)

        with patch.object(builtins, '__import__', side_effect=guarded_import):
            for owner in owners:
                with self.subTest(owner=owner):
                    self.assertEqual(data.load_parts(owner, 'english'), ({'word': 'value'},))
                    self.assertEqual(data.read_topic(owner, 'english', 'english_words'), {'word': 'value'})
        self.assertEqual(attempts, [])

    def test_resolved_directory_manifest_and_topic_stay_under_root(self):
        approved = self.root / 'approved'
        directory = approved / 'fixture/feature/languages/english'
        self.write('approved/fixture/feature/languages/english/__init__.py',
                   'from .english_words import PACK as WORDS\nPARTS = (WORDS,)\n')
        self.write('approved/fixture/feature/languages/english/english_words.py', "PACK = {'word': 'value'}\n")
        external = self.write('external/english_words.py', "PACK = {'outside': 'untouched'}\n")
        original_resolve = Path.resolve
        cases = ((directory, external.parent, 'parts'),
                 (directory / '__init__.py', external, 'parts'),
                 (directory / 'english_words.py', external, 'mapping'))
        for redirected, destination, reason in cases:
            with self.subTest(path=redirected.name):
                def resolve(path, *args, **kwargs):
                    return destination if path == redirected else original_resolve(path, *args, **kwargs)

                with patch.object(data, 'ROOT', approved), patch.object(Path, 'resolve', resolve):
                    self.refused(reason, data.load_parts, 'fixture.feature', 'english')
        self.assertEqual(external.read_text(encoding='utf-8'), "PACK = {'outside': 'untouched'}\n")


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.language_pack_data'],
}
