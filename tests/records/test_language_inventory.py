"""Filesystem-driven language discovery grows without registrations or code execution."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from kaizen_components.manage.language_inventory import InventoryError, discover
from kaizen_components.language_metadata import MetadataError, header


class InventoryChecks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=os.environ['KAIZEN_TEST_FIXTURE_ROOT'])
        self.root = Path(self.temp.name)
        self.addCleanup(self.cleanup)

    def cleanup(self):
        self.temp.cleanup()
        self.assertFalse(self.root.exists())

    def write(self, path, value):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        parts = target.parts
        language = parts[parts.index('languages') + 1] if 'languages' in parts else 'english'
        role = 'manifest' if target.name == '__init__.py' else 'messages'
        target.write_bytes(header(language, role, target.suffix).encode() + (value.encode('utf-8') if isinstance(value, str) else value))
        return target

    def test_empty_and_unregistered_growth(self):
        self.assertEqual(discover(self.root)['languages'], [])
        self.write('feature/languages/english/english_words.py', "PACK = {'one': '1', 'two': '2'}\n")
        self.write('feature/languages/third/third_words.py', "PACK = {'one': 'uno'}\n")
        first = discover(self.root)
        third = next(row for row in first['languages'] if row['language'] == 'third')
        self.assertEqual(third['missing'], ['two'])
        self.assertFalse(third['fallback'])
        self.write('new/deep/owner/languages/future/build/nested/value.unfamiliar', b'opaque')
        (self.root / 'new/deep/owner/languages/future/empty').mkdir()
        second = discover(self.root)
        future = next(row for row in second['languages'] if row['language'] == 'future')
        self.assertIn('new/deep/owner/languages/future/empty', future['directories'])
        self.assertEqual(future['files'][0]['format'], 'messages')
        self.assertEqual(second, discover(self.root))

    def test_state_excluded_but_same_name_inside_pack_included(self):
        self.write('work/private/languages/secret/a.txt', 'excluded')
        self.write('feature/languages/third/work/a.txt', 'included')
        result = discover(self.root)
        self.assertEqual(len(result['languages']), 1)
        self.assertEqual(result['languages'][0]['files'][0]['path'], 'feature/languages/third/work/a.txt')

    def test_static_manifests_do_not_execute_code(self):
        self.write('feature/languages/english/__init__.py', 'from .words import PACK as WORDS\nPARTS = (WORDS,)\n')
        self.write('feature/languages/english/words.py', "raise RuntimeError('must not execute')\nPACK = {'one': 'one'}\n")
        result = discover(self.root)['languages'][0]
        self.assertEqual(result['keys'], ['one'])
        self.assertEqual(result['manifests'], ['feature/languages/english/__init__.py'])

    def test_missing_manifest_member(self):
        self.write('feature/languages/english/__init__.py', 'from .missing import PACK as WORDS\nPARTS = (WORDS,)\n')
        with self.assertRaises(InventoryError) as caught:
            discover(self.root)
        self.assertEqual(caught.exception.reason, 'manifest')

    def test_duplicate_keys(self):
        self.write('feature/languages/english/words.py', "PACK = {'one': 'a', 'one': 'b'}\n")
        with self.assertRaises(InventoryError) as caught:
            discover(self.root)
        self.assertEqual(caught.exception.reason, 'duplicate')

    def test_malformed_data_and_encoding(self):
        for raw, reason in ((b'no tab', 'data'), (b'a\t\xff', 'encoding')):
            with self.subTest(reason=reason):
                self.write('feature/languages/english/words.tsv', raw)
                with self.assertRaises((InventoryError, MetadataError)) as caught:
                    discover(self.root)
                self.assertEqual(caught.exception.field if isinstance(caught.exception, MetadataError) else caught.exception.reason, reason)

    def test_missing_reference(self):
        self.write('feature/languages/future/words.tsv', 'key\tvalue\n')
        with self.assertRaises(InventoryError) as caught:
            discover(self.root)
        self.assertEqual(caught.exception.reason, 'reference')

    def test_command_documentation_is_not_a_language_pack(self):
        path = self.root / 'docs/CLI/MANAGE/languages/examples/help.md'
        path.parent.mkdir(parents=True)
        path.write_text('# Commands\n', encoding='utf-8')
        self.assertEqual(discover(self.root)['languages'], [])

    def test_missing_or_mismatched_metadata_fails(self):
        path = self.write('feature/languages/english/words.py', "PACK = {'one':'one'}\n")
        original = path.read_text(encoding='utf-8')
        for bad in (original.split('\n', 1)[1], original.replace('"english"', '"spanish"')):
            path.write_text(bad, encoding='utf-8', newline='\n')
            with self.assertRaises(MetadataError):
                discover(self.root)

    def test_unmarked_file_inside_pack_fails(self):
        self.write('feature/languages/english/words.py', "PACK = {'one':'one'}\n")
        path = self.root / 'feature/languages/english/plain.txt'
        path.write_text('unmarked', encoding='utf-8')
        with self.assertRaises(MetadataError):
            discover(self.root)

    def test_unreadable_directory_is_not_silently_skipped(self):
        with patch.object(Path, 'iterdir', side_effect=PermissionError('fixture')):
            with self.assertRaises(InventoryError) as caught:
                discover(self.root)
        self.assertEqual(caught.exception.operation, 'discover')

    def test_link_exclusion_without_traversal(self):
        folder = self.root / 'external'
        folder.mkdir()
        with patch('kaizen_components.manage.language_inventory.linked', side_effect=lambda path: path == folder):
            result = discover(self.root)
        self.assertEqual(result['excluded'], [{'path': 'external', 'reason': 'link'}])

    def test_missing_root_reports_affected_path(self):
        missing = self.root / 'missing'
        with self.assertRaises(InventoryError) as caught:
            discover(missing)
        self.assertEqual(caught.exception.path, str(missing))

    def test_portable_path_collision(self):
        self.write('a.txt', 'a')
        self.write('b.txt', 'b')
        with patch('kaizen_components.manage.language_inventory.unicodedata.normalize', return_value='same'):
            with self.assertRaises(InventoryError) as caught:
                discover(self.root)
        self.assertEqual(caught.exception.reason, 'collision')


KAIZEN_TEST_DECLARATIONS = {'lane': 'core', 'effect': 'filesystem',
                          'subjects': ['kaizen_components.manage.language_inventory']}
