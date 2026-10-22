"""Negotiated human responses execute once and leave canonical clients and contexts intact."""
import io
import json
import sys
from contextlib import redirect_stderr, redirect_stdout
from contextvars import Context, copy_context
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import attach_denial
from kaizen_components.message_display import exception, text
from kaizen_components.payload_display import owned_payload
from kaizen_components.orchestration import control_presentation as presentation
from kaizen_components.orchestration import daemon_cli, loopback, supervisor
from kaizen_components.orchestration.supervision import boot_control
from kaizen_components.savmi import catalogue

KEY = 'runtime.manage.session_intake.approval.identity'


def request(language='spanish', *, operation='approve'):
    result = {'op': operation, 'token': 'TOKEN', 'args': {'opaque': '{ñ}'}, 'epoch': 0}
    if language is not None:
        result['presentation'] = {'language_pack': language}
    return result


class ControlLanguageChecks(TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def test_default_and_private_operations_preserve_object_and_exception_identity(self):
        original = {'status': 'OK', 'message': 'Stored {ñ}'}
        for envelope in (request(None), request(operation='workflow/control'), request(operation='ping')):
            route = Mock(return_value=original)
            self.assertIs(presentation.present_control(envelope, route), original)
            route.assert_called_once_with(envelope)
        error = RuntimeError('opaque {ñ}')
        with self.assertRaises(RuntimeError) as caught:
            presentation.present_control(request(None), Mock(side_effect=error))
        self.assertIs(caught.exception, error)

    def test_human_projection_is_shallow_and_does_not_mutate_canonical_mapping(self):
        message = text(KEY)
        nested = {'message': message.canonical}
        canonical = owned_payload({'status': 'DENIED', 'message': message.canonical, 'nested': nested}, message=message)
        route = Mock(return_value=canonical)
        result = presentation.present_control(request(), route)
        route.assert_called_once()
        self.assertIn('aprobación', result['message'])
        self.assertEqual(canonical['message'], message.canonical)
        self.assertIs(result['nested'], nested)
        self.assertEqual(json.loads(loopback._encode_response(canonical)), dict(canonical))
        self.assertEqual(json.loads(loopback._encode_response(result)), result)

    def test_edited_or_opaque_metadata_never_translates(self):
        message = text(KEY)
        canonical = owned_payload({'status': 'DENIED', 'message': message.canonical}, message=message)
        canonical['message'] = 'Owner replacement {ñ}'
        self.assertEqual(presentation.present_control(request(), lambda _: canonical), dict(canonical))
        for error in (RuntimeError(message.canonical), RuntimeError('Provider {ñ}')):
            result = presentation.present_control(request(), Mock(side_effect=error))
            self.assertEqual(result, {'status': 'ERROR', 'code': 'ERROR_LOOPBACK_HANDLER', 'message': str(error)})

    def test_owned_exception_is_human_only_and_resets_after_exception(self):
        error = exception(ValueError, KEY)
        original = error.args
        route = Mock(side_effect=error)
        result = presentation.present_control(request(), route)
        route.assert_called_once()
        self.assertIn('aprobación', result['message'])
        self.assertEqual(error.args, original)
        self.assertEqual(catalogue.active_language(), 'english')
        self.assertIsNone(presentation._HUMAN.get())

    def test_unknown_exception_preserves_single_str_conversion(self):
        class OpaqueError(Exception):
            calls = 0
            def __str__(self):
                self.calls += 1
                return 'Provider {ñ}'
            def __format__(self, specification):
                raise AssertionError('original boundary used str')
        error = OpaqueError()
        result = presentation.present_control(request(), Mock(side_effect=error))
        self.assertEqual(result['message'], 'Provider {ñ}')
        self.assertEqual(error.calls, 1)

    def test_post_effect_projection_fault_returns_completed_result_without_retry(self):
        result = {'status': 'OK', 'id': 'durable-id'}
        route = Mock(return_value=result)
        with patch.object(presentation, 'render_payload', side_effect=RuntimeError('renderer fault')):
            self.assertIs(presentation.present_control(request(), route), result)
        route.assert_called_once()
        self.assertEqual(catalogue.active_language(), 'english')

    def test_denial_projection_failure_keeps_the_original_completed_refusal(self):
        message = text(KEY)
        denied = attach_denial(KaizenDenied('DENIED_TEST', {'required_action': message.canonical}), required_action=message)
        route = Mock(side_effect=lambda _: presentation.denial_payload(denied))
        with patch.object(presentation, 'render_denial', side_effect=RuntimeError('renderer fault')):
            self.assertEqual(presentation.present_control(request(), route), denied.payload())
        route.assert_called_once()
        self.assertEqual(denied.fields, {'required_action': message.canonical})

    def test_malformed_presentation_refuses_before_effects(self):
        route = Mock(side_effect=AssertionError('effect'))
        for value in (None, [], 'spanish', {}, {'language_pack': 1}, {'language_pack': 'spanish', 'other': True}):
            envelope = request()
            envelope['presentation'] = value
            self.assertEqual(presentation.present_control(envelope, route),
                             {'status': 'DENIED', 'code': 'DENIED_LOOPBACK_MALFORMED'})
        route.assert_not_called()

    def test_invalid_or_unknown_pack_refuses_before_effects_and_resets(self):
        route = Mock(side_effect=AssertionError('effect'))
        for language, code in (('../spanish', 'DENIED_LANGUAGE_PACK_INVALID'),
                               ('kaizen_nonexistent_language', 'DENIED_LANGUAGE_PACK_UNKNOWN')):
            self.assertEqual(presentation.present_control(request(language), route)['code'], code)
            self.assertEqual(catalogue.active_language(), 'english')
        route.assert_not_called()

    def test_contexts_remain_independent_and_reset_after_refusal(self):
        saved = []
        def route(_):
            saved.append(copy_context())
            return {'status': 'DENIED', 'message': catalogue.word(KEY)}
        spanish = presentation.present_control(request(), route)
        english = presentation.present_control(request('english'), route)
        self.assertNotEqual(spanish['message'], english['message'])
        self.assertEqual(saved[0].run(catalogue.active_language), 'spanish')
        self.assertEqual(saved[1].run(catalogue.active_language), 'english')
        self.assertEqual(catalogue.active_language(), 'english')

    def test_inherited_worker_context_ignores_request_language_and_human_marker(self):
        owner, worker = object(), object()
        saved = []
        message = text(KEY)
        denied = attach_denial(KaizenDenied('DENIED_TEST', {'required_action': message.canonical}), required_action=message)
        def worker_check():
            self.assertEqual(catalogue.active_language(), 'english')
            self.assertEqual(catalogue.word(KEY), message.canonical)
            self.assertEqual(presentation.denial_payload(denied), denied.payload())
            with catalogue.using_language('spanish'):
                self.assertEqual(catalogue.active_language(), 'spanish')
                self.assertNotEqual(catalogue.word(KEY), message.canonical)
            self.assertEqual(catalogue.active_language(), 'english')
        def route(_):
            self.assertEqual(catalogue.active_language(), 'spanish')
            inherited = copy_context()
            saved.append(inherited)
            with patch.object(catalogue, 'current_thread', return_value=worker), \
                    patch.object(presentation, 'current_thread', return_value=worker):
                inherited.run(worker_check)
                Context().run(worker_check)
            self.assertEqual(catalogue.active_language(), 'spanish')
            return presentation.denial_payload(denied)
        with patch.object(catalogue, 'current_thread', return_value=owner), \
                patch.object(presentation, 'current_thread', return_value=owner):
            result = presentation.present_control(request(), route)
        self.assertIn('aprobación', result['required_action'])
        with patch.object(catalogue, 'current_thread', return_value=worker), \
                patch.object(presentation, 'current_thread', return_value=worker):
            saved[0].run(worker_check)
        self.assertEqual(catalogue.active_language(), 'english')

    def test_ordinary_language_scopes_keep_existing_copied_context_behavior(self):
        with catalogue.using_language('spanish'):
            copied = copy_context()
        with patch.object(catalogue, 'current_thread', return_value=object()):
            self.assertEqual(copied.run(catalogue.active_language), 'spanish')

    def test_client_optional_envelope_keeps_default_bytes_and_uses_one_old_peer_answer(self):
        root = Path(__file__).resolve().parents[2]
        authority = Mock()
        authority.read.return_value.data = b'TOKEN\n'
        answer = {'status': 'OK', 'message': 'Old peer canonical response'}
        with patch.object(supervisor, 'WorkspacePathAuthority', return_value=authority), \
                patch.object(supervisor.loopback, 'send_request', return_value=answer) as send:
            for language in (None, 'spanish'):
                self.assertIs(supervisor.send_control(op='steer', args={'instruction': '{ñ}'},
                              repo_root=root, timeout=12, presentation_language=language), answer)
                expected = {'op': 'steer', 'token': 'TOKEN', 'args': {'instruction': '{ñ}'}, 'epoch': 0}
                if language:
                    expected['presentation'] = {'language_pack': language}
                self.assertEqual(send.call_args.args[2], expected)
                self.assertEqual(send.call_args.kwargs, {'timeout': 12})
            self.assertEqual(send.call_count, 2)
        self.assertEqual(authority.close.call_count, 2)

    def test_cli_human_requests_opt_in_but_json_requests_and_run_do_not(self):
        fake = SimpleNamespace(query_status=Mock(return_value={'status': 'OK'}),
                               send_control=Mock(return_value={'status': 'OK'}), run_daemon=Mock(return_value={'status': 'OK'}))
        with patch.dict(sys.modules, {'kaizen_components.orchestration.supervisor': fake}), \
                catalogue.using_language('spanish'), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(daemon_cli.daemon_main(['orientar', '--sesión', 'S', '--instrucción', '{ñ}']), 0)
            fake.send_control.assert_called_once_with(op='steer', args={'session_id': 'S', 'instruction': '{ñ}'}, presentation_language='spanish')
            fake.send_control.reset_mock()
            self.assertEqual(daemon_cli.daemon_main(['steer', '--session', 'S', '--instruction', '{ñ}', '--output_json']), 0)
            fake.send_control.assert_called_once_with(op='steer', args={'session_id': 'S', 'instruction': '{ñ}'})
            self.assertEqual(daemon_cli.daemon_main(['estado']), 0)
            fake.query_status.assert_called_once_with(presentation_language='spanish')
            self.assertEqual(daemon_cli.daemon_main(['run', '--exit-after-boot', '--output_json']), 0)
            self.assertNotIn('presentation_language', fake.run_daemon.call_args.kwargs)

    def test_auth_malformed_json_and_frame_limit_precede_presentation(self):
        server = object.__new__(loopback.LoopbackServer)
        server.token = 'TOKEN'
        server.handler = Mock(side_effect=lambda envelope: presentation.present_control(envelope, lambda _: {'status': 'OK'}))
        for line, code in ((b'{broken', 'DENIED_LOOPBACK_MALFORMED'),
                           (json.dumps(dict(request(), token='WRONG')).encode(), 'DENIED_LOOPBACK_AUTH')):
            self.assertEqual(server._dispatch(line)['code'], code)
        server.handler.assert_not_called()
        self.assertEqual(server._dispatch(json.dumps(request()).encode()), {'status': 'OK'})
        server.handler.assert_called_once()
        oversized = loopback._encode_response({'message': 'x' * loopback.MAX_LINE_BYTES})
        self.assertEqual(json.loads(oversized)['code'], 'PAYLOAD_TOO_LARGE')

    def test_keepalive_bypasses_presentation_and_counted_dispatch_resets(self):
        subject = boot_control.SupervisorBootControlPart()
        subject._handle_engine_keepalive = Mock(return_value={'status': 'OK', 'kept': True})
        subject._control_in_flight = 0
        subject._control_in_flight_guard = Mock(return_value=MagicMock())
        subject._route_control = Mock(return_value={'status': 'OK'})
        envelope = request(operation='engine/keepalive')
        envelope['presentation'] = None
        with patch.object(presentation, 'present_control', wraps=presentation.present_control) as wrapper:
            self.assertEqual(subject._handle_control(envelope), {'status': 'OK', 'kept': True})
            wrapper.assert_not_called()
            self.assertEqual(subject._handle_control(request()), {'status': 'OK'})
            wrapper.assert_called_once()
        self.assertEqual(subject._control_in_flight, 0)
        subject._route_control.side_effect = RuntimeError('opaque')
        with self.assertRaises(RuntimeError):
            subject._handle_control(request(None))
        self.assertEqual(subject._control_in_flight, 0)


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.orchestration.control_presentation',
                 'kaizen_components.orchestration.supervisor', 'kaizen_components.orchestration.daemon_cli',
                 'kaizen_components.savmi.catalogue'],
}
