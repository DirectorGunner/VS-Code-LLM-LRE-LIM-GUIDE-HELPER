"""Session intake human projections preserve source values, wire fields and evidence."""
import copy
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

from kaizen_components import message_display as display
from kaizen_components import session_attachment_schema as attachments
from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.savmi import catalogue
from kaizen_components.session_import import admission, campaign_migration, campaign_move, parsers
from kaizen_components.session_import import schema_admission, source_paths, storage, verification
from kaizen_components.session_import.parsed import ParsedSession


class SessionIntakeLanguageChecks(TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def denied(self, operation, *args, **kwargs):
        with self.assertRaises(KaizenDenied) as caught:
            operation(*args, **kwargs)
        return caught.exception

    def translated(self, denied, field, canonical, spanish):
        original = copy.deepcopy(denied.fields)
        self.assertEqual(denied.fields[field], canonical)
        self.assertEqual(denied.args, (denied.code,))
        with catalogue.using_language('english'):
            self.assertEqual(render_denial(denied), denied.payload())
        with catalogue.using_language('spanish'):
            self.assertIn(spanish, render_denial(denied)[field])
        self.assertEqual(denied.fields, original)
        self.assertEqual(json.loads(json.dumps(denied.payload())), {'status': 'DENIED', 'code': denied.code, **original})

    def test_source_values_refuse_without_rewriting_provider_evidence(self):
        cases = [(2 ** 70, 'integer outside SQLite range', 'rango de SQLite'),
                 (float('inf'), 'non-finite number', 'número no finito'),
                 ([], 'non-scalar column value', 'no escalar'),
                 ('\ud800', 'invalid Unicode', 'Unicode no válido')]
        for value, original, spanish in cases:
            error = self.denied(admission.validate_value, value, 'Owner {ñ}')
            self.translated(error, 'reason', original, spanish)
            self.assertEqual(error.fields['field'], 'Owner {ñ}')
            self.translated(error, 'required_action',
                            'inspect the source field and supply a transcript with a supported value', 'campo de origen')

    def test_history_source_refuses_before_parsing_or_writing(self):
        source = json.dumps({'display': 'Owner {ñ}', 'sessionId': 'opaque'}).encode('utf-8')
        original = bytes(source)
        error = self.denied(admission.admit_source, 'claude', source)
        self.translated(error, 'required_action',
                        'select a provider transcript or workflow journal, not a history or response log',
                        'no un registro de historial')
        self.assertEqual(source, original)
        self.assertEqual(error.fields['provider'], 'claude')

    def test_control_identity_error_keeps_native_identity_and_source_bytes(self):
        session = ParsedSession('codex', 'Owner\x01{ñ}')
        source = b'owner source bytes'
        parse = Mock(return_value=session)
        with patch.dict(parsers.PARSERS, {'codex': parse}, clear=True):
            error = self.denied(parsers.parse, 'codex', source, 'owner.jsonl')
        self.translated(error, 'required_action', 'supply a transcript with a control-free provider identity',
                        'caracteres de control')
        self.assertEqual(session.native_session_id, 'Owner\x01{ñ}')
        parse.assert_called_once_with(source, 'owner.jsonl')

    def test_path_refusals_preserve_opaque_path_and_resolution_failure(self):
        for path, canonical, spanish in (('', 'an absolute source path is required', 'ruta de origen absoluta'),
                                         ('relative.jsonl', 'relative source paths are not admitted', 'rutas de origen relativas')):
            error = self.denied(source_paths.resolve_source_path, 'codex', path)
            self.translated(error, 'reason', canonical, spanish)
            self.translated(error, 'required_action',
                'select an absolute JSONL transcript in the matching provider session directories or a source beneath a declared root',
                'proveedor correspondiente')
        absolute = str(Path(__file__).resolve().parent / 'owner.jsonl')
        with patch.object(Path, 'resolve', side_effect=OSError('Owner {ñ}')):
            with patch.object(source_paths, 'shown_path', return_value='owner.jsonl'):
                error = self.denied(source_paths.resolve_source_path, 'codex', absolute)
        self.translated(error, 'reason', 'source or provider home cannot be resolved', 'no se puede resolver')
        self.assertEqual(error.fields['path'], 'owner.jsonl')

    def test_transcript_read_failure_preserves_os_detail(self):
        path = str(Path(__file__).resolve())
        opaque = OSError('Owner OS {ñ}')
        with patch.object(Path, 'read_bytes', side_effect=opaque):
            error = self.denied(verification.read_transcript, path)
        self.translated(error, 'required_action', 'restore the transcript or re-register it at its current path',
                        'ruta actual')
        self.assertEqual(error.fields['detail'], str(opaque)[:160])
        self.assertIs(error.__cause__, opaque)

    def test_prefix_refusals_preserve_bytes_hashes_and_lengths(self):
        original = b'owner original'
        digest = verification.prefix_sha256(original, len(original))
        shrank = self.denied(verification.verify_growth, b'owner', len(original), digest, 'native {ñ}')
        self.translated(shrank, 'required_action',
            'the transcript is shorter than its verified prefix, so it was rewritten rather than appended to; investigate before importing',
            'se reescribió en lugar de ampliarse')
        changed = self.denied(verification.verify_growth, b'changed bytes!', len(original), digest, 'native {ñ}')
        self.translated(changed, 'required_action',
            'the already-imported bytes changed, so an imported fact would be overwritten; investigate before importing',
            'se sobrescribiría un hecho importado')
        self.assertEqual(changed.fields['expected_sha256'], digest)
        self.assertEqual(changed.fields['native_session_id'], 'native {ñ}')

    def test_move_contract_uses_declared_fields_and_refuses_before_transaction(self):
        with patch.object(campaign_migration, 'read_retry') as read, patch.object(campaign_migration, 'write_tx') as write:
            boolean = self.denied(campaign_migration.separate_campaign_storage, {'apply': 'yes'})
            required = self.denied(campaign_migration.separate_campaign_storage, {'apply': True})
        read.assert_not_called()
        write.assert_not_called()
        self.translated(boolean, 'reason', 'apply must be a boolean', 'valor booleano')
        self.translated(required, 'reason', 'apply requires the preview_digest returned by a current preview', 'vista previa actual')
        with catalogue.using_language('spanish'):
            reason = render_denial(required)['reason']
            self.assertIn(catalogue.word('field.apply'), reason)
            self.assertIn(catalogue.word('field.preview_digest'), reason)

    def test_changed_move_preview_keeps_proof_and_stops_before_relocation(self):
        conn = Mock()
        proof = {'preview_digest': 'owner digest {ñ}', 'tables': {}}
        with patch.object(campaign_migration, '_preview', return_value=proof), \
                patch.object(campaign_migration, 'write_tx', side_effect=lambda operation, **kwargs: operation(conn, 1)), \
                patch.object(campaign_migration, 'relocate_sources') as move:
            error = self.denied(campaign_migration.separate_campaign_storage, {'apply': True, 'preview_digest': 'old'})
        move.assert_not_called()
        self.translated(error, 'reason', 'preview changed; obtain a fresh preview', 'obtén una nueva')
        self.assertEqual(error.fields['preview_digest'], proof['preview_digest'])
        conn.execute.assert_not_called()

    def test_membership_conflict_and_opaque_forwarding_keep_machine_fields(self):
        conn = Mock()
        conn.execute.return_value.fetchone.return_value = ('member {ñ}',)
        with patch.object(campaign_move, 'columns', return_value=()):
            error = self.denied(campaign_move.validate_members, conn, 'codex')
        self.translated(error, 'reason', 'membership has missing or duplicate source/group', 'ausente o duplicado')
        self.assertEqual(error.fields['member_id'], 'member {ñ}')
        opaque = self.denied(campaign_move.deny, 'Owner conflict {ñ}', identity='opaque')
        with catalogue.using_language('spanish'):
            self.assertEqual(render_denial(opaque)['reason'], 'Owner conflict {ñ}')
            self.assertIn('conflicto identificado', render_denial(opaque)['required_action'])
        self.assertEqual(opaque.fields['identity'], 'opaque')

    def test_storage_schema_and_source_identity_preserve_queries_and_ids(self):
        with patch.object(storage, '_columns', side_effect=[('other',), ('id',)]):
            error = self.denied(storage.source_sql, Mock(), 'codex_agent_sessions')
        self.translated(error, 'reason', 'provider storage columns differ', 'columnas de almacenamiento')
        self.translated(error, 'required_action', 'repair the declared campaign evidence columns before reading this source',
                        'antes de leer esta fuente')
        conn = Mock()
        cursor = conn.execute.return_value
        cursor.description = [('id',), ('native_session_id',)]
        cursor.fetchall.return_value = [('owner row', 'native {ñ}')]
        with patch.object(storage, '_columns', return_value=('id',)):
            conflict = self.denied(storage.resolve_source, conn, 'codex', 'native {ñ}')
        self.translated(conflict, 'reason', 'native identity exists in multiple source rows', 'varias filas de origen')
        self.assertEqual(conflict.fields['native_session_id'], 'native {ñ}')

    def test_schema_refusal_keeps_opaque_database_error(self):
        conn = Mock()
        conn.execute.return_value.fetchone.return_value = None
        with patch.object(schema_admission, '_declared', return_value={}), \
                patch.object(schema_admission, '_check_columns'):
            error = self.denied(schema_admission.admit_import, conn, 'codex')
        self.translated(error, 'reason', 'schema_version row missing or incompatible', 'falta o es incompatible')
        self.translated(error, 'required_action',
            'inspect the provider import schema dependencies; repair only an approved affected object',
            'solo un objeto afectado cuya reparación esté aprobada')
        opaque = self.denied(schema_admission._deny, 'DENIED_SCHEMA_CLASSIFICATION', 'codex', reason='Owner SQLite {ñ}')
        with catalogue.using_language('spanish'):
            self.assertEqual(render_denial(opaque)['reason'], 'Owner SQLite {ñ}')

    def test_controller_refusal_formats_each_opaque_value_once(self):
        calls = []
        class Controller:
            def __repr__(self):
                calls.append('repr')
                return "'Owner {ñ}'"
        conn = Mock()
        conn.execute.return_value.fetchone.return_value = ('present',)
        conn.execute.return_value.fetchall.return_value = [(Controller(), 2)]
        with self.assertRaises(RuntimeError) as caught:
            attachments.validate_session_controllers(conn)
        canonical = "unsupported kaizen_agent_sessions.controller values: 'Owner {ñ}' (2)"
        self.assertEqual(str(caught.exception), canonical)
        with catalogue.using_language('spanish'):
            self.assertEqual(display.render_error(caught.exception),
                             "valores no admitidos de kaizen_agent_sessions.controller: 'Owner {ñ}' (2)")
        self.assertEqual(calls, ['repr'])
        self.assertEqual(caught.exception.args, (canonical,))


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.session_import.admission', 'kaizen_components.session_import.parsers',
                 'kaizen_components.session_import.source_paths', 'kaizen_components.session_import.verification',
                 'kaizen_components.session_import.storage', 'kaizen_components.session_import.schema_admission',
                 'kaizen_components.session_import.campaign_migration', 'kaizen_components.session_import.campaign_move',
                 'kaizen_components.session_attachment_schema'],
}
