"""Metadata discovery and complete, portable source projections without a database."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine import bootstrap_maintenance, itemizer, source_migration_read
from kaizen_components.doctrine.discovery import discover_documents
from kaizen_components.doctrine.document_metadata import document_kind
from kaizen_components.doctrine.source_configuration import SourceConfiguration
from kaizen_components.manage import harness_status
from tests.test_doctrine_markdown import marker, packet, rule_document
from tests.test_framework_rules import IDS, RULES, framework
from tests.test_portable_metadata import metadata


class DocumentMetadataChecks(unittest.TestCase):
    def test_unmarked_and_fenced_examples_are_not_documents(self):
        for text in ('# Notes\n', '```markdown\n' + rule_document() + '```\n',
                     '    <!-- kaizen-document\n    {}\n    -->\n'):
            self.assertIsNone(document_kind(text, 'docs/notes.md'))
        self.assertIsNone(document_kind('<html><body>Design</body></html>', 'docs/layout.html'))

    def test_design_reference_marker_is_format_specific(self):
        text = '<!DOCTYPE html>\n' + marker('design-reference') + '<html><body>Design</body></html>'
        self.assertEqual(document_kind(text, 'docs/layout.html'), 'design-reference')
        self.assertEqual(document_kind(text.replace('\n', '\r\n'), 'docs/layout.html'), 'design-reference')
        with self.assertRaises(KaizenDenied):
            document_kind(text, 'docs/layout.md')

    def test_invalid_document_markers_are_refused(self):
        cases = [(marker('rules').replace('1', '2'), 'docs/rules.md'),
                 (marker('rules').replace('1', 'true'), 'docs/rules.md'),
                 (marker('rules').replace('"kind":', '"kind": "rules", "kind":'), 'docs/rules.md'),
                 (marker('rules') * 2, 'docs/rules.md'),
                 (marker('rules'), 'docs/layout.html'),
                 (marker('rules').replace('-->', ''), 'docs/rules.md'),
                 (marker('design-reference').replace('-->', ''), 'docs/layout.html'),
                 ('<html>\n' + marker('design-reference') + '</html>', 'docs/layout.html'),
                 (packet(), 'docs/rules.md')]
        for text, name in cases:
            with self.subTest(text=text[:40], name=name), self.assertRaises(KaizenDenied):
                document_kind(text, name)


class DocumentProjectionChecks(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='doctrine-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        # The projection consumes initial source formats, independent of current published documents.
        self.write('docs/KAIZEN_SYSTEM.md', marker('rules') + framework(RULES))
        self.write('setup/SETUP.md', marker('rules') +
                   '<ul>\n<li id="INS-01"><a class="rule-id" href="#INS-01">INS-01</a> Keep setup bounded.</li>\n</ul>\n')
        rows, definitions, findings, hashes = self.projection()
        self.assertEqual({row['id'] for row in rows}, {'INS-01', *IDS})
        self.assertEqual({row['status'] for row in rows}, {'approved'})
        self.assertEqual((definitions, findings), ([], []))
        self.assertEqual(set(hashes), {'docs/KAIZEN_SYSTEM.md', 'setup/SETUP.md'})

    def write(self, relative, text):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')

    def projection(self):
        return itemizer.parse_doctrine_projection(self.root)

    def test_discovery_admits_marked_sources_and_bounds_the_roots(self):
        self.write('docs/rules.md', rule_document())
        self.write('docs/layout.html', marker('design-reference') + '<html>Layout</html>')
        self.write('docs/manual.md', '# Notes\n')
        self.write('docs/unmarked.html', '<li id="EXT-999">Unmarked</li>')
        self.write('docs/nested/rules.md', rule_document(packet('EXT-102')))
        self.write('user/backup/rules.md', rule_document(packet('EXT-103')))
        rules, definitions, sources = discover_documents(self.root)
        self.assertEqual(definitions, ())
        self.assertIn(('EXT', 'docs/rules.md'), rules)
        self.assertEqual(set(sources), {'docs/rules.md', 'docs/layout.html',
                                       'docs/KAIZEN_SYSTEM.md', 'setup/SETUP.md'})

    def test_layout_hash_changes_without_contributing_rules(self):
        self.write('docs/layout.html', marker('design-reference') + '<html>First</html>')
        before = self.projection()
        self.write('docs/layout.html', marker('design-reference') + '<html>Second</html>')
        after = self.projection()
        self.assertEqual(before[:3], after[:3])
        self.assertNotEqual(before[3]['docs/layout.html'], after[3]['docs/layout.html'])

    def test_each_projection_uses_one_byte_read_per_source(self):
        self.write('docs/rules.md', rule_document())
        reads, original = [], Path.read_bytes

        def capture(path):
            reads.append(path)
            return original(path)

        with patch.object(Path, 'read_bytes', capture):
            rows, _, _, hashes = self.projection()
        self.assertEqual(len(reads), len(set(reads)))
        self.assertEqual(len(reads), len(hashes))
        self.assertIn('EXT-101', {row['id'] for row in rows})

    def test_discovery_refreshes_after_a_document_is_added(self):
        with patch.object(itemizer, '_ENGINE_ROOT', self.root):
            before = itemizer.DOCTRINE_SOURCE_DOCS
            self.write('docs/rules.md', rule_document())
            after = itemizer.DOCTRINE_SOURCE_DOCS
        self.assertNotIn('docs/rules.md', before)
        self.assertIn('docs/rules.md', after)

    def test_empty_malformed_mixed_and_exemption_packets_are_refused(self):
        cases = ((marker('rules'), 'unclosed packet or empty marked document'),
                 (rule_document().replace('"id":', 'broken:'), 'metadata must contain one valid JSON object'),
                 (rule_document(packet() + packet('FLT-101')), 'rule document must declare exactly one family'))
        for source, reason in cases:
            with self.subTest(source=source[:50]):
                self.write('docs/rules.md', source)
                with self.assertRaises(KaizenDenied) as denied:
                    self.projection()
                self.assertEqual(denied.exception.code, 'DENIED_DOCTRINE_DOCUMENT_INVALID')
                self.assertEqual((denied.exception.fields['source_doc'], denied.exception.fields['reason']),
                                 ('docs/rules.md', reason))
        self.write('docs/rules.md', rule_document())
        self.projection()
        self.write('docs/KAIZEN_SYSTEM.md', marker('rules') + packet())
        with self.assertRaises(KaizenDenied) as denied:
            self.projection()
        self.assertEqual(denied.exception.code, 'DENIED_DOCTRINE_DOCUMENT_INVALID')
        self.assertEqual((denied.exception.fields['source_doc'], denied.exception.fields['reason']),
                         ('docs/KAIZEN_SYSTEM.md', 'fixed framework/setup sources use their dedicated entry format'))

    def test_missing_fixed_document_is_refused(self):
        (self.root / 'setup/SETUP.md').unlink()
        with self.assertRaises(KaizenDenied) as denied:
            self.projection()
        self.assertEqual(denied.exception.code, 'DENIED_DOCTRINE_DOC_MISSING')

    def test_duplicate_rule_across_documents_is_refused(self):
        self.write('docs/one.md', rule_document())
        self.assertIn('EXT-101', {row['id'] for row in self.projection()[0]})
        self.write('docs/two.md', rule_document())
        with self.assertRaises(KaizenDenied) as denied:
            self.projection()
        self.assertEqual(denied.exception.code, 'DENIED_DOCTRINE_RULE_DUPLICATE')
        self.assertEqual((denied.exception.fields['field'], denied.exception.fields['value']), ('id', 'EXT-101'))

    def test_duplicate_definition_keys_and_terms_across_documents_are_refused(self):
        self.write('docs/one.md', marker('definitions') + packet('DIC-001', kind='definition'))
        self.assertEqual([row['id'] for row in self.projection()[1]], ['DIC-001'])
        for values, term, field, value in (({'data-semantic-key': 'system.dic-001'}, 'Second', 'semantic_key', 'system.dic-001'),
                                           ({}, 'widget', 'term', 'widget')):
            self.write('docs/two.md', marker('definitions') + packet('DIC-002', kind='definition',
                                                                   metadata=values, term=term))
            with self.subTest(term=term), self.assertRaises(KaizenDenied) as denied:
                self.projection()
            self.assertEqual(denied.exception.code, 'DENIED_DOCTRINE_DEFINITION_DUPLICATE')
            self.assertEqual((denied.exception.fields['field'], denied.exception.fields['value']), (field, value))

    def test_disabled_definition_in_active_use_is_refused(self):
        self.write('docs/definitions.md', marker('definitions') + packet('DIC-001', kind='definition'))
        self.write('docs/rules.md', rule_document(packet(body='Use DIC-001.')))
        rows = self.projection()[0]
        self.assertEqual(next(row for row in rows if row['id'] == 'EXT-101')['definition_ids'], ('DIC-001',))
        self.write('docs/definitions.md', marker('definitions') + packet('DIC-001', kind='definition',
                                                                       metadata={'status': 'disabled'}))
        with self.assertRaises(KaizenDenied) as denied:
            self.projection()
        self.assertEqual(denied.exception.code, 'DENIED_DOCTRINE_STATUS_INVALID')
        self.assertEqual(denied.exception.fields['reason'], 'disabled-definition-in-active-use')
        self.assertEqual(denied.exception.fields['references'], ['EXT-101 -> DIC-001'])

    def test_harness_fallback_discovers_added_and_changed_sources(self):
        stored = self.projection()[3]
        stored.update({'AGENTS.md': 'historical agents hash', 'CLAUDE.md': 'historical claude hash'})
        self.write('AGENTS.md', 'Current agent session context.\n')
        with patch.object(itemizer, '_ENGINE_ROOT', self.root), patch.object(harness_status, 'ENGINE_ROOT', self.root), \
                patch.object(bootstrap_maintenance, 'readiness', return_value={}), \
                patch.object(harness_status, 'fetch_one', return_value=(json.dumps(stored),)), \
                patch.object(harness_status, 'fetch_all', return_value=[]):
            self.assertEqual(harness_status.harness_status()['doctrine_drift'], [])
            self.write('docs/rules.md', rule_document())
            self.assertEqual(harness_status.harness_status()['doctrine_drift'], ['docs/rules.md'])
            setup = self.root / 'setup/SETUP.md'
            self.write('setup/SETUP.md', setup.read_text(encoding='utf-8') + '\nChanged surrounding prose.\n')
            self.assertEqual(harness_status.harness_status()['doctrine_drift'], ['docs/rules.md', 'setup/SETUP.md'])

    def test_sync_drift_excludes_only_root_host_instruction_files(self):
        self.write('docs/AGENTS.md', rule_document())
        stored = self.projection()[3]
        stored.update({'AGENTS.md': 'historical agents hash', 'CLAUDE.md': 'historical claude hash'})
        self.write('AGENTS.md', 'Current agent session context.\n')
        before = itemizer.drift_against('sync', stored, self.root)
        self.assertFalse(before['drift'])
        self.assertNotIn('AGENTS.md', before['docs'])
        self.assertNotIn('CLAUDE.md', before['docs'])
        self.assertIn('docs/AGENTS.md', before['docs'])
        self.write('docs/AGENTS.md', rule_document(packet(body='Changed authoritative source.')))
        after = itemizer.drift_against('sync', stored, self.root)
        self.assertTrue(after['drift'])
        self.assertTrue(after['docs']['docs/AGENTS.md']['changed'])

    def test_migration_reader_uses_real_projection_and_preserves_source_spans(self):
        self.write('docs/rules.md', rule_document(packet(body='Keep **exact** text.\nSecond line.', approved_text='Keep exact text. Second line.')))
        path = self.root / 'docs/rules.md'
        raw = path.read_bytes()
        projected = next(row for row in self.projection()[0] if row['id'] == 'EXT-101')
        declarations = [{'path': 'docs/rules.md', 'metadata': metadata(), 'expected_sha256': hashlib.sha256(raw).hexdigest()}]
        config = SourceConfiguration('fixture', ('docs',))
        documents, origins, findings = source_migration_read.read_migration_sources(declarations, root=self.root, config=config, noun='rules')
        document, = documents
        migrated, = document.packets
        origin = origins[migrated.entity_id]
        self.assertEqual((document.raw, path.read_bytes(), findings), (raw, raw, []))
        self.assertEqual(raw[slice(*origin['body_span'])].decode('utf-8'), migrated.body)
        self.assertEqual(tuple(origin['packet_span']), migrated.packet_span)
        self.assertEqual((origin['source_status'], origin['normalized_projection_hash']), ('approved', projected['content_hash']))


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'filesystem',
    'subjects': ['kaizen_components.doctrine.discovery', 'kaizen_components.doctrine.itemizer',
                 'kaizen_components.doctrine.document_metadata', 'kaizen_components.doctrine.source_migration_read',
                 'kaizen_components.manage.harness_status'],
}
