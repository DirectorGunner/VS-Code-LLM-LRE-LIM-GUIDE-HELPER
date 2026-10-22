"""Inert language declarations have canonical, format-aware identities."""
import json
from pathlib import Path
import unittest

from kaizen_components.language_metadata import MetadataError, declaration, header, inspect


class MetadataChecks(unittest.TestCase):
    def test_envelopes_and_payload_preservation(self):
        for suffix in ('.py', '.tsv', '.md', '.html', '.future'):
            for language in ('english', 'spanish', 'future'):
                with self.subTest(suffix=suffix, language=language):
                    raw = (header(language, 'messages', suffix) + 'opaque data\n').encode()
                    value, body = inspect(raw, Path('file' + suffix), language)
                    self.assertEqual(value, declaration(language, 'messages'))
                    self.assertEqual(body, 'opaque data\n')

    def test_json_remains_valid(self):
        value = {'_kaizen_language_pack': declaration('spanish', 'provenance'), 'documents': []}
        raw = json.dumps(value).encode()
        metadata, body = inspect(raw, Path('file.json'), 'spanish')
        self.assertEqual(metadata, value['_kaizen_language_pack'])
        self.assertEqual(json.loads(body), value)

    def test_reject_invalid_or_duplicate_headers(self):
        good = header('english', 'messages')
        for bad in ('PACK = {}\n', good + good, good.replace('"schema_version":1', '"schema_version":2'),
                    good.replace('"english"', '"spanish"'), good.replace('"messages"', '"bad"'),
                    good.replace('"language_pack"', '"code"'), good.replace('"schema_version":1', '"schema_version":true'),
                    good.replace('{', '{"kind":"language_pack",', 1), 'print(1)\n' + good):
            with self.subTest(bad=bad), self.assertRaises(MetadataError):
                inspect(bad.encode(), Path('file.py'), 'english')

    def test_preserve_interpreter_and_doctype_placement(self):
        for prefix, suffix in (('#!/usr/bin/env python3\n', '.py'), ('<!DOCTYPE html>\n', '.html')):
            value, body = inspect((prefix + header('english', 'documentation', suffix) + 'body').encode(), Path('file' + suffix))
            self.assertEqual(body, prefix + 'body')
            self.assertEqual(value['language'], 'english')

    def test_ordinary_document_is_not_declared(self):
        self.assertIsNone(inspect(b'# Help\n', Path('help.md'), required=False)[0])


KAIZEN_TEST_DECLARATIONS = {'lane': 'core', 'effect': 'pure',
                          'subjects': ['kaizen_components.language_metadata']}
