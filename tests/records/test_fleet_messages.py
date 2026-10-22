"""Local fleet recovery checks use fake stores and observations without fleet state or services."""
from contextlib import redirect_stderr
import io
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.fleet import dispatch_remote, holder, mirror, reconcile, records, store
from kaizen_components.fleet.coordination_store import events_and_nodes as events
from kaizen_components.message_display import render_error
from kaizen_components.savmi import catalogue, runner


class FleetMessageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def _denied(self, operation):
        with self.assertRaises(KaizenDenied) as caught:
            operation()
        return caught.exception

    def _bilingual(self, operation, english, spanish, field='required_action'):
        with catalogue.using_language('english'):
            first = self._denied(operation)
        with catalogue.using_language('spanish'):
            second = self._denied(operation)
        self.assertEqual(first.fields[field], english)
        self.assertIn(spanish, second.fields[field])
        self.assertEqual(first.code, second.code)
        self.assertEqual(first.exit_code, second.exit_code)
        return second

    def test_mode_refusal_precedes_identity_and_store_effects(self):
        with patch.object(records, 'dist_mode', return_value='off'), \
                patch.object(store.identity, 'node_id') as identity, patch.object(store, 'open_store_breakglass') as opened:
            denied = self._bilingual(lambda: records.node_register({'role': 'worker'}),
                'Fleet verbs are off on this machine. Set KAIZEN_DIST_MODE to observe or active only when the owner asks for a fleet.', 'solo cuando el propietario pida una flota')
        self.assertEqual(denied.fields['dist_mode'], 'off')
        identity.assert_not_called()
        opened.assert_not_called()

    def test_payload_recovery_names_active_commands_flags_fields_and_choices(self):
        with patch.object(records, 'dist_mode', return_value='active'), patch.object(records, 'validate_record') as validate:
            for operation, verb, field, domain, choices in [
                (lambda: records.node_register({}), 'register', 'role', 'node_role', ('coordinator', 'worker', 'hub', 'model-server')),
                (lambda: records.reconcile({'action': 'invalid {ñ}'}), 'reconcile', 'action', 'fleet_action', ('reconcile', 'sweep', 'status')),
            ]:
                for language in ('english', 'spanish'):
                    with catalogue.using_language(language):
                        denied = self._denied(operation)
                        action = denied.fields['required_action']
                        command = ' '.join(catalogue.word(key) for key in ('family.manage', 'area.fleet', 'verb.' + verb))
                        self.assertIn(command, action)
                        self.assertIn(catalogue.word('flag.input_json'), action)
                        self.assertIn(catalogue.word('field.' + field), action)
                        self.assertIn('|'.join(catalogue.word('choice.' + domain + '.' + choice) for choice in choices), action)
            validate.assert_not_called()

    def test_integer_recovery_localizes_known_field_without_changing_payload_identity(self):
        for field in ('stale_after_s', 'skew_margin_s'):
            with catalogue.using_language('spanish'):
                denied = self._denied(lambda: records._integer('not-an-integer', field))
                self.assertEqual(denied.fields['required_action'], catalogue.word('field.' + field) + ' debe ser un número entero')
            self.assertEqual(denied.fields['field'], field)
        self.assertEqual(records._integer(None, 'opaque'), None)
        self.assertEqual(records._integer('12', 'opaque'), 12)

    def test_store_guards_localize_before_opening_or_claiming(self):
        with patch.object(store, 'daemon_is_live', return_value=True), patch.object(holder, 'acquire_store_lock') as lock:
            denied = self._bilingual(store.open_store_breakglass,
                'route the op through the daemon loopback; do not open a second fleet.db handle', 'no abra una segunda conexión')
            self.assertIn('daemon supervisor activo', denied.fields['reason'])
            lock.assert_not_called()
        with patch.object(Path, 'is_file', return_value=False), patch.object(store, 'FleetStore') as opened:
            self._bilingual(store.open_store_readonly,
                'No fleet exists on this machine. Start one only when the owner asks for a fleet.', 'Inicie una solo cuando el propietario pida una flota')
            opened.assert_not_called()
        with patch.object(Path, 'is_file', return_value=True), patch.object(Path, 'exists', return_value=True), \
                patch.object(store, 'FleetStore') as opened:
            denied = self._bilingual(store.open_store_readonly,
                'run an explicit fleet recovery/start operation before existing-only reads', 'antes de leer datos existentes')
            self.assertEqual(len(denied.fields['sidecars']), 3)
            opened.assert_not_called()

    def test_missing_loopback_holder_or_token_never_sends(self):
        from kaizen_components.orchestration import loopback

        with patch.object(holder, 'live_holder', return_value=None), patch.object(loopback, 'send_request') as send:
            self._bilingual(lambda: records._loopback_send('fleet/digest', {}),
                'the fleet holder exited between the liveness check and the send; retry the op', 'reintente la operación')
            send.assert_not_called()
        with patch.object(holder, 'live_holder', return_value={'runtime_dir': 'opaque', 'data_root': 'opaque'}), \
                patch.object(Path, 'is_file', return_value=False), patch.object(loopback, 'send_request') as send:
            self._bilingual(lambda: records._loopback_send('fleet/digest', {}),
                'the daemon is live but no control token is present; restart the daemon', 'reinicie el daemon')
            send.assert_not_called()

    def test_failed_fake_lock_closes_authority_and_preserves_cause(self):
        authority = Mock()
        failure = OSError('opaque {ñ}')
        authority.acquire_process_lock.side_effect = failure
        with patch.object(holder, 'WorkspacePathAuthority', return_value=authority):
            denied = self._bilingual(holder.acquire_store_lock,
                'route fleet operations through the holder; retry after it releases fleet.db', 'libere fleet.db')
        self.assertIs(denied.__cause__, failure)
        self.assertEqual(authority.close.call_count, 2)

    def test_existing_only_identity_and_schema_guards_never_open_or_repair(self):
        with patch.object(events.identity, 'read_node_identity', return_value=None), \
                patch.object(events.FleetStoreEventsAndNodes, '_connect') as connect:
            self._bilingual(lambda: events.FleetStoreEventsAndNodes(readonly=True),
                'run an explicit fleet write/start operation to establish node identity', 'identidad del nodo')
            connect.assert_not_called()
        with patch.object(events.identity, 'read_node_identity', return_value={'node_id': 'opaque'}), \
                patch.object(events.FleetStoreEventsAndNodes, '_connect') as connect:
            self._bilingual(lambda: events.FleetStoreEventsAndNodes(readonly=True),
                'run an explicit fleet write/start operation to establish project identity', 'identidad del proyecto')
            connect.assert_not_called()
        selected = object.__new__(events.FleetStoreEventsAndNodes)
        selected._read_all = Mock(return_value=[])
        denied = self._bilingual(selected._validate_read_schema,
            'No fleet exists on this machine. Start one only when the owner asks for a fleet.', 'Inicie una solo cuando el propietario pida una flota')
        self.assertIn('coord_events', denied.fields['missing_objects'])

    def test_connection_failure_preserves_upstream_reason_and_retry_count(self):
        selected = object.__new__(events.FleetStoreEventsAndNodes)
        selected._readonly, selected.db_path = True, 'opaque {ñ}'
        failure = OSError('external exact {ñ}')
        with patch.object(events, 'ATTEMPTS', 1), \
                patch.object(events.fleet_sync, 'open_readonly_connection', side_effect=failure), \
                patch.object(events.time, 'sleep') as sleep:
            denied = self._bilingual(selected._connect,
                'standby or retry later; fleet.db is disposable (re-bootstrap from hub)', 'reconstruir desde el concentrador')
        self.assertEqual(denied.fields['reason'], str(failure))
        self.assertEqual(denied.fields['attempts'], 1)
        self.assertIs(denied.__cause__, failure)
        sleep.assert_not_called()

    def test_transport_refusal_and_injected_fetch_preserve_private_argv(self):
        denied = self._bilingual(lambda: mirror.assert_remote_transport_safe('ftp://opaque {ñ}', tailnet_probe=False),
            'use a local path, ssh remote, or a tailnet http(s) remote', 'un remoto SSH')
        self.assertEqual(denied.fields['remote'], 'ftp://opaque {ñ}')
        git = Mock(return_value=SimpleNamespace(returncode=1, stdout='opaque'))
        self._bilingual(lambda: mirror.fetch_with_fallback(git, 'ssh://hub/path', ['ssh://peer/path'], tailnet_probe=False),
            'verify the hub is reachable over the tailnet, or add a live peer remote', 'concentrador sea accesible')
        self.assertEqual([call.args for call in git.call_args_list],
                         [('fetch', 'ssh://hub/path'), ('fetch', 'ssh://peer/path')] * 2)

    def test_overlap_keeps_fork_and_event_identity_without_adoption(self):
        fake = Mock(node_id='node')
        event = {'id': 'event {ñ}'}
        with patch.object(reconcile, '_adopted_scopes', return_value=set()), \
                patch.object(reconcile, '_my_iso_scopes', return_value=['scope {ñ}']), \
                patch.object(reconcile, '_detect_overlap', return_value={'scope_key': 'scope {ñ}', 'other_node': 'peer', 'kind': 'lease_held'}), \
                patch.object(reconcile, '_open_iso_conflicts', return_value={}), \
                patch.object(mirror, 'record_fork_decision', return_value=event) as record, \
                patch.object(reconcile.coordination, 'request_lease') as request:
            with catalogue.using_language('spanish'):
                denied = self._denied(lambda: reconcile.reconcile(fake, None))
        self.assertEqual(denied.fields['scopes'], ['scope {ñ}'])
        self.assertEqual(denied.fields['conflict_event_ids'], ['event {ñ}'])
        self.assertIn('/'.join(mirror.FORK_OPTIONS), denied.fields['required_action'])
        self.assertIn(mirror.FORK_RECOMMENDATION, denied.fields['required_action'])
        self.assertIn('NO se fusionó el árbol', denied.fields['required_action'])
        record.assert_called_once_with(fake, 'scope {ñ}', detail={'iso': True, 'other_node': 'peer', 'overlap_kind': 'lease_held'})
        request.assert_not_called()

    def test_sweep_dispatch_guards_preserve_states_and_do_not_append(self):
        fake = Mock()
        with patch.object(dispatch_remote, '_dispatch_row', return_value=None):
            self._bilingual(lambda: dispatch_remote.cancel_dispatch(fake, 'dispatch {ñ}'),
                'request the dispatch first (no remote_dispatches row)', 'solicite primero el envío')
        with patch.object(dispatch_remote, '_require_row', return_value=('row',)), \
                patch.object(dispatch_remote, '_state_of', return_value='completed'):
            denied = self._bilingual(lambda: dispatch_remote.cancel_dispatch(fake, 'dispatch {ñ}'),
                'a terminal dispatch (completed/failed/canceled) cannot be canceled', 'estado terminal')
            self.assertEqual(denied.fields['current_state'], 'completed')
        with patch.object(dispatch_remote, '_state_of', return_value='completed'):
            denied = self._bilingual(lambda: dispatch_remote._advance(fake, 'dispatch {ñ}', (), 'canceled', summary='retained'),
                "a dispatch in state 'completed' cannot transition to 'canceled'", "estado 'completed' no puede pasar a 'canceled'")
            self.assertEqual(denied.fields['attempted'], 'canceled')
        fake.append_coord_event.assert_not_called()
        fake._write.assert_not_called()

    def _event_failure(self, ignored):
        fake = object.__new__(events.FleetStoreEventsAndNodes)
        fake._node = {'node_id': 'node'}
        conn = Mock()

        def execute(sql, args=()):
            if sql.startswith('SELECT MAX'):
                return SimpleNamespace(fetchone=lambda: (None,))
            if sql == 'SELECT changes()':
                return SimpleNamespace(fetchone=lambda: (0,))
            return SimpleNamespace(fetchone=lambda: None)

        conn.execute.side_effect = execute
        fake._write = lambda operation: operation(conn)
        with patch.object(events, '_now', return_value='2026-10-02T00:00:00Z' if ignored else 'bad'), \
                patch.object(events, 'validate_record'), patch.object(events, 'assert_redacted'), \
                patch.object(events.identity, 'coord_id', return_value='event'), self.assertRaises(AssertionError) as caught:
            fake.append_coord_event('node', 'registered', summary='retained exact {ñ}')
        return caught.exception

    def test_event_integrity_errors_keep_canonical_args_and_actual_public_json(self):
        for ignored, expected, fragment in [
            (False, 'coord event created_at must be a valid ISO datetime', 'fecha y hora ISO válida'),
            (True, 'ignored coord event has no persisted row', 'no tiene una fila persistida'),
        ]:
            error = self._event_failure(ignored)
            self.assertEqual(error.args, (expected,))
            with catalogue.using_language('spanish'):
                self.assertIn(fragment, render_error(error))
            for structured in (False, True):
                stream = io.StringIO()
                with catalogue.using_language('spanish'), redirect_stderr(stream), \
                        patch.object(runner, '_resolve_service', return_value=Mock(side_effect=error)):
                    args = ['manage', 'fleet', 'search'] + (['--output_json'] if structured else [])
                    self.assertEqual(runner.savmi_main(args), 1)
                if structured:
                    self.assertEqual(json.loads(stream.getvalue())['message'], expected)
                else:
                    self.assertIn(fragment, stream.getvalue())

    def test_routed_denial_closes_the_fake_store_without_changing_event_inputs(self):
        fake = Mock()
        denied = KaizenDenied('DENIED_FIXTURE', {'required_action': 'operator {ñ}'}, 2)
        operation = Mock(side_effect=denied)
        with patch.object(store, 'daemon_is_live', return_value=False), \
                patch.object(store, 'open_store_breakglass', return_value=fake):
            self.assertIs(self._denied(lambda: records._route('opaque/op', {'run': operation})), denied)
        operation.assert_called_once_with(fake)
        fake.close.assert_called_once_with()


    def test_dispatch_lease_refusal_carries_owned_recovery_before_any_store_effect(self):
        fake = Mock(node_id='origin {ñ}')
        with (patch.object(dispatch_remote, 'current_leases', return_value={}),
              patch.object(dispatch_remote.identity, 'coord_id') as mint):
            denied = self._denied(lambda: dispatch_remote.request_dispatch(
                fake, target_node='target {ñ}', task='opaque task', scope_key='scope {ñ}'))
        canonical = 'hold the granted lease on scope_key before dispatching'
        self.assertEqual(denied.fields['required_action'], canonical)
        self.assertEqual(denied.fields['scope_key'], 'scope {ñ}')
        self.assertEqual(denied.fields['origin_node'], 'origin {ñ}')
        self.assertEqual(denied.code, 'DENIED_DISPATCH_UNLEASED')
        self.assertEqual(denied.exit_code, 2)
        before = json.dumps(denied.payload(), sort_keys=True)
        with catalogue.using_language('english'):
            self.assertEqual(render_denial(denied)['required_action'], canonical)
        with catalogue.using_language('spanish'):
            self.assertEqual(render_denial(denied)['required_action'],
                             'mantenga la concesión otorgada sobre scope_key antes de enviar')
            opaque = KaizenDenied(denied.code, dict(denied.fields), 2)
            self.assertEqual(render_denial(opaque)['required_action'], canonical)
        self.assertEqual(json.dumps(denied.payload(), sort_keys=True), before)
        mint.assert_not_called()
        fake.append_coord_event.assert_not_called()
        fake._write.assert_not_called()


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.fleet.records', 'kaizen_components.fleet.store',
                 'kaizen_components.fleet.holder', 'kaizen_components.fleet.coordination_store.events_and_nodes',
                 'kaizen_components.fleet.mirror', 'kaizen_components.fleet.reconcile',
                 'kaizen_components.fleet.dispatch_remote'],
}
