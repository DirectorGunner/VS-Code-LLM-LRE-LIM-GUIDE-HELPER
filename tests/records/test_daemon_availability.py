"""Fresh availability display preserves snapshot bytes, cache identity and provider gates."""
from contextlib import nullcontext
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components import capability_snapshots
from kaizen_components.orchestration import capability_display, control_presentation
from kaizen_components.orchestration.adapters import codex
from kaizen_components.orchestration.supervision import capability_refresh, capability_storage, provider_targets, session_profile
from kaizen_components.payload_display import capture_field, render_payload
from kaizen_components.savmi import catalogue

OPAQUE = 'opaque ñ {value} --help'
PENDING = 'Capability discovery is pending; run Refresh capabilities after the daemon connects.'


class Cache(capability_refresh.SupervisorCapabilityRefreshPart,
            capability_storage.SupervisorCapabilityStoragePart,
            provider_targets.SupervisorProviderTargetsPart):
    pass


class DaemonAvailability(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def installed(self, caps=None, modes=None, error=None):
        with patch.object(codex, 'schema_capabilities_from_installed', return_value=caps or {}, side_effect=error) as probe, \
                patch.object(codex, 'permission_modes_for_capabilities', return_value=['plan'] if modes is None else modes):
            result = codex.installed_capability('codex', runtime_dir='schema-placeholder')
        probe.assert_called_once_with('codex', runtime_dir='schema-placeholder')
        return result

    def gate(self, descriptor):
        subject = session_profile.SupervisorSessionProfilePart()
        subject._capability_for_engine = Mock(return_value=dict(descriptor))
        with patch.object(session_profile, '_registered_engines', return_value=['codex', 'claude', 'local_llm']):
            return subject._gate_driven_engine('codex')

    def languages(self, descriptor, canonical, spanish):
        encoded = json.dumps(descriptor, ensure_ascii=False, sort_keys=True)
        denial = self.gate(descriptor)
        self.assertEqual(denial['message'], canonical)
        for language, expected in [('spanish', spanish), ('english', canonical), ('spanish', spanish)]:
            with catalogue.using_language(language):
                self.assertEqual(render_payload(denial)['message'], expected)
            self.assertEqual(denial['message'], canonical)
            self.assertEqual(json.dumps(descriptor, ensure_ascii=False, sort_keys=True), encoded)
        self.assertEqual(descriptor['availability']['message'], canonical)
        self.assertFalse(descriptor['drivable'])
        return denial

    def test_schema_probe_failure_retains_exception_type_only(self):
        class ProbeError(Exception):
            def __str__(self):
                raise AssertionError('opaque exception details must remain suppressed')
        result = self.installed(error=ProbeError())
        self.languages(result, 'Codex schema probe failed (ProbeError)', 'Falló la comprobación del esquema de Codex (ProbeError)')
        self.assertEqual(result['availability']['code'], codex.DENIED_ENGINE_UNAVAILABLE)
        self.assertEqual(result['permission_modes'], [])
        self.assertEqual(result['warnings'], ['No authenticated turn was started.'])

    def test_missing_methods_keep_exact_protocol_names(self):
        methods = [OPAQUE, 'thread/start']
        result = self.installed({'missing_methods': methods})
        self.languages(result, 'Codex app-server is missing required methods: ' + ', '.join(methods),
                       'Al servidor de aplicaciones de Codex le faltan métodos obligatorios: ' + ', '.join(methods))
        self.assertEqual(result['availability']['state'], 'policy_gate_unavailable')
        self.assertEqual(result['warnings'], ['Upgrade Codex before enabling harness-driven sessions.'])

    def test_bounded_read_refusal_preserves_safeguards_and_warnings(self):
        result = self.installed(modes=[])
        self.languages(result, 'Installed Codex cannot boundary-gate outside-workspace reads; readOnly.access and workspaceWrite.readOnlyAccess are required',
                       'La versión instalada de Codex no puede limitar las lecturas fuera del espacio de trabajo; se requieren readOnly.access y workspaceWrite.readOnlyAccess')
        self.assertEqual(result['availability']['code'], codex.DENIED_POLICY_GATE_UNAVAILABLE)
        self.assertEqual(result['permission_modes'], [])
        self.assertEqual(result['warnings'], ['Upgrade to a Codex app-server build with bounded read access. Full remains unsupported.'])

    def test_schema_pass_is_still_not_drivable(self):
        result = self.installed(modes=['plan', 'agent'])
        self.languages(result, 'Schema safety passed; runtime model/config and sandbox readiness validate at start',
                       'La seguridad del esquema se verificó; el modelo, la configuración y la preparación del entorno aislado se validan al iniciar')
        self.assertEqual(result['availability']['code'], 'DENIED_ENGINE_DEGRADED')
        self.assertEqual(result['permission_modes'], ['plan', 'agent'])
        self.assertEqual(result['warnings'], ['Full is unavailable because it cannot preserve the invariant floor.'])

    def test_pending_descriptor_remains_nonpersistent_placeholder(self):
        result = Cache._vendor_pending_capability('codex')
        self.languages(result, PENDING, 'La detección de capacidades está pendiente; ejecute Actualizar capacidades después de que se conecte el servicio.')
        self.assertEqual(result['availability']['state'], 'discovering')
        subject = Cache()
        subject.workspace_root = Path('workspace-placeholder')
        subject.log = Mock()
        with patch.object(capability_snapshots, 'upsert_snapshot') as persist:
            subject._persist_capability_snapshots([result])
        persist.assert_not_called()

    def test_vendor_failure_preserves_provider_identity(self):
        result = Cache._vendor_failure_capability('codex')
        self.languages(result, 'Codex capability discovery failed; inspect the daemon stage log and retry Refresh capabilities.',
                       'Falló la detección de capacidades de Codex; revise el registro de etapas del servicio y vuelva a ejecutar Actualizar capacidades.')
        self.assertEqual((result['id'], result['label']), ('codex', 'Codex'))
        self.assertEqual(result['availability']['code'], 'DENIED_ENGINE_UNAVAILABLE')

    def test_shallow_and_deep_copies_keep_fresh_ownership(self):
        result = Cache._vendor_pending_capability('codex')
        for copy in (dict(result), deepcopy(result)):
            denial = self.gate(copy)
            with catalogue.using_language('spanish'):
                self.assertNotEqual(render_payload(denial)['message'], PENDING)
            self.assertEqual(denial['message'], PENDING)

    def test_public_projection_and_snapshot_storage_are_canonical(self):
        result = self.installed()
        public = Cache._public_capability_value(result)
        self.assertIs(type(public['availability']), dict)
        self.assertIsNone(capture_field(public['availability'], 'message').message)
        self.assertEqual(json.dumps(public), json.dumps(result))
        subject = Cache()
        subject.workspace_root, subject.log = Path('workspace-placeholder'), Mock()
        with patch.object(capability_snapshots, 'upsert_snapshot', return_value={'probed_at': 'stamp'}) as persist:
            subject._persist_capability_snapshots([result])
        stored = persist.call_args.args[2]
        self.assertEqual(stored, public)
        self.assertIs(type(stored['availability']), dict)
        self.assertEqual(result['probed_at'], 'stamp')
        subject.log.assert_not_called()

    def test_equal_final_merge_retains_served_identity_timestamp_and_no_diff(self):
        fresh = Cache._vendor_pending_capability('codex')
        previous = json.loads(json.dumps(fresh))
        previous['probed_at'], fresh['probed_at'] = 'old', 'new'
        before = json.dumps(previous)
        signature = Cache._capability_public_signature(previous)
        merged, changed = Cache._merge_capability_diff([previous], [fresh])
        self.assertIs(merged[0], previous)
        self.assertEqual(changed, set())
        self.assertEqual(json.dumps(previous), before)
        self.assertEqual(Cache._capability_public_signature(previous), signature)
        with catalogue.using_language('spanish'):
            self.assertNotEqual(render_payload(self.gate(previous))['message'], PENDING)

    def test_equal_incremental_publication_retains_identity_and_notification(self):
        fresh = Cache._vendor_pending_capability('codex')
        previous = json.loads(json.dumps(fresh))
        previous['probed_at'], fresh['probed_at'] = 'old', 'new'
        subject, results = Cache(), {}
        subject._capabilities_lock = nullcontext()
        subject._capability_engine_publish_seq = {}
        subject._materialize_capabilities = Mock(return_value=[fresh])
        subject._stop = SimpleNamespace(is_set=Mock(return_value=False))
        subject._capabilities = [previous]
        subject._stage_start, subject._stage_finish = Mock(return_value=0), Mock()
        before = json.dumps(previous)
        subject._publish_engine_capability('codex', fresh, results, 3)
        self.assertIs(subject._capabilities[0], previous)
        self.assertEqual(json.dumps(previous), before)
        self.assertIs(results['codex'], fresh)
        subject._stage_finish.assert_any_call('capability-refresh', 'diff', 0, 'CAPABILITY_DIFF_NONE')
        self.assertIsNotNone(capture_field(previous['availability'], 'message').message)

    def test_changed_probe_still_replaces_previous_and_reports_diff(self):
        previous = Cache._vendor_pending_capability('codex')
        fresh = Cache._vendor_failure_capability('codex')
        before = json.dumps(previous)
        merged, changed = Cache._merge_capability_diff([previous], [fresh])
        self.assertIs(merged[0], fresh)
        self.assertEqual(changed, {'codex'})
        self.assertEqual(json.dumps(previous), before)

    def test_legacy_edited_and_unowned_values_are_not_recognized_by_wording(self):
        fresh = Cache._vendor_pending_capability('codex')
        legacy = json.loads(json.dumps(fresh))
        edited = deepcopy(fresh)
        edited['availability']['message'] = OPAQUE
        for result in (legacy, edited):
            with catalogue.using_language('spanish'):
                denial = self.gate(result)
                self.assertEqual(render_payload(denial)['message'], result['availability']['message'])
        availability = fresh['availability']
        self.assertIs(capability_display.retain_display(fresh, legacy), fresh)
        self.assertIs(fresh['availability'], availability)
        before = json.dumps(edited)
        self.assertIs(capability_display.retain_display(edited, fresh), edited)
        self.assertEqual(json.dumps(edited), before)

    def test_metadata_transfer_preserves_additional_public_fields_and_skips_nonstrings(self):
        fresh = Cache._vendor_pending_capability('codex')
        previous = json.loads(json.dumps(fresh))
        previous['availability']['extra'] = OPAQUE
        self.assertIs(capability_display.retain_display(previous, fresh), previous)
        self.assertEqual(previous['availability']['extra'], OPAQUE)
        class OpaqueValue:
            def __str__(self):
                raise AssertionError('cache transfer must not format opaque values')
        opaque = OpaqueValue()
        for old, new in [({'availability': {'message': opaque}}, fresh),
                         (json.loads(json.dumps(fresh)), {'availability': {'message': opaque}})]:
            original = old['availability']
            self.assertIs(capability_display.retain_display(old, new), old)
            self.assertIs(old['availability'], original)

    def test_profile_gate_preserves_code_message_action_evaluation_order(self):
        calls = []
        class Code:
            def __str__(self):
                calls.append('code')
                return 'OPAQUE_CODE'
        class Value:
            def __bool__(self):
                calls.append('truth')
                return True
            def __str__(self):
                calls.append('message')
                return OPAQUE
        def word(key):
            calls.append(key)
            return key
        with patch.object(session_profile, 'word', side_effect=word):
            result = self.gate({'drivable': False, 'availability': {'code': Code(), 'message': Value()}})
        self.assertEqual(calls, ['code', 'truth', 'message', 'daemon.profile.engine_availability'])
        self.assertEqual(result['message'], OPAQUE)

    def test_empty_message_fallback_and_provider_gates_are_unchanged(self):
        class Empty:
            def __bool__(self):
                return False
            def __str__(self):
                raise AssertionError('false message must not be formatted')
        with catalogue.using_language('spanish'):
            result = self.gate({'drivable': False, 'availability': {'message': Empty()}})
            self.assertEqual(result['message'], session_profile.word('daemon.profile.engine_unsafe'))
        subject = session_profile.SupervisorSessionProfilePart()
        subject._capability_for_engine = Mock(side_effect=AssertionError('early gate must not read a descriptor'))
        with patch.object(session_profile, '_registered_engines', return_value=['codex', 'claude', 'local_llm']):
            self.assertIsNone(subject._gate_driven_engine('local_llm'))
            self.assertIsNone(subject._gate_driven_engine('codex', provider_target={'drivable': True}))
            self.assertEqual(subject._gate_driven_engine('claude')['code'], 'DENIED_PROVIDER_TARGET_REQUIRED')
        subject._capability_for_engine.assert_not_called()

    def test_human_control_projection_keeps_default_and_json_payload_canonical(self):
        denial = self.gate(Cache._vendor_pending_capability('codex'))
        canonical = json.dumps(denial)
        callback = Mock(return_value=denial)
        self.assertIs(control_presentation.present_control({'op': 'session/start'}, callback), denial)
        projected = control_presentation.present_control({'op': 'session/start', 'presentation': {'language_pack': 'spanish'}}, callback)
        self.assertEqual(json.dumps(denial), canonical)
        self.assertEqual(denial['message'], PENDING)
        self.assertNotEqual(projected['message'], PENDING)
        self.assertEqual(callback.call_count, 2)


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.orchestration.capability_display', 'kaizen_components.orchestration.adapters.codex',
                 'kaizen_components.orchestration.supervision.capability_refresh',
                 'kaizen_components.orchestration.supervision.capability_storage',
                 'kaizen_components.orchestration.supervision.session_profile'],
}
