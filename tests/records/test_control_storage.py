"""Public control projection preserves source denials and captured durable operation inputs."""
from copy import deepcopy
import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.orchestration import control_presentation as presentation, loopback
from kaizen_components.orchestration.supervision import approvals, dispatch, fleet_control, session_start
from kaizen_components.savmi import catalogue
from kaizen_components.session_record_store import records_and_timeline as records
from kaizen_components.session_record_store import session_lifecycle as lifecycle
from kaizen_components.fleet import dispatch_remote

OPAQUE = 'Owner/provider {ñ} --flag'
LANGUAGES = (None, 'english', 'spanish')


class ControlStorageChecks(TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def response(self, language, operation, call):
        envelope = {'op': operation, 'args': {}}
        if language is not None:
            envelope['presentation'] = {'language_pack': language}
        route = Mock(side_effect=lambda _: call())
        response = presentation.present_control(envelope, route)
        route.assert_called_once()
        return json.loads(loopback._encode_response(response))

    def compare(self, payloads):
        self.assertEqual(payloads[0], payloads[1])
        self.assertNotEqual(payloads[1]['required_action'], payloads[2]['required_action'])
        machine = lambda value: {key: item for key, item in value.items() if key != 'required_action'}
        self.assertEqual(machine(payloads[0]), machine(payloads[2]))

    def test_steer_preserves_source_instruction_hash_inputs_and_translates_exact_missing_session(self):
        subject = fleet_control.SupervisorFleetControlPart()
        observed, payloads = [], []
        for language in LANGUAGES:
            conn = Mock()
            with patch.object(records, 'validate_record') as validate, patch.object(records, 'assert_redacted'), \
                    patch.object(records, 'new_id', return_value='ID'), patch.object(records, 'now', return_value='TIME'), \
                    patch.object(records, '_session_fence', return_value=None), patch.object(records, '_fetch_session', return_value=None), \
                    patch.object(records, 'write_tx', side_effect=lambda op, **kw: op(conn, 1)):
                payloads.append(self.response(language, 'steer', lambda: subject._handle_steer(
                    {'session_id': 'S', 'instruction': OPAQUE})))
            observed.append(validate.call_args)
            conn.execute.assert_not_called()
            self.assertEqual(observed[-1].args[1]['instruction'], OPAQUE)
            self.assertEqual(observed[-1].args[1]['summary'], 'steer: ' + OPAQUE)
        self.compare(payloads)
        self.assertEqual(observed[0], observed[1])
        self.assertEqual(observed[0], observed[2])
        with catalogue.using_language('spanish'):
            for key in ('daemon.root.daemon', 'daemon.command.session', 'daemon.session.start'):
                self.assertIn(catalogue.word(key), payloads[2]['required_action'])

    def test_attach_preserves_epoch_fence_and_read_parameters(self):
        subject = dispatch.SupervisorDispatchPart()
        subject._my_node_id = Mock(return_value='new-node')
        observed, payloads = [], []
        for language in LANGUAGES:
            conn = Mock()
            conn.execute.return_value.fetchone.return_value = None
            with patch.object(records, 'write_tx', side_effect=lambda op, **kw: op(conn, 1)) as write:
                payloads.append(self.response(language, 'attach', lambda: subject._handle_attach(
                    {'session_id': OPAQUE, 'expected_owning_node': 'old-node', 'expected_node_epoch': 7})))
            observed.append((write.call_args.kwargs, conn.execute.call_args_list))
            self.assertEqual(write.call_args.kwargs['session_fence'], (OPAQUE, 'old-node', 7))
            self.assertEqual(conn.execute.call_count, 1)
        self.compare(payloads)
        self.assertEqual(observed[0], observed[1])
        self.assertEqual(observed[0], observed[2])

    def approval_subject(self):
        subject = approvals.SupervisorApprovalsPart()
        subject._approval_broker = SimpleNamespace(get=Mock(return_value=None))
        subject._approval_scope_denial = Mock(return_value=None)
        subject._approval_session_fence = Mock(return_value=None)
        subject._release_driven_waiter = Mock(side_effect=AssertionError('no waiter release on denial'))
        return subject

    def test_approval_missing_decided_and_landing_refusals_preserve_records(self):
        for rows in ([None], [('S', 'C', 'tool_approval', 'approved', OPAQUE)],
                     [('S', 'C', 'tool_approval', 'open', OPAQUE), ('open', 'OTHER-HASH')]):
            observed, payloads = [], []
            for language in LANGUAGES:
                subject = self.approval_subject()
                conn = Mock()
                conn.execute.return_value.fetchone.side_effect = deepcopy(rows)
                with patch.object(records, 'write_tx', side_effect=lambda op, **kw: op(conn, 1)), \
                        patch.object(lifecycle, 'validate_record'), patch.object(lifecycle, 'assert_redacted'), \
                        patch.object(lifecycle, 'now', return_value='TIME'):
                    payloads.append(self.response(language, 'approve', lambda: subject._handle_approve(
                        {'approval_id': 'A', 'decision': 'approve'})))
                observed.append(conn.execute.call_args_list)
                subject._release_driven_waiter.assert_not_called()
            self.compare(payloads)
            self.assertEqual(observed[0], observed[1])
            self.assertEqual(observed[0], observed[2])
            if len(rows) == 2:
                self.assertIn(OPAQUE, observed[0][1].args[1])

    def start_subject(self):
        subject = session_start.SupervisorSessionStartPart()
        for name in ('_validate_client_request_id', '_validate_session_workspace_root', '_gate_driven_engine',
                     '_validate_driven_args', '_validate_artifact_refs'):
            setattr(subject, name, Mock(return_value=None))
        subject._resolve_provider_target = Mock(return_value=(None, None))
        subject._normalize_session_start_target_args = Mock(side_effect=lambda args, *unused: (args, None))
        subject._safe_session_title = Mock(return_value=(None, None))
        subject._engine_feature = Mock(return_value=False)
        subject._stage_start = Mock(return_value=0)
        subject._stage_finish = Mock()
        subject.log = Mock()
        subject._prepare_session_start_profile = Mock(return_value=({
            'profile': {}, 'effective_model': OPAQUE, 'reasoning_effort': None, 'permission_mode': 'plan',
            'auth_mode': 'none', 'local_backend_flags': {}, 'local_provider': None, 'image_attachments_enabled': False,
        }, None))
        subject._prepare_session_start_workspace = Mock(return_value=({
            'snapshot': object(), 'profile_hash': 'HASH', 'writer_claim': None, 'deferred_lineage_claim': False,
            'writer_claim_binding': object(), 'materialized': object(),
        }, None))
        subject._session_start_profile_views = Mock(return_value=(OPAQUE, None, {}, {}))
        subject._prepare_session_start_continuation = Mock(return_value=({'adapter_prompt': None, 'resume_metadata': None}, None))
        return subject

    def test_start_profile_and_harness_denials_keep_claim_hash_and_record_inputs(self):
        for rows in ([None], [(1,), None]):
            observed, payloads = [], []
            for language in LANGUAGES:
                args = SimpleNamespace(payload_json='{}', payload_json_file=None, controller='kaizen_controlled',
                    mode='orchestrate', auth_mode='none', title=None, summary=OPAQUE, task_id=None)
                conn = Mock()
                conn.execute.return_value.fetchone.side_effect = deepcopy(rows)
                with self.assertRaises(KaizenDenied) as caught:
                    lifecycle.session_start_conn(conn, args, _trusted_internal=True)
                denied = caught.exception
                canonical = deepcopy(denied.fields)
                subject = self.start_subject()
                request_args = {'engine': 'local_llm', 'prompt': OPAQUE}
                with patch.object(session_start.session_receipts, 'canonical_request_sha256', return_value='DIGEST') as digest, \
                        patch.object(session_start.session_receipts, 'claim', side_effect=denied) as claim:
                    payloads.append(self.response(language, 'session/start', lambda: subject._handle_session_start_admitted(request_args, None)))
                claim_fields = {key: value for key, value in claim.call_args.kwargs.items() if key != 'effect'}
                observed.append((digest.call_args, claim_fields, conn.execute.call_args_list))
                self.assertEqual(denied.fields, canonical)
                self.assertEqual(args.summary, OPAQUE)
                self.assertEqual(request_args, {'engine': 'local_llm', 'prompt': OPAQUE})
                self.assertTrue(all(item.args[0].startswith('SELECT') for item in conn.execute.call_args_list))
            self.compare(payloads)
            self.assertEqual(observed[0], observed[1])
            self.assertEqual(observed[0], observed[2])

    def test_unleased_orchestrate_projects_real_producer_before_json_without_effects(self):
        subject = dispatch.SupervisorDispatchPart()
        subject._fleet = Mock(node_id='NODE')
        subject._poll_dispatches = Mock(side_effect=AssertionError('no poll without lease'))
        payloads = []
        with patch.object(dispatch_remote, 'current_leases', return_value={}):
            for language in LANGUAGES:
                payloads.append(self.response(language, 'orchestrate', lambda: subject._handle_orchestrate(
                    {'scope': OPAQUE, 'task': OPAQUE})))
        self.assertEqual(payloads[0]['code'], 'DENIED_DISPATCH_UNLEASED')
        self.assertEqual(payloads[0]['required_action'], 'hold the granted lease on scope_key before dispatching')
        self.compare(payloads)
        self.assertEqual(payloads[2]['scope_key'], OPAQUE)
        self.assertEqual(payloads[2]['required_action'], 'mantenga la concesión otorgada sobre scope_key antes de enviar')
        subject._fleet.append_coord_event.assert_not_called()
        subject._poll_dispatches.assert_not_called()

    def test_eager_fresh_denial_changes_without_changing_request_or_canonical_private_route(self):
        subject = dispatch.SupervisorDispatchPart()
        subject._fleet = None
        args = {'task': OPAQUE, 'scope': OPAQUE}
        original = deepcopy(args)
        payloads = [self.response(language, 'orchestrate', lambda: subject._handle_orchestrate(args)) for language in LANGUAGES]
        self.compare(payloads)
        self.assertEqual(args, original)
        canonical = subject._handle_orchestrate(args)
        private = presentation.present_control({'op': 'fleet/dispatch', 'presentation': {'language_pack': 'spanish'}},
                                                lambda _: subject._handle_orchestrate(args))
        self.assertEqual(private, canonical)


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.orchestration.control_presentation',
                 'kaizen_components.orchestration.supervision.fleet_control',
                 'kaizen_components.orchestration.supervision.dispatch',
                 'kaizen_components.orchestration.supervision.approvals',
                 'kaizen_components.orchestration.supervision.session_start'],
}
