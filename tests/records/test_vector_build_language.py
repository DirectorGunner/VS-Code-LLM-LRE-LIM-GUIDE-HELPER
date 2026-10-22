"""Public vector build/prune guidance preserves canonical storage and wire values."""
from contextlib import nullcontext
import copy
import hashlib
import io
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components import message_display as display
from kaizen_components import output, vector_store, vector_store_maintenance
from kaizen_components.code_vectors import generation, generation_files, maintenance, profiles
from kaizen_components.denial_display import render_denial
from kaizen_components.denials import KaizenDenied
from kaizen_components.manage import service, vector_commands
from kaizen_components.savmi import catalogue


class VectorBuildLanguageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def denied(self, operation):
        with self.assertRaises(KaizenDenied) as caught:
            operation()
        return caught.exception

    def bilingual(self, denied, fragment, *, english_same=True):
        before = copy.deepcopy(denied.payload())
        self.assertEqual(denied.args, (denied.code,))
        self.assertEqual(denied.exit_code, 2)
        with catalogue.using_language('english'):
            english = render_denial(denied)
        if english_same:
            self.assertEqual(english, before)
        with catalogue.using_language('spanish'):
            human = render_denial(denied)
            stream = io.StringIO()
            with patch('sys.stderr', stream):
                self.assertEqual(output.emit_error({**human, 'exit_code': denied.exit_code}), 2)
            self.assertIn(fragment, stream.getvalue())
            wire = io.StringIO()
            with patch('sys.stderr', wire):
                output.emit_error(denied.payload(), as_json=True)
        self.assertEqual(json.loads(wire.getvalue()), before)
        self.assertEqual(denied.payload(), before)
        return english, human

    def test_public_rebuild_rejects_bad_batch_before_inventory_and_model(self):
        config = SimpleNamespace(embedding_runtime='transformers', snapshot_path=Mock(return_value=Path('opaque/model')))
        with patch.object(service, '_payload', return_value={'batch_size': 65}), \
                patch.object(service, '_limit', return_value=None), \
                patch.object(vector_commands, '_workspace', return_value=Path('workspace')), \
                patch.object(vector_commands, '_devroot', return_value=Path('devroot')), \
                patch.object(vector_commands, 'load_code_vector_configuration', return_value=config), \
                patch.object(vector_commands, 'model_revision', return_value='a' * 40), \
                patch.object(vector_store, 'funnel_lifecycle', side_effect=lambda *_: nullcontext({})) as lifecycle, \
                patch.object(generation, 'prepare_vector_build') as prepare, \
                patch.object(generation, 'QwenEmbeddingRuntime') as model:
            denied = self.denied(lambda: service._vector(None, 'rebuild', {'--input_json': 'mock'}))
        prepare.assert_not_called()
        model.assert_not_called()
        lifecycle.assert_called_once_with('code-vectors')
        self.bilingual(denied, 'entero entre 1 y 64')

    def test_public_prune_preserves_opaque_profile_identity_without_writes(self):
        with patch.object(service, '_payload', return_value={'profile_id': 'perfil/ñ'}), \
                patch.object(vector_store, 'funnel_lifecycle', side_effect=lambda *_: nullcontext({})), \
                patch.object(vector_store, 'profile_read', return_value={'profiles': []}), \
                patch.object(vector_store_maintenance, 'profile_prune') as mutation:
            denied = self.denied(lambda: service._vector(None, 'prune', {'--input_json': 'mock'}))
        mutation.assert_not_called()
        _, human = self.bilingual(denied, 'identificadores de perfil conocidos')
        self.assertEqual(human['profile_id'], 'perfil/ñ')
        self.assertEqual(human['known_profiles'], {'file': [], 'chunk': []})

    def test_scope_and_count_admission_remedies_keep_exact_limits(self):
        for options, code, fragment in (
            ({'max_files': 0}, 'DENIED_CODE_VECTOR_MAX_FILES', 'entero positivo'),
            ({'batch_size': True}, 'DENIED_CODE_VECTOR_BATCH_SIZE', '1 y 64'),
        ):
            with self.subTest(code=code), patch.object(generation, 'prepare_vector_build') as prepare:
                denied = self.denied(lambda: generation.vector_update(devroot=Path('root'), **options))
            prepare.assert_not_called()
            self.assertEqual(denied.code, code)
            self.bilingual(denied, fragment)
        with patch.object(Path, 'resolve', side_effect=ValueError('opaque path failure')):
            denied = self.denied(lambda: generation_files._scope_prefix(Path('workspace'), 'fuente/ñ'))
        _, human = self.bilingual(denied, 'espacio de trabajo auditado')
        self.assertEqual(human['path'], 'fuente/ñ')

    def test_whole_corpus_reasons_use_explicit_ownership_and_keep_path(self):
        raw = b'pass\n'
        source = generation_files._FileSource(1, 'carpeta', 'ñ.py', hashlib.sha256(raw).hexdigest())
        cases = [
            (OSError('opaque read'), set(), {}, [], 'source is unreadable', 'no se puede leer'),
            (b'changed', set(), {}, [], 'source differs from the captured inventory', 'difiere del inventario'),
            (raw, set(), {}, [], 'whole-file payload lacks current ready source provenance', 'procedencia vigente'),
            (raw, {1}, {1: {'source_sha256': source.sha256}}, [{'chunk_id': 7, 'start_line': 1, 'end_line': 1, 'chunk_sha256': 'x'}],
             'chunk payloads do not cover the current exact source units', 'unidades exactas'),
        ]
        for read, ids, ready, chunks, canonical, fragment in cases:
            fake = Mock()
            if isinstance(read, Exception):
                fake.read_bytes.side_effect = read
            else:
                fake.read_bytes.return_value = read
            with self.subTest(reason=canonical), \
                    patch.object(generation_files, '_ready_file_status', return_value=ready), \
                    patch.object(generation_files, '_vectored_ids', side_effect=[ids, set()]), \
                    patch.object(generation_files, '_files_in_scope', return_value=[source]), \
                    patch.object(generation_files, 'source_path', return_value=fake), \
                    patch.object(generation_files, 'chunk_source', return_value=[]), \
                    patch.object(vector_store, 'chunks_for_file', return_value=chunks):
                denied = self.denied(lambda: generation_files._verify_corpus_sources(Path('root'), 2, 3))
            self.assertEqual(denied.fields['reason'], canonical)
            _, human = self.bilingual(denied, fragment)
            self.assertEqual(human['path'], 'carpeta/ñ.py')
            self.assertIn('verificar', human['required_action'])
        with patch.object(generation_files, '_ready_file_status', return_value={}), \
                patch.object(generation_files, '_vectored_ids', side_effect=[{4}, set()]), \
                patch.object(generation_files, '_files_in_scope', return_value=[]):
            denied = self.denied(lambda: generation_files._verify_corpus_sources(Path('root'), 2, 3))
        self.bilingual(denied, 'elementos elegibles')

    def test_commit_inventory_fence_refuses_before_shard_mutation(self):
        source = generation_files._FileSource(1, '', 'ñ.py', 'a' * 64)
        with patch.object(generation_files, 'read_retry', return_value=((9,), (source.sha256,))), \
                patch.object(vector_store, 'build_commit') as commit:
            denied = self.denied(lambda: generation_files._commit_file_vector(
                profile_key=2, source=source, vector=[0.0], token_count=1,
                revision=8, lease_token='opaque-lease', checked_at='stamp'))
        commit.assert_not_called()
        self.bilingual(denied, 'reanude')

    def test_guarded_fence_preserves_cause_and_unknown_details(self):
        cause = KaizenDenied('DENIED_VECTOR_PRECONDITION', {'precondition': 'opaque'}, exit_code=2)
        with patch.object(profiles, 'read_retry', return_value=1), \
                patch.object(vector_store, 'profile_read', return_value={'profiles': [
                    {'state': 'active', 'payload_rows': 2, 'expected_vector_count': 2}]}), \
                patch.object(vector_store_maintenance, 'profile_validate', side_effect=cause):
            denied = self.denied(lambda: profiles.complete_active_update(2, 3, 1))
        self.assertIs(denied.__cause__, cause)
        english, _ = self.bilingual(denied, 'reanude gestionar', english_same=False)
        self.assertEqual(denied.fields['required_action'], 'resume vector-update')
        self.assertEqual(english['required_action'], 'resume manage vector rebuild')
        custom = {'required_action': 'resume vector-update', 'owner': 'opaque'}
        denied = self.denied(lambda: profiles._guarded(Mock(side_effect=cause), code='CUSTOM', details=custom))
        with catalogue.using_language('spanish'):
            self.assertEqual(render_denial(denied)['required_action'], custom['required_action'])
        other = KaizenDenied('UNRELATED', custom)
        self.assertIs(self.denied(lambda: profiles._guarded(Mock(side_effect=other), code='CUSTOM', details={})), other)

    def test_profile_pair_and_revision_errors_preserve_stored_identifiers(self):
        denied = self.denied(lambda: profiles.validate_model_revision('REVISION/ñ'))
        self.bilingual(denied, '40 o 64 caracteres hexadecimales')
        rows = [{'state': 'active', 'payload_rows': 1, 'expected_vector_count': 1},
                {'state': 'ready', 'payload_rows': 1, 'expected_vector_count': 1}]
        with patch.object(vector_store, 'profile_read', side_effect=[{'profiles': [row]} for row in rows]), \
                patch.object(profiles, 'complete_active_update') as active, \
                patch.object(profiles, 'validate_built_profiles') as candidate:
            denied = self.denied(lambda: profiles.finish_vector_build(2, 3, 1, allow_partial=False, verify_sources=Mock()))
        active.assert_not_called()
        candidate.assert_not_called()
        _, human = self.bilingual(denied, 'ambos perfiles en servicio')
        self.assertEqual(human['states'], ['active', 'ready'])

    def test_partial_completion_keeps_retained_canonical_action(self):
        with patch.object(vector_store, 'profile_read', return_value={'profiles': [
                {'state': 'building', 'payload_rows': 1, 'expected_vector_count': 2}]}), \
                patch.object(profiles, 'mark_build_interrupted') as mark:
            result = profiles.finish_vector_build(2, 3, 1, allow_partial=True, verify_sources=Mock())
        mark.assert_called_once_with('VECTOR_SCOPE_INCOMPLETE')
        self.assertEqual(result['required_action'],
                         'resume `manage vector rebuild` for the remaining scope or omit selection limits to complete the corpus')
        stream = io.StringIO()
        with catalogue.using_language('spanish'), patch('sys.stdout', stream):
            output.emit({'status': 'OK', 'completion': result})
        self.assertIn(f"  required_action: {result['required_action']}\n", stream.getvalue())

    def prepared(self, state='ready'):
        return {'capacity': {'state': state, 'audited_file_count': 1, 'committed_target_vector_count': 0},
                'file_profile': {'profile_key': 2}, 'chunk_profile': {'profile_key': 3},
                'fenced_inventory_revision': 1, 'lease_token': 'opaque-lease'}

    def test_capacity_refusal_keeps_confirmation_identity_and_translated_fields(self):
        with patch.object(generation, 'prepare_vector_build', return_value=self.prepared('approval_required')), \
                patch.object(generation, 'installed_model_artifacts', return_value=[]), \
                patch.object(generation, 'QwenEmbeddingRuntime') as model:
            denied = self.denied(lambda: generation.vector_update(devroot=Path('root')))
        model.assert_not_called()
        _, human = self.bilingual(denied, 'proyección exacta')
        self.assertEqual(human['lease_token'], 'opaque-lease')
        with catalogue.using_language('spanish'):
            self.assertIn(catalogue.word('field.confirm_projection'), human['required_action'])
            self.assertIn(catalogue.word('field.lease_token'), human['required_action'])
            self.assertIn(catalogue.word('flag.input_json'), human['required_action'])

    def test_failure_forwarding_keeps_canonical_once_only_and_opaque_equal_text(self):
        class OpaqueError(RuntimeError):
            def __init__(self):
                super().__init__('source is unreadable')
                self.strings = 0

            def __str__(self):
                self.strings += 1
                return super().__str__()

            def __format__(self, _spec):
                raise AssertionError('unexpected opaque formatting')

        owned = display.exception(RuntimeError, 'core.manage.vector_build.coverage.unreadable')
        opaque = OpaqueError()
        for error, expected in ((owned, 'no se puede leer'), (opaque, 'source is unreadable')):
            with self.subTest(owned=error is owned), \
                    patch.object(generation, 'prepare_vector_build', return_value=self.prepared()), \
                    patch.object(generation, 'installed_model_artifacts', return_value=[]), \
                    patch.object(generation, 'validate_current_runtime'), \
                    patch.object(generation, 'resolve_embedding_model_path', return_value=Path('opaque/model')), \
                    patch.object(generation, 'QwenEmbeddingRuntime', side_effect=error), \
                    patch.object(generation, 'mark_build_interrupted') as mark:
                denied = self.denied(lambda: generation.vector_update(devroot=Path('root'), runtime='transformers'))
            self.assertIs(denied.__cause__, error)
            mark.assert_called_once_with('VECTOR_UPDATE_FAILED')
            _, human = self.bilingual(denied, expected)
            self.assertEqual(human['reason'], expected if error is opaque else 'no se puede leer el archivo fuente')
        self.assertEqual(opaque.strings, 1)


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.code_vectors.generation', 'kaizen_components.code_vectors.generation_files',
                 'kaizen_components.code_vectors.profiles',
                 'kaizen_components.code_vectors.maintenance'],
}
