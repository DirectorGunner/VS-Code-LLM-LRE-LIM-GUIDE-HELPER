"""Language-map generation preserves prior output and keeps help free of writes."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.manage import language_map, languages_service
from kaizen_components.manage.language_inventory import InventoryError
from kaizen_components.manage.translation_drift import translation_drift
from kaizen_components.language_metadata import MetadataError, header
from kaizen_components.savmi import catalogue, parser
from kaizen_components.savmi.contract import LEAVES

NO_DRIFT = {'documents': 0, 'current': 0, 'source_changed': [], 'translation_changed': [], 'header_stale': [],
            'missing': [], 'untranslated': []}


class LanguageMapChecks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=os.environ['KAIZEN_TEST_FIXTURE_ROOT'])
        self.root = Path(self.temp.name)
        (self.root / 'work').mkdir()
        self.addCleanup(self.cleanup)
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def cleanup(self):
        self.temp.cleanup()
        self.assertFalse(self.root.exists())

    def source(self, path='feature/languages/future/nested/a [x]%.txt'):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        parts = target.parts
        language = parts[parts.index('languages') + 1]
        target.write_text(header(language, 'documentation', target.suffix) + 'fixture', encoding='utf-8', newline='\n')
        return target

    def test_generation_growth_and_noop(self):
        self.source()
        first = language_map.generate(self.root, self.root)
        target = self.root / first['path']
        before = target.read_bytes()
        self.assertNotIn(b'\r', before)
        self.assertIn(b'%5Bx%5D%25', before)
        stamp = target.stat().st_mtime_ns
        self.assertFalse(language_map.generate(self.root, self.root)['changed'])
        self.assertEqual(target.stat().st_mtime_ns, stamp)
        self.source('new/owner/languages/new_language/build/file.weird')
        (self.root / 'new/owner/languages/new_language/empty').mkdir()
        self.assertTrue(language_map.generate(self.root, self.root)['changed'])
        self.assertIn(b'new_language/empty', target.read_bytes())
        self.assertIn(b'file.weird', target.read_bytes())
        self.assertEqual(list((self.root / 'work').iterdir()), [])

    def test_spanish_output_and_directory_links(self):
        self.source('docs/languages/spanish/introduction.md')
        with catalogue.using_language('spanish'):
            result = language_map.generate(self.root, self.root)
            self.assertFalse(language_map.generate(self.root, self.root)['changed'])
        self.assertEqual(result['path'], 'docs/languages/spanish/LANGUAGE_MAP.md')
        self.assertIn('Mapa de mantenimiento', (self.root / result['path']).read_text(encoding='utf-8'))

    def test_translation_drift_names_each_document_not_current(self):
        folder = self.root / 'docs/languages/spanish'
        folder.mkdir(parents=True)
        for name in ('a.md', 'b.md'):
            (self.root / 'docs' / name).write_text(name, encoding='utf-8')
            (folder / name).write_text(f'> SHA-256: `{hashlib.sha256(name.encode()).hexdigest()}`\nes {name}',
                                       encoding='utf-8')
        digest = lambda path: hashlib.sha256((self.root / path).read_bytes()).hexdigest()
        entries = [{'source': f'docs/{name}', 'destination': f'docs/languages/spanish/{name}',
                    'source_sha256': digest(f'docs/{name}'),
                    'translation_sha256': digest(f'docs/languages/spanish/{name}')} for name in ('a.md', 'b.md')]
        entries.append({'source': 'docs/c.md', 'destination': 'docs/languages/spanish/c.md',
                        'source_sha256': '0' * 64, 'translation_sha256': '0' * 64})
        (folder / 'SOURCES.json').write_text(json.dumps({'documents': entries}), encoding='utf-8')
        (self.root / 'docs/b.md').write_text('b changed', encoding='utf-8')
        pinned_a = digest('docs/a.md')
        (folder / 'a.md').write_text(f'> SHA-256: `{pinned_a}`\nes a changed', encoding='utf-8')
        (folder / 'b.md').write_text('> SHA-256: `' + '1' * 64 + '`\nes b.md', encoding='utf-8')
        (self.root / 'docs/d.md').write_text('d', encoding='utf-8')
        drift = translation_drift(self.root, self.root, 'spanish')
        self.assertEqual(drift, {'documents': 3, 'current': 0, 'source_changed': ['docs/languages/spanish/b.md'],
                                 'translation_changed': ['docs/languages/spanish/a.md', 'docs/languages/spanish/b.md'],
                                 'header_stale': ['docs/languages/spanish/b.md'],
                                 'missing': ['docs/languages/spanish/c.md'], 'untranslated': ['docs/d.md']})
        self.assertEqual(translation_drift(self.root, self.root, 'english')['documents'], 0)
        with catalogue.using_language('spanish'):
            text = language_map.render(self.root, {'languages': [], 'excluded': []},
                                       language_map.destination(self.root), drift)
        self.assertIn('Documentos: 3; vigentes: 0; fuente modificada: 1', text)
        self.assertIn('[docs/d.md](../../d.md): Documento en inglés sin traducción', text)
        self.assertIn('[docs/languages/spanish/b.md](b.md): Fuente modificada desde la traducción', text)

    def test_project_map_lands_in_the_data_root_and_reads_its_pins_there(self):
        code, data = self.root / 'code', self.root / 'data'
        (data / 'work').mkdir(parents=True)
        folder = data / 'docs/languages/spanish'
        folder.mkdir(parents=True)
        (data / 'docs/a.md').write_text('a', encoding='utf-8')
        pinned = hashlib.sha256(b'a').hexdigest()
        (folder / 'a.md').write_text(f'> SHA-256: `{pinned}`\nes a', encoding='utf-8')
        entry = {'source': 'docs/a.md', 'destination': 'docs/languages/spanish/a.md', 'source_sha256': pinned,
                 'translation_sha256': hashlib.sha256((folder / 'a.md').read_bytes()).hexdigest()}
        (folder / 'SOURCES.json').write_text(json.dumps({'documents': [entry]}), encoding='utf-8')
        (code / 'docs').mkdir(parents=True)
        (code / 'docs/b.md').write_text('b', encoding='utf-8')
        with catalogue.using_language('spanish'):
            result = language_map.generate(code, data)
        self.assertEqual(result['path'], 'docs/languages/spanish/LANGUAGE_MAP.md')
        self.assertTrue((data / result['path']).is_file())
        self.assertFalse((code / 'docs/languages').exists())
        self.assertEqual(result['translation_drift'],
                         {**NO_DRIFT, 'documents': 1, 'current': 1, 'untranslated': ['docs/b.md']})
        self.assertEqual(list((data / 'work').iterdir()), [])

    def test_first_spanish_generation_is_stable(self):
        with catalogue.using_language('spanish'):
            result = language_map.generate(self.root, self.root)
            self.assertEqual(result['folders'], 0)
            self.assertFalse(language_map.generate(self.root, self.root)['changed'])

    def test_map_text_holds_no_long_dash_in_either_language(self):
        row = {'owner': 'feature', 'path': 'feature/languages/future', 'formats': [], 'language': 'future',
               'fallback': False, 'keys': [], 'reference_keys': None, 'missing': [], 'extra': [], 'manifests': [],
               'directories': [], 'files': [{'path': 'feature/languages/future/a.txt', 'format': 'documents'}]}
        excluded = [{'path': 'feature/languages/future/cache', 'reason': 'link'}]
        dashes = (chr(0x2014), chr(0x2013))
        for language, none in (('english', 'none'), ('spanish', 'ninguno')):
            with self.subTest(language=language), catalogue.using_language(language):
                target = language_map.destination(self.root)
                empty = language_map.render(self.root, {'languages': [], 'excluded': []}, target)
                filled = language_map.render(self.root, {'languages': [row], 'excluded': excluded}, target)
                for text in (empty, filled):
                    self.assertFalse(any(dash in text for dash in dashes))
                self.assertIn(f'| {none} | ', empty)
                self.assertIn(f'| {none} | ', filled)
                self.assertIn(f'reference: {none}' if language == 'english' else none, filled)
                self.assertIn('a.txt): ', filled)
                self.assertIn('feature/languages/future/cache: ', filled)

    def test_markdown_escapes_non_windows_names_without_creating_them(self):
        result = language_map._link(self.root, self.root / 'docs/LANGUAGE_MAP.md', 'folder/a|b[x]%.txt')
        self.assertIn('a\\|b\\[x\\]%', result)
        self.assertIn('a%7Cb%5Bx%5D%25.txt', result)

    def test_replace_failure_preserves_previous_map_and_cleans_staging(self):
        self.source()
        target = self.root / language_map.generate(self.root, self.root)['path']
        before = target.read_bytes()
        self.source('feature/languages/future/added.txt')
        with patch.object(language_map.os, 'replace', side_effect=PermissionError('fixture')):
            with self.assertRaises(InventoryError):
                language_map.generate(self.root, self.root)
        self.assertEqual(target.read_bytes(), before)
        self.assertEqual(list((self.root / 'work').iterdir()), [])

    def test_interrupt_cleans_staging_and_preserves_previous_file(self):
        self.source()
        target = self.root / language_map.generate(self.root, self.root)['path']
        before = target.read_bytes()
        self.source('feature/languages/future/added.txt')
        with patch.object(language_map.os, 'replace', side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                language_map.generate(self.root, self.root)
        self.assertEqual(target.read_bytes(), before)
        self.assertEqual(list((self.root / 'work').iterdir()), [])

    def test_parse_failure_preserves_map(self):
        self.source()
        target = self.root / language_map.generate(self.root, self.root)['path']
        before = target.read_bytes()
        self.source('bad/languages/english/bad.tsv')
        with self.assertRaises(InventoryError):
            language_map.generate(self.root, self.root)
        self.assertEqual(target.read_bytes(), before)

    def test_unsafe_destination(self):
        (self.root / 'docs').write_text('not a directory', encoding='utf-8')
        with self.assertRaises(InventoryError) as caught:
            language_map.generate(self.root, self.root)
        self.assertEqual(caught.exception.reason, 'path')

    def test_linked_destination_is_refused_before_writes(self):
        docs = self.root / 'docs'
        docs.mkdir()
        with patch.object(language_map, 'linked', side_effect=lambda path: path == docs):
            with self.assertRaises(InventoryError) as caught:
                language_map.generate(self.root, self.root)
        self.assertEqual(caught.exception.reason, 'path')
        self.assertEqual(list(docs.iterdir()), [])
        self.assertEqual(list((self.root / 'work').iterdir()), [])

    def test_actual_parser_help_and_aliases(self):
        for language, tokens in (('english', ['manage', 'languages', 'map']),
                                 ('spanish', ['gestionar', 'idiomas', 'mapa'])):
            with catalogue.using_language(language):
                option = '--generar' if language == 'spanish' else '--generate'
                invocation = parser.parse(tokens + [option, '--output_json'])
                self.assertTrue(invocation.options['--generate'])
                self.assertTrue(invocation.options['--output_json'])
                with patch.object(language_map, 'generate', side_effect=AssertionError('help wrote')):
                    help_request = parser.parse(tokens + ['--help', option])
                    self.assertIsInstance(help_request, parser.HelpRequest)
                    with self.assertRaises(KaizenDenied) as placement:
                        parser.parse(tokens + [option, '--help'])
                    self.assertIn('help', placement.exception.fields['required_action'])
                    result = languages_service.execute(LEAVES[('manage', 'languages', 'map')], 'map', {})
                self.assertEqual(result['status'], 'OK')
                self.assertIn(option, result['message'])
                with self.assertRaises(KaizenDenied):
                    parser.parse(tokens + ['--check'])

    def test_localized_errors_and_structured_success(self):
        leaf = LEAVES[('manage', 'languages', 'map')]
        for language in ('english', 'spanish'):
            with catalogue.using_language(language), patch.object(language_map, 'generate', side_effect=InventoryError('read', self.root / 'opaque', 'permission')):
                with self.assertRaises(KaizenDenied) as caught:
                    languages_service.execute(leaf, 'map', {'--generate': True})
                self.assertEqual(caught.exception.exit_code, 2)
                self.assertIn('opaque', caught.exception.fields['message'])
                self.assertTrue(caught.exception.fields['required_action'])
        with patch.object(language_map, 'generate', return_value={'path': 'docs/LANGUAGE_MAP.md', 'folders': 3, 'changed': True,
                                                                    'translation_drift': NO_DRIFT}):
            result = languages_service.execute(leaf, 'map', {'--generate': True})
        self.assertEqual([entry['folders'] for entry in result['language_maps']], [3] * len(languages_service.languages()))

    def test_generation_writes_one_map_per_language_with_its_language_active(self):
        leaf = LEAVES[('manage', 'languages', 'map')]
        seen = []

        def generate(code, data):
            seen.append(catalogue.active_language())
            return {'path': language_map.destination(self.root).relative_to(self.root).as_posix(), 'folders': 1,
                    'changed': True, 'translation_drift': NO_DRIFT}

        self.assertEqual(languages_service.languages()[:1], ('english',))
        self.assertIn('spanish', languages_service.languages())
        with patch.object(language_map, 'generate', side_effect=generate):
            result = languages_service.execute(leaf, 'map', {'--generate': True})
        self.assertEqual(seen, list(languages_service.languages()))
        paths = [entry['path'] for entry in result['language_maps']]
        self.assertEqual(paths[:1], ['docs/LANGUAGE_MAP.md'])
        self.assertIn('docs/languages/spanish/LANGUAGE_MAP.md', paths)
        self.assertEqual(len(result['message'].split('\n')), len(paths))

    def test_metadata_error_identifies_field_example_and_action(self):
        leaf = LEAVES[('manage', 'languages', 'map')]
        for language in ('english', 'spanish'):
            with catalogue.using_language(language), patch.object(language_map, 'generate', side_effect=MetadataError('bad.py', 'language', 'mismatch')):
                with self.assertRaises(KaizenDenied) as caught:
                    languages_service.execute(leaf, 'map', {'--generate': True})
                self.assertEqual(caught.exception.fields['field'], 'language')
                self.assertIn('kaizen-language-pack', caught.exception.fields['example'])
                self.assertTrue(caught.exception.fields['required_action'])


KAIZEN_TEST_DECLARATIONS = {'lane': 'core', 'effect': 'filesystem',
                          'subjects': ['kaizen_components.manage.language_map', 'kaizen_components.manage.languages_service',
                                       'kaizen_components.manage.surface', 'kaizen_components.savmi.contract']}
