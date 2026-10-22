"""Fresh lifecycle refusals own their display while stored and wire values stay canonical."""
import copy
import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.savmi import catalogue
from kaizen_components.session_record_store import records_and_timeline as records
from kaizen_components.session_record_store import session_lifecycle as lifecycle


class SessionLifecycleLanguageChecks(TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def denied(self, operation, *args, **kwargs):
        with self.assertRaises(KaizenDenied) as caught:
            operation(*args, **kwargs)
        return caught.exception

    def translated(self, denied, canonical, spanish):
        original = copy.deepcopy(denied.fields)
        self.assertEqual(denied.fields['required_action'], canonical)
        with catalogue.using_language('english'):
            self.assertEqual(render_denial(denied), denied.payload())
        with catalogue.using_language('spanish'):
            self.assertIn(spanish, render_denial(denied)['required_action'])
        self.assertEqual(denied.fields, original)
        self.assertEqual(json.loads(json.dumps(denied.payload())), {'status': 'DENIED', 'code': denied.code, **original})
        self.assertEqual(denied.args, (denied.code,))

    def test_steer_unknown_session_retains_instruction_and_uses_daemon_selectors(self):
        args = SimpleNamespace(session_id='session {ñ}', body='Owner instruction {ñ}', summary='Owner summary',
                               payload_json=None, payload_json_file=None)
        conn = Mock()
        with patch.object(records, 'validate_record'), patch.object(records, 'assert_redacted'), \
                patch.object(records, 'new_id', return_value='opaque id'), patch.object(records, 'now', return_value='opaque time'), \
                patch.object(records, '_session_fence', return_value=None), patch.object(records, '_fetch_session', return_value=None), \
                patch.object(records, 'write_tx', side_effect=lambda op, **kwargs: op(conn, 1)):
            error = self.denied(records.instruction_add, args)
        self.translated(error, 'open the session with `kaizen.py daemon session start` first', 'primero abre la sesión')
        with catalogue.using_language('spanish'):
            expected = 'kaizen.py ' + ' '.join(catalogue.word(key) for key in
                        ('daemon.root.daemon', 'daemon.command.session', 'daemon.session.start'))
            self.assertIn(expected, render_denial(error)['required_action'])
        self.assertEqual(args.body, 'Owner instruction {ñ}')
        self.assertEqual(error.fields['session_id'], 'session {ñ}')
        conn.execute.assert_not_called()

    def test_attach_unknown_session_preserves_epoch_and_selected_command(self):
        conn = Mock()
        conn.execute.return_value.fetchone.return_value = None
        with patch.object(records, 'write_tx', side_effect=lambda op, **kwargs: op(conn, 1)) as writer:
            error = self.denied(records.attach_session, 'session {ñ}', new_owning_node='new',
                                expected_owning_node='old', expected_node_epoch=3)
        self.translated(error, 'attach targets an existing session, so check the session id with '
                        '`manage kaizen_session check --by_session_id <session id>`', 'sesión existente')
        self.assertEqual(writer.call_args.kwargs['session_fence'], ('session {ñ}', 'old', 3))
        with catalogue.using_language('spanish'):
            rendered = render_denial(error)['required_action']
            for key in ('family.manage', 'area.kaizen_session', 'verb.check', 'flag.by_session_id'):
                self.assertIn(catalogue.word(key), rendered)
        self.assertEqual(conn.execute.call_count, 1)

    def test_missing_approval_and_decided_approval_never_rewrite_state(self):
        for row, canonical, spanish in (
                (None, 'check the approval id', 'identificador de aprobación'),
                (('session', 'correlation', 'tool_approval', 'approved', 'Owner summary {ñ}'),
                 'an approval is decided once, and current_state holds the decision that landed', 'una sola vez')):
            conn = Mock()
            conn.execute.return_value.fetchone.return_value = row
            error = self.denied(lifecycle.transition_approval_conn, conn, 'approval {ñ}', 'denied')
            self.translated(error, canonical, spanish)
            self.assertEqual(conn.execute.call_count, 1)
            self.assertEqual(error.fields['id'], 'approval {ñ}')
            if row:
                self.assertEqual(error.fields['current_state'], row[3])

    def test_approval_landing_guard_keeps_canonical_record_parameters(self):
        captures = []
        for language in ('english', 'spanish'):
            conn = Mock()
            conn.execute.return_value.fetchone.side_effect = [
                ('session', 'correlation', 'tool_approval', 'open', 'Owner summary {ñ}'),
                ('open', 'different hash')]
            with catalogue.using_language(language), patch.object(lifecycle, 'validate_record'), \
                    patch.object(lifecycle, 'assert_redacted'), patch.object(lifecycle, 'now', return_value='fixed time'):
                error = self.denied(lifecycle.transition_approval_conn, conn, 'approval', 'approved', decided_by='human')
            self.translated(error, 'an approval is decided once, and current_state holds the decision that landed', 'una sola vez')
            update = conn.execute.call_args_list[1]
            captures.append(update)
            self.assertIn('Owner summary {ñ}', update.args[1])
        self.assertEqual(captures[0], captures[1])

    def test_missing_profile_and_harness_keep_identity_and_no_inserts(self):
        args = SimpleNamespace(payload_json='{}', payload_json_file=None, controller='kaizen_controlled',
                               mode='orchestrate', auth_mode='none', title=None, summary='Owner summary {ñ}', task_id=None)
        cases = [([None], 'profile_id', 'default',
                  'pass the immutable id of an existing profile, or omit it to record the session under the built-in default profile',
                  'identificador inmutable'),
                 ([(1,), None], 'harness_id', 'kaizen',
                  'pass a registered harness id (see `kaizen.py manage harness search`), or omit it when the harness is unknown',
                  'harness registrado')]
        for rows, field, expected, original, spanish in cases:
            conn = Mock()
            conn.execute.return_value.fetchone.side_effect = rows
            error = self.denied(lifecycle.session_start_conn, conn, args, _trusted_internal=True)
            self.translated(error, original, spanish)
            self.assertEqual(error.fields[field], expected)
            self.assertTrue(all(call.args[0].startswith('SELECT') for call in conn.execute.call_args_list))
            self.assertEqual(args.summary, 'Owner summary {ñ}')
            if field == 'harness_id':
                with catalogue.using_language('spanish'):
                    command = 'kaizen.py ' + ' '.join(catalogue.word(key) for key in
                              ('family.manage', 'area.harness', 'verb.search'))
                    self.assertIn(command, render_denial(error)['required_action'])

    def test_changed_field_and_json_copy_are_canonical_until_transport_projection(self):
        conn = Mock()
        conn.execute.return_value.fetchone.return_value = None
        error = self.denied(lifecycle.transition_approval_conn, conn, 'approval', 'approved')
        canonical = error.payload()
        with catalogue.using_language('spanish'):
            self.assertNotEqual(render_denial(error)['required_action'], canonical['required_action'])
            self.assertEqual(json.loads(json.dumps(canonical)), canonical)
            error.fields['required_action'] = 'Owner replacement {ñ}'
            self.assertEqual(render_denial(error)['required_action'], 'Owner replacement {ñ}')


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.session_record_store.records_and_timeline',
                 'kaizen_components.session_record_store.session_lifecycle'],
}
