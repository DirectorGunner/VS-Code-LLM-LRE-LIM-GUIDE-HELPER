"""Archive and source workflow display preserves canonical content and admission behavior."""
import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.doctrine import source_archives as archives
from kaizen_components.doctrine import source_sync as sync
from kaizen_components.doctrine import source_migration as migration
from kaizen_components.doctrine import source_migration_read as reader
from kaizen_components.doctrine import source_migration_render as renderer
from kaizen_components.doctrine import preserved_document as preserved
from kaizen_components.doctrine.authored_hashes import canonical_bytes, envelope_sha256
from kaizen_components.doctrine.source_configuration import SourceConfiguration
from kaizen_components.manage import rules_service
from kaizen_components.savmi import catalogue


class SourceWorkflowChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))
        self.root = Path('owner-root')
        self.config = SourceConfiguration('owner', ('guide',))

    def denied(self, operation):
        with self.assertRaises(KaizenDenied) as caught:
            operation()
        return caught.exception

    def bilingual(self, denied, canonical, spanish, field='reason'):
        before = copy.deepcopy(denied.payload())
        self.assertEqual(before[field], canonical)
        with catalogue.using_language('english'):
            self.assertEqual(render_denial(denied)[field], canonical)
        with catalogue.using_language('spanish'):
            self.assertIn(spanish, render_denial(denied)[field])
        self.assertEqual(json.loads(json.dumps(denied.payload())), before)

    def test_archive_missing_checksum_and_replay_refuse_before_insert(self):
        conn = Mock()
        for row, reason, spanish in [(None, 'archive does not exist', 'no existe'),
                                     (('request', 'kind', '{}', 'changed', 'time'), 'archived payload checksum differs', 'suma de verificación')]:
            conn.execute.return_value.fetchone.return_value = row
            self.bilingual(self.denied(lambda: archives.read_archive(conn, 'owner')), reason, spanish)
        conn.reset_mock()
        conn.execute.return_value.fetchone.return_value = ('owner',)
        with patch.object(archives, 'read_archive', return_value={'payload_sha256': 'changed', 'kind': 'source_migration'}):
            denied = self.denied(lambda: archives.save_archive(conn, request_id='owner', kind='source_migration', payload={}, created_at='time'))
        self.bilingual(denied, 'request ID identifies different captured data', 'otros datos capturados')
        self.assertEqual(len(conn.execute.call_args_list), 1)
        self.assertTrue(conn.execute.call_args.args[0].startswith('SELECT'))

    def test_archive_saved_sql_payload_identity_and_hash_are_language_independent(self):
        payload = {'source': 'Owner {ñ}\r\n', 'findings': [{'required_action': 'review this individual draft before publication'}]}
        calls = []
        for language in ('english', 'spanish'):
            conn = Mock()
            conn.execute.return_value.fetchone.return_value = None
            with catalogue.using_language(language), patch.object(archives, 'read_archive', return_value={'owner': 'unchanged'}):
                result = archives.save_archive(conn, request_id='owner', kind='source_migration', payload=payload, created_at='time')
            self.assertEqual(result, {'owner': 'unchanged'})
            calls.append(conn.execute.call_args.args)
        self.assertEqual(calls[0], calls[1])
        values = calls[0][1]
        self.assertEqual(values[3], canonical_bytes(payload).decode())
        self.assertEqual(values[4], envelope_sha256(payload))
        self.assertEqual(values[0], 'source_archive_' + envelope_sha256({'request_id': 'owner', 'kind': 'source_migration', 'payload_sha256': values[4]}))

    def test_actual_public_archive_return_preserves_namespace_refusal(self):
        record = {'kind': 'source_migration', 'payload': {'namespace_id': 'other', 'noun': 'rules'}}
        with patch.object(rules_service, 'command_context', return_value=(self.root, self.config)), \
                patch.object(archives, 'read_retry', side_effect=lambda operation: operation(Mock())), \
                patch.object(archives, 'read_archive', return_value=record):
            denied = self.denied(lambda: rules_service._execute(SimpleNamespace(area='rules'), 'return', {'--id': 'source_archive_owner'}))
        self.bilingual(denied, 'source archive belongs to a different noun or namespace', 'otro sustantivo del comando')
        self.assertEqual(denied.code, 'DENIED_RULE_SOURCE_ARCHIVE')

    def test_actual_public_configured_sync_rejects_unknown_path_before_source_or_transaction(self):
        payload = {'request_id': 'owner', 'path': 'guide/unknown.md'}
        with patch.object(rules_service, 'command_context', return_value=(self.root, self.config)), \
                patch.object(rules_service, '_payload', return_value=payload), patch.object(sync, 'write_tx') as transaction, \
                patch.object(sync, 'confined_path') as location:
            denied = self.denied(lambda: rules_service._execute(SimpleNamespace(area='rules'), 'sync', {}))
        self.bilingual(denied, 'path must name a configured source', 'fuente configurada')
        self.assertEqual(denied.fields['path'], payload['path'])
        transaction.assert_not_called()
        location.assert_not_called()

    def test_source_sync_replay_refuses_changed_inputs_and_valid_capture_keeps_raw_sql_bytes(self):
        raw = 'Owner {ñ}\r\n'.encode('utf-8')
        document = SimpleNamespace(sha256=hashlib.sha256(raw).hexdigest(), packets=[])
        config = SimpleNamespace(namespace_id='owner', scope='project', adapters={'guide/owner.md': {'metadata': {'kind': 'rules'}}})
        location = Mock()
        location.read_bytes.return_value = raw
        conn = Mock()
        conn.execute.return_value.fetchone.return_value = ('changed',)
        with patch.object(sync, 'confined_path', return_value=location), patch.object(sync, 'read_structural_source', return_value=document), \
                patch.object(sync, 'write_tx', side_effect=lambda operation: operation(conn, 0)):
            denied = self.denied(lambda: sync.sync_source(request_id='owner', path='guide/owner.md', root=self.root, config=config))
        self.bilingual(denied, 'request_id was already used for different inputs', 'otros datos de entrada')
        self.assertEqual(len(conn.execute.call_args_list), 1)
        calls = []
        for language in ('english', 'spanish'):
            sink = Mock()
            sink.execute.return_value.fetchone.return_value = None
            with catalogue.using_language(language), patch.object(sync, 'confined_path', return_value=location), \
                    patch.object(sync, 'read_structural_source', return_value=document), patch.object(sync, 'now', return_value='time'), \
                    patch.object(sync, '_recorded_items', return_value=[]), patch.object(sync, 'write_tx', side_effect=lambda operation: operation(sink, 0)):
                sync.sync_source(request_id='owner', path='guide/owner.md', root=self.root, config=config)
            calls.append(sink.execute.call_args.args)
        self.assertEqual(calls[0], calls[1])
        self.assertEqual(calls[0][1][5], raw)

    def test_actual_public_migration_rejects_empty_declarations_before_projection_and_transaction(self):
        payload = {'request_id': 'owner', 'migrate_sources': []}
        with patch.object(rules_service, 'command_context', return_value=(self.root, self.config)), \
                patch.object(rules_service, '_payload', return_value=payload), patch.object(migration, 'write_tx') as transaction, \
                patch.object(reader, 'parse_doctrine_projection') as projection:
            denied = self.denied(lambda: rules_service._execute(SimpleNamespace(area='rules'), 'sync', {}))
        self.bilingual(denied, 'migration requires explicit source declarations', 'declaraciones explícitas')
        transaction.assert_not_called()
        projection.assert_not_called()

    def test_migration_replay_guard_precedes_item_inserts(self):
        conn = Mock()
        conn.execute.return_value.fetchone.return_value = ('archive',)
        with patch.object(migration, 'read_migration_sources', return_value=((), {}, [])), \
                patch.object(migration, 'write_tx', side_effect=lambda operation: operation(conn, 0)), \
                patch.object(migration, 'read_archive', return_value={'kind': 'source_migration', 'payload': {'input_sha256': 'changed'}}), \
                patch.object(migration, '_insert_item') as insert:
            denied = self.denied(lambda: migration.prepare_source_migration(request_id='owner', declarations=[{'owner': 'ñ'}],
                root=self.root, config=self.config, noun='rules'))
        self.bilingual(denied, 'migration request ID identifies different inputs', 'otros datos de entrada')
        self.assertEqual(len(conn.execute.call_args_list), 1)
        insert.assert_not_called()

    def test_structural_migration_keeps_retained_finding_and_original_spans(self):
        raw = 'Owner {ñ}\r\n'.encode('utf-8')
        metadata = {'kind': 'rules', 'scope': 'project', 'document_id': 'owner'}
        packet = SimpleNamespace(entity_id='entity', kind='rule', body_span=(1, 4), packet_span=(0, 9),
                                 fields={'placement': {'display_id': 'R1'}})
        config = SimpleNamespace(namespace_id='owner', scope='project', source_roots=('guide',), adapters={'guide/owner.md': {'reader': 'owner'}})
        row = {'source_doc': 'guide/owner.md', 'id': 'R1', 'status': 'draft', 'content_hash': 'canonical-hash'}
        location = Mock()
        location.read_bytes.return_value = raw
        declaration = {'path': 'guide/owner.md', 'metadata': metadata, 'expected_sha256': hashlib.sha256(raw).hexdigest()}
        results = []
        with patch.object(reader, 'parse_doctrine_projection', side_effect=lambda root: ([row], [], [], None)), \
                patch.object(reader, 'validate_document_metadata', return_value=metadata), patch.object(reader, 'confined_path', return_value=location), \
                patch.object(reader, 'read_structural_source', return_value=SimpleNamespace(metadata=metadata, packets=[packet])):
            for language in ('english', 'spanish'):
                with catalogue.using_language(language):
                    documents, origins, findings = reader.read_migration_sources([declaration], root=self.root, config=config, noun='rules')
                self.assertEqual(documents[0].raw, raw)
                results.append((origins, findings))
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0][1][0]['required_action'], 'review this individual draft before publication')
        self.assertEqual(results[0][0]['entity']['normalized_projection_hash'], 'canonical-hash')

    def test_malformed_source_capture_preserves_original_concat_and_opaque_subclass_behavior(self):
        reason = reader._malformed_source_reason('guide/ñ{owner}.md')
        self.bilingual(self.denied(lambda: archives.archive_denial(reason)),
                       'source candidate is malformed: guide/ñ{owner}.md', 'formato incorrecto: guide/ñ{owner}.md')
        calls = []

        class OwnerPath(str):
            def __radd__(self, left):
                calls.append(left)
                return 'owner override {ñ}'

            def __format__(self, specification):
                raise AssertionError('original concatenation never formats the path')

        captured = reader._malformed_source_reason(OwnerPath('guide/owner.md'))
        self.assertEqual(calls, ['source candidate is malformed: '])
        self.assertEqual(captured, 'owner override {ñ}')
        with catalogue.using_language('spanish'):
            denied = self.denied(lambda: archives.archive_denial(captured))
            self.assertEqual(render_denial(denied)['reason'], captured)

    def test_preservation_and_candidate_render_keep_human_owned_bytes_and_refuse_overlap(self):
        raw = 'Owner {ñ}\r\n'.encode('utf-8')
        document = SimpleNamespace(raw=raw, metadata={'edit_ownership': 'human'})
        for language in ('english', 'spanish'):
            with catalogue.using_language(language):
                self.assertEqual(renderer.render_source_candidate(document, self.config), (raw, [{'text': raw.decode()}]))
        invalid = {'path': 'guide/owner.md', 'metadata': {'edit_ownership': 'human'}}
        with patch.object(preserved, 'confined_path') as location:
            denied = self.denied(lambda: preserved.prepare_preserved(self.root, self.config, invalid, {}, noun='rules'))
        self.bilingual(denied, 'preservation requires an unchanged configured human-owned source', 'bajo control humano')
        location.assert_not_called()
        packet = SimpleNamespace(packet_span=(2, 8), entity_id='owner', kind='rule', fields={}, body='owner')
        malformed = SimpleNamespace(raw=b'owner raw', metadata={'edit_ownership': 'model'}, packets=[packet], path='guide/owner.md')
        with patch.object(renderer, 'marker_span', return_value=(0, 5)), patch.object(renderer, 'render_document_marker', return_value=b'marker'), \
                patch.object(renderer, 'render_packet', return_value=b'packet'), patch.object(renderer, 'read_exact_packets') as parse:
            denied = self.denied(lambda: renderer.render_source_candidate(malformed, self.config))
        self.bilingual(denied, 'source candidate spans overlap', 'segmentos del candidato de fuente se superponen')
        parse.assert_not_called()

    def test_unowned_archive_reason_and_custom_sync_action_stay_opaque(self):
        reason = 'archive does not exist'
        denied = self.denied(lambda: archives.archive_denial(reason))
        with catalogue.using_language('spanish'):
            self.assertEqual(render_denial(denied)['reason'], reason)
            self.assertIn('conserve y verifique', render_denial(denied)['required_action'])
        with patch.object(sync, 'ACTION', 'owner {ñ}'), catalogue.using_language('spanish'):
            denied = self.denied(lambda: sync._deny('path must name a configured source'))
            self.assertEqual(render_denial(denied), denied.payload())


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.doctrine.source_archives', 'kaizen_components.doctrine.source_sync',
                 'kaizen_components.doctrine.source_migration', 'kaizen_components.doctrine.source_migration_read',
                 'kaizen_components.doctrine.source_migration_render', 'kaizen_components.doctrine.preserved_document'],
}
