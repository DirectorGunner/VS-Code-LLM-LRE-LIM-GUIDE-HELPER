"""Generation recovery display keeps canonical snapshots and publication effects unchanged."""
import base64
import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.doctrine import publication_archive as archive
from kaizen_components.doctrine import publication_cutover as cutover
from kaizen_components.doctrine import publication_engine as engine
from kaizen_components.doctrine import publication_maintenance as maintenance
from kaizen_components.doctrine import published_generation as generation
from kaizen_components.doctrine import published_import as imports
from kaizen_components.doctrine.authored_hashes import envelope_sha256
from kaizen_components.doctrine.source_configuration import SourceConfiguration
from kaizen_components.manage import rules_service
from kaizen_components.savmi import catalogue


class GenerationMessageChecks(unittest.TestCase):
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

    def test_archive_integrity_refusal_keeps_paths_and_stops_before_staging(self):
        location = Mock()
        location.is_file.return_value = True
        location.read_bytes.return_value = b'owner bytes'
        output = {'path': 'guide/owner.md', 'before_sha256': 'changed', 'after_sha256': 'unused'}
        with patch.object(archive, 'confined_path', return_value=location), \
                patch.object(archive, 'shown_path', return_value='guide/owner.md'), patch.object(archive, '_write_exact') as write:
            denied = self.denied(lambda: archive.capture_outputs(self.root, [output], {}, {}))
        self.bilingual(denied, archive.ACTION, 'preserve los cambios inesperados', field='required_action')
        self.assertEqual(denied.fields['path'], 'guide/owner.md')
        write.assert_not_called()

    def test_archive_capture_retains_exact_unicode_bytes_base64_and_hashes(self):
        raw = 'Owner {ñ}\r\n'.encode('utf-8')
        digest = hashlib.sha256(raw).hexdigest()
        location = Mock()
        location.is_file.return_value = True
        location.read_bytes.return_value = raw
        outputs = [{'path': 'guide/ñ.md', 'before_sha256': digest, 'after_sha256': digest}]
        values = []
        with patch.object(archive, 'confined_path', return_value=location):
            for language in ('english', 'spanish'):
                with catalogue.using_language(language):
                    values.append(archive.capture_outputs(self.root, outputs, {'guide/ñ.md': raw}, {'guide/ñ.md': {'owner': 'ñ'}}))
        self.assertEqual(values[0], values[1])
        self.assertEqual(base64.b64decode(values[0][0]['content']), raw)
        self.assertEqual(values[0][0]['original'], values[0][0]['content'])
        self.assertEqual(values[0][0]['metadata'], {'owner': 'ñ'})

    def test_actual_public_migration_rejects_blank_request_without_opening_transaction(self):
        payload = {'request_id': ' ', 'migration': {'application': {}, 'template': {}}}
        before = copy.deepcopy(payload)
        with patch.object(cutover, 'write_tx') as transaction:
            denied = self.denied(lambda: rules_service._apply(payload, verb='edit', noun='rules', root=self.root, config=self.config))
        self.bilingual(denied, 'cutover request_id must be nonblank', 'no debe estar vacío')
        self.assertEqual(denied.code, 'DENIED_RULE_PUBLICATION_EXECUTION')
        self.assertEqual(payload, before)
        transaction.assert_not_called()

    def test_cutover_replay_guard_keeps_fingerprint_inputs_and_never_captures_files(self):
        payload = {'application': {'owner': 'ñ'}, 'template': {'path': 'docs/BOOTSTRAP.md'}}
        canonical = envelope_sha256(payload)
        for language in ('english', 'spanish'):
            with catalogue.using_language(language), patch.object(cutover, 'write_tx', side_effect=lambda operation: operation(Mock(), 0)), \
                    patch.object(cutover, 'publication', return_value={'request': {'cutover_sha256': 'different'}}), \
                    patch.object(cutover, 'capture_outputs') as capture:
                denied = self.denied(lambda: cutover.prepare_cutover(payload, request_id='owner', root=self.root, config=self.config))
            self.bilingual(denied, 'cutover request identifies different inputs', 'otros datos de entrada')
            self.assertEqual(envelope_sha256(payload), canonical)
            capture.assert_not_called()

    def test_public_repair_requires_completed_generation_without_source_or_journal_effects(self):
        with patch.object(maintenance, 'write_tx', side_effect=lambda operation: operation(Mock(), 0)), \
                patch.object(maintenance, 'publication', return_value=None), \
                patch.object(maintenance, 'read_generation', return_value={'generation_id': None}), \
                patch.object(maintenance, 'capture_outputs') as capture, patch.object(maintenance, 'begin_publication') as begin:
            denied = self.denied(lambda: rules_service._apply({'request_id': 'owner', 'repair': []},
                verb='hash', noun='rules', root=self.root, config=self.config))
        self.bilingual(denied, 'no completed published generation exists', 'generación publicada completada')
        capture.assert_not_called()
        begin.assert_not_called()

    def test_repair_selection_and_retained_bytes_are_verified_before_replacement(self):
        document = {'id': 'revision', 'path': 'guide/owner.md', 'file_sha256': 'wrong', 'metadata': {'kind': 'rules'}}
        conn = MagicMock()
        conn.execute.return_value.__iter__.side_effect = lambda: iter([('owner',)])
        with patch.object(maintenance, 'recorded_publication', return_value={'state': 'completed', 'request': {'outputs': [
                {'path': document['path'], 'after_sha256': 'wrong', 'content': base64.b64encode(b'owner').decode()}]}}):
            denied = self.denied(lambda: maintenance._stored_bytes(conn, 'owner', document))
        self.bilingual(denied, 'retained published bytes failed verification', 'verificación de los bytes')
        with patch.object(maintenance, '_stored_bytes') as stored:
            denied = self.denied(lambda: maintenance._repair_files(conn, self.root, self.config,
                {'documents': {'owner': document}}, [{'document_id': 'owner', 'revision_id': 'different', 'observed_sha256': None}], 'rules'))
        self.bilingual(denied, 'document selection changed or repeats', 'selección del documento cambió')
        stored.assert_not_called()

    def test_generation_refuses_incomplete_or_changed_selections_without_reading_bodies(self):
        conn = Mock()
        base = {'state': 'completed', 'namespace_id': 'owner', 'request': {'scope': 'project'}, 'events': [{'details': {}}]}
        for record, reason, spanish in [(None, 'the selected generation is missing, incomplete or outside this namespace', 'está incompleta'),
                                        (base, 'generation selections are missing', 'faltan las selecciones')]:
            with patch.object(generation, 'publication', return_value=record), patch.object(generation, 'read_revision') as read:
                denied = self.denied(lambda: generation.read_generation(conn, namespace_id='owner', request_id='selected'))
            self.bilingual(denied, reason, spanish)
            read.assert_not_called()
        conn.execute.return_value.fetchone.return_value = None
        with patch.object(generation, 'snapshot_heads', return_value={'published_heads': {'owner': 'revision'}}):
            denied = self.denied(lambda: generation.read_generation(conn, namespace_id='owner'))
        self.bilingual(denied, 'published heads exist without a completed generation', 'sin una generación completada')

    def test_valid_generation_returns_identical_records_and_heads_under_both_languages(self):
        item = {'id': 'revision', 'entity_id': 'owner', 'namespace_id': 'owner', 'audience': 'project',
                'metadata': {}, 'body': 'Owner {ñ}\r\n', 'body_sha256': 'opaque-hash'}
        heads = {'published_heads': {'owner': 'revision'}, 'published_documents': {}}
        record = {'state': 'completed', 'namespace_id': 'owner', 'request': {'scope': 'project'}, 'events': [{'details': heads}]}
        results = []
        with patch.object(generation, 'publication', return_value=record), patch.object(generation, 'read_revision', return_value=item), \
                patch.object(generation, 'verify_reference_graph', return_value={'owner': 'opaque-reference'}):
            for language in ('english', 'spanish'):
                with catalogue.using_language(language):
                    results.append(generation.read_generation(Mock(), namespace_id='owner', request_id='selected'))
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0]['items']['owner'], item)
        self.assertEqual(record['events'][0]['details'], heads)

    def test_import_absent_sources_and_existing_document_refuse_before_inserts(self):
        with patch.object(imports, 'discover_sources', return_value=()), patch.object(imports, 'write_tx') as transaction:
            denied = self.denied(lambda: imports.import_published_sources(request_id='owner', root=self.root, config=self.config, noun='rules'))
        self.bilingual(denied, 'no marked published sources of this noun were found', 'no se encontraron fuentes publicadas')
        transaction.assert_not_called()
        document = SimpleNamespace(path='guide/owner.md', sha256='owner-hash', metadata={'kind': 'rules', 'document_id': 'owner'})
        conn = MagicMock()
        conn.execute.return_value.__iter__.side_effect = lambda: iter(())
        conn.execute.return_value.fetchone.return_value = (1,)
        with patch.object(imports, 'discover_sources', return_value=(document,)), \
                patch.object(imports, 'write_tx', side_effect=lambda operation: operation(conn, 0)), \
                patch.object(imports, 'publication', return_value=None), patch.object(imports, '_insert_document') as insert, \
                patch.object(imports, 'begin_publication') as begin:
            denied = self.denied(lambda: imports.import_published_sources(request_id='owner', root=self.root, config=self.config, noun='rules'))
        self.bilingual(denied, 'document already exists; use its original import request or individual sync', 'solicitud de importación original')
        self.assertEqual(denied.fields['path'], document.path)
        self.assertTrue(all(call.args[0].startswith('SELECT') for call in conn.execute.call_args_list))
        insert.assert_not_called()
        begin.assert_not_called()

    def test_source_framing_and_restored_operations_preserve_exact_bytes_and_stop_promotion(self):
        document = SimpleNamespace(path='guide/owner.html', raw='Owner {ñ}\r\n'.encode('utf-8'), metadata={'kind': 'design-reference'})
        for language in ('english', 'spanish'):
            with catalogue.using_language(language):
                self.assertEqual(imports.source_framing(document, self.config), [{'text': 'Owner {ñ}\r\n'}])
        malformed = SimpleNamespace(path='guide/owner.md', raw=b'owner', metadata={'kind': 'rules'}, packets=[])
        with patch.object(imports, 'markdown_tokens', return_value=[]), patch.object(imports, 'directives', return_value=[]):
            denied = self.denied(lambda: imports.source_framing(malformed, self.config))
        self.bilingual(denied, 'one document marker is required', 'único marcador de documento')
        with patch.object(maintenance, 'prepare_maintenance', return_value={'state': 'aborted'}), \
                patch.object(engine, 'stage_publication') as stage, patch.object(engine, 'promote_publication') as promote:
            denied = self.denied(lambda: maintenance.maintain_publication(request_id='owner', root=self.root, config=self.config, noun='rules'))
        self.bilingual(denied, 'restored operations require a new request ID', 'nuevo ID de solicitud')
        stage.assert_not_called()
        promote.assert_not_called()

    def test_custom_recovery_and_unowned_reasons_remain_opaque(self):
        for module in (maintenance, generation, imports):
            with patch.object(module, 'ACTION', 'owner {ñ}'), catalogue.using_language('spanish'):
                denied = self.denied(lambda: module._deny('generation selections are missing'))
                self.assertEqual(render_denial(denied), denied.payload())
        with patch.object(archive, 'ACTION', 'owner {ñ}'), patch.object(archive, 'shown_path', return_value='owner.md'), \
                catalogue.using_language('spanish'):
            denied = self.denied(lambda: archive._deny(self.root))
            self.assertEqual(render_denial(denied), denied.payload())


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.doctrine.publication_archive', 'kaizen_components.doctrine.publication_cutover',
                 'kaizen_components.doctrine.publication_maintenance', 'kaizen_components.doctrine.published_generation',
                 'kaizen_components.doctrine.published_import'],
}
