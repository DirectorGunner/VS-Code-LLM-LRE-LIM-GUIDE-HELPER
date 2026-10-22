"""Publication refusal language preserves selected revisions, journal hashes and effect ordering."""
import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.doctrine import application_selection as selection
from kaizen_components.doctrine import document_operations as documents
from kaizen_components.doctrine import publication_commit as commit
from kaizen_components.doctrine import publication_engine as engine
from kaizen_components.doctrine import publication_journal as journal
from kaizen_components.doctrine import published_generation as generations
from kaizen_components.doctrine.authored_hashes import envelope_sha256
from kaizen_components.doctrine.source_configuration import SourceConfiguration
from kaizen_components.manage import rules_service
from kaizen_components.savmi import catalogue


class PublicationMessageChecks(unittest.TestCase):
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

    def payload(self, **changes):
        return {'items': [], 'documents': [], 'authorization': [], 'expected_heads': {}, **changes}

    def test_selection_refuses_invalid_inputs_without_queries_or_approval_consumption(self):
        conn = Mock()
        with patch.object(selection, 'consume_authorization') as authorization:
            for payload, reason, spanish in [(self.payload(), 'invalid selection fields', 'campos de selección'),
                                             (self.payload(items=[{}]), 'invalid item selection', 'elemento no válida'),
                                             (self.payload(documents=[{}]), 'invalid document operation', 'documento no válida')]:
                self.bilingual(self.denied(lambda: selection.prepare_application(
                    conn, payload, root=self.root, config=self.config, noun='rules')), reason, spanish)
        conn.execute.assert_not_called()
        authorization.assert_not_called()

    def test_selected_identity_and_head_guards_keep_requested_revisions_unchanged(self):
        item = {'entity_id': 'rule_owner', 'revision_id': 'revision_owner', 'revision_sha256': 'hash_owner'}
        record = {'entity_id': item['entity_id'], 'revision_sha256': item['revision_sha256'],
                  'namespace_id': 'owner', 'audience': 'project', 'kind': 'rule'}
        cases = [(record | {'namespace_id': 'other'}, {}, 'item identity, kind, namespace or hash differs', 'espacio de nombres'),
                 (record, {}, 'expected published heads must cover the selected entities exactly', 'abarcar exactamente'),
                 (record, {'rule_owner': 'expected'}, 'published item head changed', 'elemento cambió')]
        for held, heads, reason, spanish in cases:
            payload = self.payload(items=[item], expected_heads=heads)
            before = copy.deepcopy(payload)
            conn = Mock()
            conn.execute.return_value.fetchone.return_value = ('changed',)
            with patch.object(selection, 'read_revision', return_value=held), patch.object(selection, 'consume_authorization') as authorize:
                denied = self.denied(lambda: selection.prepare_application(conn, payload, root=self.root, config=self.config, noun='rules'))
            self.bilingual(denied, reason, spanish)
            self.assertEqual(payload, before)
            authorize.assert_not_called()

    def test_document_operation_recovery_localizes_while_reason_and_generated_html_stay_exact(self):
        metadata = {'schema_version': 2, 'document_id': 'owner_document', 'kind': 'design-reference',
                    'title': 'Owner {ñ}', 'coverage': 'Owner coverage', 'load_when': 'Owner condition',
                    'edit_ownership': 'model', 'scope': 'project', 'targets': ['all']}
        raw = '<!-- kaizen-document\n' + json.dumps(metadata, ensure_ascii=False) + '\n-->\n<html>Owner {ñ}</html>'
        operation = {'path': 'guide/owner.html', 'metadata': metadata, 'content': raw}
        location = Mock()
        location.is_file.return_value = False
        results = []
        with patch.object(documents, 'confined_path', return_value=location):
            denied = self.denied(lambda: documents.prepare_document(self.root, self.config, {}, {}, noun='rules'))
            self.bilingual(denied, documents.TEXT['shape'], 'metadatos exactos', field='required_action')
            self.assertEqual(denied.fields['reason'], 'shape')
            wrong = self.denied(lambda: documents.prepare_document(self.root, self.config, operation | {'content': '<html>missing</html>'}, {}, noun='rules'))
            self.bilingual(wrong, documents.TEXT['html'], 'metadatos exactos', field='required_action')
            for language in ('english', 'spanish'):
                with catalogue.using_language(language):
                    prepared = documents.prepare_document(self.root, self.config, operation, {}, noun='rules')
                    results.append((prepared.raw, prepared.file_sha256, prepared.operation_sha256))
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0][0], raw.encode('utf-8'))
        self.assertEqual(results[0][1], hashlib.sha256(raw.encode('utf-8')).hexdigest())

    def test_actual_public_apply_route_preserves_typed_selection_denial_without_source_effects(self):
        conn = MagicMock()
        conn.execute.return_value.__iter__.return_value = iter(())
        with patch.object(engine, 'write_tx', side_effect=lambda operation: operation(conn, 0)), \
                patch.object(engine, 'publication', return_value=None), patch.object(engine, 'capture_outputs') as capture, \
                patch.object(engine, 'begin_publication') as begin, patch.object(engine, '_disclosure') as disclosure:
            denied = self.denied(lambda: rules_service._apply({'request_id': 'owner_request', 'application': {}},
                verb='edit', noun='rules', root=self.root, config=self.config))
        self.bilingual(denied, 'invalid selection fields', 'campos de selección')
        self.assertEqual(denied.code, 'DENIED_RULE_APPLICATION_SELECTION')
        capture.assert_not_called()
        begin.assert_not_called()
        disclosure.assert_not_called()

    def test_execution_replay_and_current_record_refusals_preserve_request_metadata(self):
        conn = Mock()
        old = {'request': {'input_sha256': 'different'}}
        with patch.object(engine, 'write_tx', side_effect=lambda operation: operation(conn, 0)), \
                patch.object(engine, 'publication', return_value=old), patch.object(engine, 'prepare_application') as prepare:
            denied = self.denied(lambda: engine.prepare_publication({}, request_id='owner', root=self.root, config=self.config, noun='rules'))
        self.bilingual(denied, 'request_id identifies different application inputs', 'otros datos de entrada')
        prepare.assert_not_called()
        baseline = {'namespace_id': 'owner', 'request': {'scope': 'project', 'configuration_sha256': engine._configuration_hash(self.config)}}
        root = self.root
        for record, reason, spanish in [(None, 'publication is missing or belongs to a different namespace', 'la publicación falta'),
                                        (baseline | {'request': baseline['request'] | {'source_root': 'elsewhere'}}, 'publication source root differs', 'raíz de fuentes'),
                                        (baseline | {'request': baseline['request'] | {'configuration_sha256': 'different'}}, 'source configuration changed after publication preparation', 'configuración de fuentes cambió')]:
            with patch.object(engine, 'publication', return_value=record):
                self.bilingual(self.denied(lambda: engine._current(conn, 'owner', self.config, root)), reason, spanish)

    def test_machine_identity_and_completed_restore_refuse_without_native_or_file_effects(self):
        with patch('kaizen_components.doctrine.machine_identity.machine_id_hash', return_value='current'):
            machine = self.denied(lambda: engine._machine_identity(SimpleNamespace(scope='machine'),
                [{'operation': {'metadata': {'machine_id': 'other'}}}]))
        self.bilingual(machine, 'the machine rule identity differs; the user must decide how to handle these files',
                       'el usuario debe decidir', field='required_action')
        self.assertEqual(machine.fields['machine_rules'], 'mismatch')
        with patch.object(engine, 'write_tx', side_effect=lambda operation: operation(Mock(), 0)), \
                patch.object(engine, '_current', return_value={'state': 'completed'}), \
                patch.object(engine, 'remove_source') as remove, patch.object(engine, 'promote_source') as promote:
            denied = self.denied(lambda: engine.restore_publication('owner', root=self.root, config=self.config))
        self.bilingual(denied, 'completed publications cannot be restored as an interrupted attempt', 'publicación completada')
        remove.assert_not_called()
        promote.assert_not_called()

    def test_revalidation_and_commit_refusals_precede_head_updates(self):
        conn = Mock()
        request = {'published_snapshot': {'old': 'hash'}, 'scope': 'project', 'source_generation_id': 'owner'}
        with patch.object(generations, 'read_generation'), patch.object(generations, 'snapshot_heads', return_value={'new': 'hash'}):
            denied = self.denied(lambda: commit.revalidate_authorization(conn, request, 'owner'))
        self.bilingual(denied, 'published selection changed during maintenance', 'durante el mantenimiento')
        conn.execute.assert_not_called()
        prepared = SimpleNamespace(file_sha256='different', path='owner.md')
        request = {'operations': [{'operation': {'metadata': {'document_id': 'owner'}}}], 'noun': 'rules',
                   'outputs': [{'path': 'owner.md', 'after_sha256': 'expected'}]}
        with patch.object(commit, 'prepare_document', return_value=prepared):
            denied = self.denied(lambda: commit.commit_selection(conn, request, root=self.root, config=self.config, created_at='opaque-time'))
        self.bilingual(denied, 'emitted document differs from selected revisions', 'documento generado difiere')
        conn.execute.assert_not_called()

    def test_journal_integrity_missing_and_transition_denials_keep_codes_and_never_append(self):
        conn = Mock()
        conn.execute.return_value.fetchone.return_value = ('owner', '{}', 'wrong-hash', 'time')
        corrupt = self.denied(lambda: journal.publication(conn, 'owner_request'))
        self.bilingual(corrupt, journal.TEXT['integrity'], 'registro de publicación íntegro', field='required_action')
        self.assertEqual(corrupt.code, 'DENIED_RULE_PUBLICATION_INTEGRITY')
        self.assertEqual(corrupt.fields['request_id'], 'owner_request')
        for current, code, fragment in [(None, 'MISSING', 'solicitud de publicación registrada'),
                                        ({'event_sha256': 'different', 'state': 'prepared'}, 'TRANSITION', 'estado registrado')]:
            with patch.object(journal, 'publication', return_value=current), patch.object(journal, '_append') as append:
                denied = self.denied(lambda: journal.advance_publication(conn, request_id='owner', expected_event_sha256='expected',
                    state='staged', details={'owner': '{ñ}'}, created_at='time'))
            self.bilingual(denied, journal.TEXT[code.lower()], fragment, field='required_action')
            self.assertEqual(denied.code, 'DENIED_RULE_PUBLICATION_' + code)
            append.assert_not_called()

    def test_journal_replay_refusal_and_valid_event_bytes_are_language_independent(self):
        request = {'selected_revisions': [], 'authorization': [], 'expected_heads': {}, 'outputs': []}
        conn = Mock()
        with patch.object(journal, 'publication', return_value={'request_sha256': 'different'}), patch.object(journal, '_append') as append:
            denied = self.denied(lambda: journal.begin_publication(conn, request_id='owner', namespace_id='n', request=request, created_at='time'))
        self.bilingual(denied, journal.TEXT['request'], 'nuevo request_id', field='required_action')
        conn.execute.assert_not_called()
        append.assert_not_called()
        calls = []
        for language in ('english', 'spanish'):
            sink = Mock()
            with catalogue.using_language(language):
                journal._append(sink, 'owner', 2, 'staged', {'owner': 'ñ{exact}'}, 'parent-hash', 'time')
            calls.append(sink.execute.call_args)
        self.assertEqual(calls[0], calls[1])
        expected = {'request_id': 'owner', 'sequence': 2, 'state': 'staged', 'details': {'owner': 'ñ{exact}'},
                    'previous_sha256': 'parent-hash', 'created_at': 'time'}
        self.assertEqual(calls[0].args[1][4], envelope_sha256(expected))

    def test_custom_action_and_map_overrides_remain_opaque(self):
        for module in (selection, engine, commit):
            with patch.object(module, 'ACTION', 'owner {ñ}'), catalogue.using_language('spanish'):
                denied = self.denied(lambda: module._deny('published item head changed'))
                self.assertEqual(render_denial(denied), denied.payload())
        for module, reason in ((documents, 'shape'), (journal, 'request')):
            with patch.object(module, 'TEXT', dict(module.TEXT)), catalogue.using_language('spanish'):
                denied = self.denied(lambda: module._deny(reason))
                self.assertEqual(render_denial(denied), denied.payload())
            with patch.dict(module.TEXT, {reason: 'owner {ñ}'}), catalogue.using_language('spanish'):
                denied = self.denied(lambda: module._deny(reason))
                self.assertEqual(render_denial(denied)['required_action'], 'owner {ñ}')


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.doctrine.application_selection', 'kaizen_components.doctrine.document_operations',
                 'kaizen_components.doctrine.publication_engine', 'kaizen_components.doctrine.publication_commit',
                 'kaizen_components.doctrine.publication_journal'],
}
