"""Explicit funnel receipts localize human denials without changing canonical IPC."""
from contextlib import nullcontext
from contextvars import copy_context
import copy
import json
from pathlib import Path
import unittest
from unittest.mock import MagicMock, Mock, patch

from kaizen_components import vector_presentation as presentation, vector_store, vector_store_maintenance
from kaizen_components.denial_display import render_denial
from kaizen_components.denials import KaizenDenied
from kaizen_components.manage import service
from kaizen_components.orchestration.loopback_support import LoopbackServer
from kaizen_components.savmi import catalogue
from kaizen_components.vector_funnel import FunnelService
from kaizen_components import vector_funnel_write as mutations


class VectorFunnelLanguageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))
        self.funnel = FunnelService.__new__(FunnelService)
        self.funnel.corpus_id = 'code-vectors'
        self.funnel.corpus_type = 'code'
        self.funnel.unusable = None
        self.funnel.conn = Mock()
        self.funnel.conn.execute.return_value.fetchone.return_value = ('perfil/ñ', 'active', 'float32')
        self.funnel.lock = Mock()
        self.funnel.lock.acquire.return_value = True
        self.server = LoopbackServer.__new__(LoopbackServer)
        self.server.token = 'opaque-token'
        self.server.handler = Mock(wraps=self.funnel.handle)
        self.requests = []
        self.replies = []
        runtime = MagicMock()
        token_file = runtime.__truediv__.return_value
        token_file.is_file.return_value = True
        token_file.read_text.return_value = 'opaque-token'
        self.enterContext(patch('kaizen_components.vector_registry.funnel_runtime_dir', return_value=runtime))
        self.enterContext(patch('kaizen_components.vector_registry.corpus_row', return_value={}))
        self.enterContext(patch('kaizen_components.vector_registry.shard_file', return_value=Path('opaque/shard')))
        self.enterContext(patch('kaizen_components.orchestration.loopback.send_request', side_effect=self.transport))
        self.spawn = self.enterContext(patch.object(vector_store, '_spawn_funnel', side_effect=AssertionError('no process')))

    def transport(self, _root, _runtime, request, **_options):
        self.requests.append(copy.deepcopy(request))
        answer = self.server._dispatch(json.dumps(request).encode('utf-8'))
        self.replies.append(copy.deepcopy(answer))
        return json.loads(json.dumps(answer))

    def denied(self, operation):
        with self.assertRaises(KaizenDenied) as caught:
            operation()
        return caught.exception

    def public_prune(self, *, as_json=False):
        with patch.object(service, '_payload', return_value={'profile_id': 'perfil/ñ'}), \
                patch.object(vector_store, 'funnel_lifecycle', side_effect=lambda *_: nullcontext({})), \
                patch.object(vector_store, 'profile_read', return_value={'profiles': [{'profile_key': 7}]}):
            return self.denied(lambda: service._vector(None, 'prune', {'--input_json': 'mock', '--output_json': as_json}))

    def test_actual_public_prune_localizes_only_human_projection(self):
        canonical = None
        for language, fragment in (('english', 'promote another'), ('spanish', 'promueva primero')):
            with self.subTest(language=language), catalogue.using_language(language):
                denied = self.public_prune()
                self.assertIn(fragment, render_denial(denied)['required_action'])
            before = denied.payload()
            self.assertEqual(before['required_action'],
                             'promote another profile pair first; a profile is prunable once it is no longer active')
            self.assertEqual(before['profile_id'], 'perfil/ñ')
            self.assertNotIn('_vector_presentation', before)
            self.assertEqual(json.loads(json.dumps(before)), before)
            if canonical is not None:
                self.assertEqual(before, canonical)
            canonical = before
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(self.server.handler.call_count, 2)
        self.assertEqual(self.requests[1]['presentation'], {'version': 1, 'language_pack': 'spanish'})
        statements = [call.args[0] for call in self.funnel.conn.execute.call_args_list]
        self.assertFalse(any(statement.startswith(('DELETE', 'UPDATE', 'INSERT')) for statement in statements))
        self.spawn.assert_not_called()

    def test_public_json_has_default_request_and_canonical_error(self):
        with catalogue.using_language('spanish'), presentation.human_scope(True):
            denied = self.public_prune(as_json=True)
            self.assertEqual(render_denial(denied), denied.payload())
        self.assertNotIn('presentation', self.requests[-1])
        self.assertNotIn('_vector_presentation', self.replies[-1])

    def test_private_client_keeps_default_protocol(self):
        with catalogue.using_language('spanish'):
            denied = self.denied(lambda: vector_store_maintenance.profile_prune('code-vectors', scope='file', profile_key=7, checked_at='stamp'))
            self.assertEqual(render_denial(denied), denied.payload())
        self.assertNotIn('presentation', self.requests[-1])
        self.assertNotIn('_vector_presentation', self.replies[-1])

    def test_actual_stale_schema_denial_precedes_transaction(self):
        with catalogue.using_language('spanish'):
            with patch.object(mutations, 'MUTATION_SCHEMA_VERSION', 2):
                denied = self.public_prune()
            self.assertEqual(denied.code, 'DENIED_VECTOR_MUTATION_SCHEMA')
            self.assertIn('esquema tipado de modificación', render_denial(denied)['required_action'])
        self.funnel.conn.execute.assert_not_called()
        self.assertEqual(denied.fields['expected_schema'], 2)
        self.assertEqual(denied.fields['received_schema'], 1)

    def test_actual_stale_read_schema_has_owned_recovery(self):
        with catalogue.using_language('spanish'), presentation.human_scope(True):
            response = vector_store._send('code-vectors', 'vector/profile-read', {'schema': 0})
            denied = self.denied(lambda: vector_store._ok(response, 'code-vectors', 'vector/profile-read'))
            self.assertIn('esquema tipado de lectura', render_denial(denied)['required_action'])
        self.assertEqual(denied.code, 'DENIED_VECTOR_READ_SCHEMA')
        self.funnel.conn.execute.assert_not_called()

    def test_concurrent_profile_disappearance_has_owned_recovery(self):
        self.funnel.conn.execute.return_value.fetchone.return_value = None
        with catalogue.using_language('spanish'):
            denied = self.public_prune()
            self.assertIn('cambió después de leerlo', render_denial(denied)['required_action'])
        self.assertEqual(denied.code, 'DENIED_VECTOR_PRECONDITION')
        self.assertEqual(denied.fields['precondition'], 'profile_present')
        self.assertEqual(denied.fields['profile_key'], 7)

    def test_authentication_precedes_presentation_and_effects(self):
        request = {'op': 'vector/profile-prune', 'token': 'wrong',
                   'presentation': {'version': 1, 'language_pack': 'spanish'}, 'args': {}}
        answer = self.server._dispatch(json.dumps(request).encode())
        self.assertEqual(answer['code'], 'DENIED_LOOPBACK_AUTH')
        self.server.handler.assert_not_called()
        self.funnel.conn.execute.assert_not_called()

    def test_nonstring_operation_keeps_existing_unknown_operation_denial(self):
        for operation in ([], {}, ['vector/profile-prune'], {'op': 'vector/profile-prune'}):
            for presentation_fields in ({}, {'presentation': {'version': 1, 'language_pack': 'spanish'}}):
                with self.subTest(operation=operation, presentation=presentation_fields):
                    request = {'op': operation, 'token': 'opaque-token', 'args': {}, **presentation_fields}
                    response = self.server._dispatch(json.dumps(request).encode('utf-8'))
                    self.assertEqual(response['code'], 'DENIED_VECTOR_OP_UNKNOWN')
                    self.assertEqual(response['op'], str(operation or ''))
                    with catalogue.using_language('spanish'), presentation.human_scope(True):
                        self.assertIs(presentation.request_for(request), request)
        self.funnel.conn.execute.assert_not_called()

    def test_invalid_language_or_presentation_never_dispatches_operation(self):
        for selected in ({'version': True, 'language_pack': 'spanish'},
                         {'version': 1, 'language_pack': '../invalid'},
                         {'version': 1, 'language_pack': 'spanish', 'extra': True}):
            with self.subTest(selected=selected):
                request = {'op': 'vector/profile-prune', 'token': 'opaque-token', 'args': {}, 'presentation': selected}
                answer = self.server._dispatch(json.dumps(request).encode())
                self.assertEqual(answer['status'], 'DENIED')
        self.funnel.lock.acquire.assert_not_called()
        self.funnel.conn.execute.assert_not_called()

    def valid_receipt(self):
        with catalogue.using_language('spanish'):
            self.public_prune()
        return copy.deepcopy(self.requests[-1]), copy.deepcopy(self.replies[-1])

    def test_malformed_receipts_never_create_ownership(self):
        request, response = self.valid_receipt()
        changes = [
            lambda packet: packet.update(version=True),
            lambda packet: packet.update(language_pack='english'),
            lambda packet: packet.update(fields=[]),
            lambda packet: packet['fields'][0].update(key='not.owned'),
            lambda packet: packet['fields'][0].update(field='reason'),
            lambda packet: packet['fields'][0].update(canonical='different'),
            lambda packet: packet.update(extra='ignored'),
        ]
        canonical = {key: value for key, value in response.items() if key != '_vector_presentation'}
        for index, change in enumerate(changes):
            with self.subTest(index=index):
                altered = copy.deepcopy(response)
                change(altered['_vector_presentation'])
                result = presentation.restore_response(request, altered)
                self.assertEqual(result, canonical)
                self.assertIsNone(presentation.response_action(result))
        altered = copy.deepcopy(response)
        altered['required_action'] = 'edited canonical action'
        self.assertIsNone(presentation.response_action(presentation.restore_response(request, altered)))

    def test_opaque_same_text_is_not_inferred_owned(self):
        message = 'promote another profile pair first; a profile is prunable once it is no longer active'
        opaque = KaizenDenied('DENIED_VECTOR_PRUNE_ACTIVE_PROFILE', {'required_action': message}, exit_code=2)
        with patch.object(self.funnel, '_profile_prune', side_effect=opaque), catalogue.using_language('spanish'):
            denied = self.public_prune()
            self.assertEqual(render_denial(denied)['required_action'], message)
        self.assertNotIn('_vector_presentation', self.replies[-1])

    def test_receipt_failure_returns_canonical_denial_without_repeat(self):
        with patch.object(presentation, '_words', side_effect=RuntimeError('display unavailable')), \
                catalogue.using_language('spanish'):
            denied = self.public_prune()
        self.assertEqual(denied.code, 'DENIED_VECTOR_PRUNE_ACTIVE_PROFILE')
        self.assertNotIn('_vector_presentation', self.replies[-1])
        self.assertEqual(self.server.handler.call_count, 1)
        self.assertEqual(len(self.requests), 1)

    def test_old_worker_without_receipts_executes_once(self):
        canonical = {'status': 'DENIED', 'code': 'DENIED_VECTOR_PRUNE_ACTIVE_PROFILE', 'required_action': 'old worker action'}
        self.server.handler = Mock(return_value=canonical)
        with catalogue.using_language('spanish'):
            denied = self.public_prune()
            self.assertEqual(render_denial(denied)['required_action'], 'old worker action')
        self.server.handler.assert_called_once()
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.replies, [canonical])

    def test_inherited_context_is_bound_to_origin_thread_and_private_ops_stay_exact(self):
        request = {'op': 'vector/profile-prune', 'args': {'opaque': 'ñ'}, 'token': 'secret', 'epoch': 0}
        with catalogue.using_language('spanish'), presentation.human_scope(True):
            copied = copy_context()
            presented = presentation.request_for(request)
            self.assertEqual(presented['args'], request['args'])
            self.assertNotIn('presentation', request)
            with patch.object(presentation, 'current_thread', return_value=object()):
                self.assertIs(copied.run(presentation.request_for, request), request)
            private = {**request, 'op': 'vector/swap'}
            self.assertIs(presentation.request_for(private), private)
        self.assertIs(presentation.request_for(request), request)

    def test_changed_local_field_drops_receipt_without_formatting_opaque_data(self):
        request, response = self.valid_receipt()
        result = presentation.restore_response(request, response)
        self.assertIsNotNone(presentation.response_action(result))
        result['required_action'] = 'changed'
        self.assertIsNone(presentation.response_action(result))


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.vector_presentation', 'kaizen_components.vector_funnel_dispatch',
                 'kaizen_components.vector_funnel_mutations', 'kaizen_components.vector_funnel_maintenance',
                 'kaizen_components.vector_funnel_read',
                 'kaizen_components.vector_funnel_write', 'kaizen_components.vector_store',
                 'kaizen_components.vector_store_maintenance',
                 'kaizen_components.manage.service'],
}
