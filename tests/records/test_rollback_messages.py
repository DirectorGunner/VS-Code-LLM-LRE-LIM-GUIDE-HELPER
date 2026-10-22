"""Fresh rollback display preserves native decisions, canonical evidence and opaque callbacks."""
import copy
from contextlib import ExitStack, nullcontext
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any
import unittest
from unittest.mock import Mock, patch

from kaizen_components.denial_display import render_denial
from kaizen_components.manage.engine_service import _engine_deny
from kaizen_components.message_display import Capture, capture, render, render_error, text
from kaizen_components.reprose_engine.controllers import launcher, launcher_diagnostics as diagnostics, launcher_rollback
from kaizen_components.reprose_engine.controllers import launcher_job, stop_control, stop_quiescence as quiescence
from kaizen_components.savmi import catalogue, contract


OPAQUE = 'owner ñ {literal} --help'
LEAF = contract.LEAVES[('manage', 'engines', 'reprose')]


class RollbackMessages(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def identity(self, pid=7):
        return {'state': 'ok', 'pid': pid, 'creation_time_100ns': 11, 'image_path': 'python.exe'}

    def row(self, *, activated=True, identity=True):
        # A process double whose calls the tests set and read, in place of the started process.
        process: Any = SimpleNamespace(pid=7, poll=Mock(return_value=None), terminate=Mock(), wait=Mock())
        return launcher_rollback._StartedController(process, self.identity() if identity else None, activated)

    @staticmethod
    def double(row) -> Any:
        """The process double a row holds."""

        return row.process

    def failure(self, kind, callback, *args, **kwargs):
        with self.assertRaises(kind) as caught:
            callback(*args, **kwargs)
        return caught.exception

    def shown(self, item, canonical, spanish=None):
        self.assertEqual(item.canonical, canonical)
        for language in ('spanish', 'english', 'spanish'):
            with catalogue.using_language(language):
                value = render(item.message) if item.message else item.canonical
            self.assertEqual(value == canonical, language == 'english')
            if spanish is not None and language == 'spanish':
                self.assertEqual(value, spanish)
        self.assertEqual(item.canonical, canonical)

    def error(self, value, canonical, spanish=None):
        self.assertEqual(value.args, (canonical,))
        self.shown(capture(value), canonical, spanish)
        self.assertEqual(str(value), canonical)

    def test_ordered_join_preserves_types_mismatches_and_opaque_values(self):
        owned = capture(text('rollback.root.live'))
        selected = diagnostics.joined_values([owned.canonical, OPAQUE], [owned, Capture(OPAQUE)])
        self.shown(selected, 'process remained live; ' + OPAQUE, 'El proceso siguió activo; ' + OPAQUE)
        changed = diagnostics.joined_values([OPAQUE], [owned])
        self.assertEqual(changed, Capture(OPAQUE))
        extra = diagnostics.joined_values([owned.canonical], [owned, owned])
        self.assertEqual(extra, Capture(owned.canonical))
        self.assertEqual(diagnostics.joined_values([], []), Capture(''))
        # Values of the wrong type, which the join refuses as str.join does.
        numbers: Any = [1]
        with self.assertRaises(TypeError):
            diagnostics.joined_values(numbers, [])
        self.assertEqual(diagnostics.at(OPAQUE, [owned]), Capture(OPAQUE))
        self.assertIs(diagnostics.at(owned.canonical, [owned]), owned)

    def test_capture_failure_formats_once_and_snapshots_opaque_error(self):
        calls = []
        class Changing(OSError):
            def __format__(self, spec):
                calls.append(spec)
                return OPAQUE if len(calls) == 1 else 'changed'
        display = []
        result = stop_control._capture(Mock(side_effect=Changing()), 7, _display=display)
        self.assertEqual(result, {'state': 'unavailable', 'reason': 'capture failed: ' + OPAQUE})
        self.assertIs(type(result['reason']), str)
        self.shown(display[0], result['reason'], 'La captura falló: ' + OPAQUE)
        self.assertEqual(calls, [''])

    def test_identity_absence_preserves_codes_and_custom_str_conversion(self):
        calls = []
        class Reason:
            def __str__(self):
                calls.append('str')
                return OPAQUE
            def __format__(self, spec):
                raise AssertionError('original boundary uses str, not raw format')
        display = []
        result = stop_control._identity_absent({7: (0, 'python')}, self.identity(),
                    lambda pid: {'state': 'unavailable', 'reason': Reason()}, _display=display)
        self.assertEqual(result, (None, OPAQUE))
        self.assertEqual(display, [Capture(OPAQUE)])
        self.assertEqual(calls, ['str'])
        display.clear()
        result = stop_control._identity_absent({7: (0, 'python')}, self.identity(),
                    lambda pid: {'state': 'unavailable', 'reason': 'exited'}, _display=display)
        self.assertEqual(result, (True, ''))
        self.assertEqual(display, [])

    def test_absence_proof_nests_real_missing_capture_and_keeps_return_tuple(self):
        display = []
        pause = Mock()
        # A capture that returns no identity, which the proof refuses.
        missing: Any = lambda pid: None
        result = stop_control._prove_absence(lambda: {7: (0, 'python')}, missing,
                                            [self.identity()], 7, pause, _display=display)
        canonical = 'identity unavailable during absence proof: 7: capture returned no identity'
        self.assertIs(type(result), tuple)
        self.assertEqual(result, (False, canonical))
        self.shown(display[0], canonical, 'Identidad no disponible durante la prueba de ausencia: 7: La captura no devolvió ninguna identidad')
        pause.assert_not_called()

    def test_absence_proof_keeps_order_counts_and_table_prefix(self):
        display, pause = [], Mock()
        result = stop_control._prove_absence(lambda: {7: (0, 'root'), 8: (7, 'child')},
                    lambda pid: self.identity(pid), [self.identity()], 7, pause, _display=display)
        self.assertEqual(result, (False, 'surviving targets 7; unrecorded descendants 8'))
        self.shown(display[0], result[1], 'Objetivos supervivientes 7; Descendientes no registrados 8')
        self.assertEqual(pause.call_count, stop_control.ABSENCE_PROBES - 1)
        display.clear()
        result = stop_control._prove_absence(lambda: {}, Mock(), [], 7, Mock(), _display=display)
        self.assertEqual(result, (False, 'process table unavailable: reader returned an empty table'))
        self.assertTrue(result[1].startswith('process table unavailable'))
        self.shown(display[0], result[1])

    def test_root_cleanup_preserves_handle_calls_and_failure_order(self):
        row, display = self.row(), []
        self.double(row).terminate.side_effect = OSError(OPAQUE)
        self.double(row).wait.side_effect = ValueError('wait owner')
        result = launcher_rollback._stop_exact_root(row, _display=display)
        canonical = 'termination failed: ' + OPAQUE + '; wait failed: wait owner'
        self.assertEqual(result, (canonical, None))
        self.shown(display[0], canonical, 'La terminación falló: ' + OPAQUE + '; La espera falló: wait owner')
        self.double(row).terminate.assert_called_once_with()
        self.double(row).wait.assert_called_once_with(timeout=5.0)
        self.assertEqual(self.double(row).poll.call_count, 2)

    def test_suspended_windows_failure_reaches_human_denial_only(self):
        row = self.row(activated=False)
        error = self.failure(launcher_rollback.LauncherRollbackError, launcher_rollback._rollback_windows, [row])
        canonical = 'controller 7 remained after suspended rollback (process remained live)'
        spanish = 'El controlador 7 permaneció después de la reversión suspendida (El proceso siguió activo)'
        self.error(error, canonical, spanish)
        denied = _engine_deny(LEAF, 'DENIED_ENGINE_LAUNCH', error, OPAQUE, details={'problem': canonical})
        raw = copy.deepcopy(denied.payload())
        with catalogue.using_language('spanish'):
            self.assertEqual(render_denial(denied)['message'], spanish)
            self.assertEqual(render_denial(denied)['details'], {'problem': canonical})
        self.assertEqual(denied.payload(), raw)
        self.assertEqual(json.loads(json.dumps(raw))['message'], canonical)

    def test_windows_job_result_repr_stays_protocol_evidence(self):
        row = self.row()
        row.job = SimpleNamespace(name='owned-job')
        result = {'state': 'unavailable', 'reason': 'query_failed', 'winerror': 5}
        with patch.object(launcher_job, 'terminate_and_wait', return_value=result) as terminate:
            error = self.failure(launcher_rollback.LauncherRollbackError, launcher_rollback._rollback_windows, [row])
        canonical = 'controller job rollback unproven: ' + str(result)
        self.error(error, canonical, 'La reversión del trabajo del controlador no está demostrada: ' + str(result))
        terminate.assert_called_once_with('owned-job')
        self.double(row).terminate.assert_not_called()

    def test_windows_custom_tree_signature_and_english_lookalike_stay_opaque(self):
        calls = []
        case = self
        class CustomTree:
            targets = [case.identity()]
            def terminate_all(self):
                calls.append('terminate')
                return [(case.identity(), {'outcome': 'failed', 'detail': 'termination failed'})]
            def release(self, *, resume_survivors):
                calls.append(('release', resume_survivors))
                return [OPAQUE]
        with patch.object(quiescence, 'quiesce_tree', return_value=CustomTree()), \
                patch.object(stop_control, '_prove_absence', return_value=(True, '')):
            error = self.failure(launcher_rollback.LauncherRollbackError, launcher_rollback._rollback_windows, [self.row()])
        canonical = 'controller 7 rollback unproven: 7: termination failed; ' + OPAQUE
        self.error(error, canonical, 'La reversión del controlador 7 no está demostrada: 7: termination failed; ' + OPAQUE)
        self.assertEqual(calls, ['terminate', ('release', True)])

    def test_windows_owned_tree_flows_nested_native_fallbacks(self):
        identity = self.identity()
        held = quiescence._HeldTarget(identity, 91, suspended=False)
        tree = quiescence.QuiescedTree([identity], {7: held}, terminate=None, resume=None, capture=Mock())
        with patch.object(quiescence, 'quiesce_tree', return_value=tree), \
                patch.object(quiescence.process_identity, 'terminate_handle', return_value={'state': 'failed'}) as terminate, \
                patch.object(quiescence.process_identity, 'close_handle', return_value={'state': 'failed'}) as close, \
                patch.object(stop_control, '_read_table', return_value={99: (0, 'other')}):
            error = self.failure(launcher_rollback.LauncherRollbackError, launcher_rollback._rollback_windows, [self.row()])
        canonical = 'controller 7 rollback unproven: 7: termination failed; 7: handle close failed: close failed'
        spanish = 'La reversión del controlador 7 no está demostrada: 7: La terminación falló; 7: el cierre del identificador falló: El cierre falló'
        self.error(error, canonical, spanish)
        terminate.assert_called_once_with(91)
        close.assert_called_once_with(91)
        self.assertIs(tree._held[7], held)
        self.assertEqual((held.outcome, held.handle_state, tree._closed), ('failed', 'owned', False))

    def test_native_termination_order_and_outcome_data_remain_plain(self):
        identities = [self.identity(7), self.identity(8)]
        held = {value['pid']: quiescence._HeldTarget(value, value['pid'] + 100) for value in identities}
        tree = quiescence.QuiescedTree(identities, held, terminate=None, resume=None, capture=Mock())
        display = []
        with patch.object(quiescence.process_identity, 'terminate_handle', side_effect=[{'state': 'ok'}, {'state': 'failed'}]) as terminate:
            result = tree.terminate_all(_display=display)
        self.assertEqual([call.args for call in terminate.call_args_list], [(108,), (107,)])
        self.assertEqual(result, [(identities[1], {'outcome': 'terminated', 'detail': ''}),
                                  (identities[0], {'outcome': 'failed', 'detail': 'termination failed'})])
        self.assertEqual(display[0], Capture(''))
        self.shown(display[1], result[1][1]['detail'], 'La terminación falló')
        self.assertTrue(all(type(outcome['detail']) is str for _, outcome in result))

    def test_release_unknown_survivor_retains_handle_and_fallback(self):
        identity = self.identity()
        held = quiescence._HeldTarget(identity, 91)
        tree = quiescence.QuiescedTree([identity], {7: held}, terminate=None, resume=None,
                                      capture=lambda pid: {'state': 'unavailable'})
        display = []
        with patch.object(quiescence.process_identity, 'resume_handle') as resume, \
                patch.object(quiescence.process_identity, 'close_handle') as close:
            result = tree.release(resume_survivors=True, _display=display)
        self.assertEqual(result, ['7: survivor identity unavailable: identity unavailable'])
        self.shown(display[0], result[0], '7: identidad del superviviente no disponible: Identidad no disponible')
        resume.assert_not_called()
        close.assert_not_called()
        self.assertIs(tree._held[7], held)

    def test_release_interrupt_keeps_canonical_notes_and_retained_handle(self):
        identity = self.identity()
        held = quiescence._HeldTarget(identity, 91)
        interrupt = KeyboardInterrupt(OPAQUE)
        tree = quiescence.QuiescedTree([identity], {7: held}, terminate=None, resume=None,
                                      capture=lambda pid: identity)
        with patch.object(quiescence.process_identity, 'resume_handle', side_effect=interrupt), \
                patch.object(quiescence.process_identity, 'close_handle') as close:
            error = self.failure(KeyboardInterrupt, tree.release, resume_survivors=True, _display=[])
        self.assertIs(error, interrupt)
        self.assertEqual(error.__notes__, ['quiesced-tree release findings: 7: KeyboardInterrupt: ' + OPAQUE])
        self.assertIs(tree._held[7], held)
        close.assert_not_called()

    def test_pin_guard_preserves_machine_code_and_errno_capture(self):
        with patch.object(quiescence.process_identity, 'open_process', return_value={'state': 'failed', 'reason': 'access_denied'}) as opened:
            error = self.failure(quiescence.QuiescenceError, quiescence._pin_default, 7, self.identity(), {})
        self.error(error, 'process 7 handle unavailable: access_denied', 'Identificador del proceso 7 no disponible: access_denied')
        opened.assert_called_once_with(7, suspend=True)

    def test_partial_pin_cleanup_nests_primary_and_preserves_cause(self):
        primary, held = OSError(OPAQUE), {}
        with patch.object(quiescence.process_identity, 'open_process', return_value={'state': 'ok', 'handle': 91}), \
                patch.object(quiescence.process_identity, 'identity_from_handle', side_effect=primary), \
                patch.object(quiescence.process_identity, 'close_handle', return_value={'state': 'failed'}):
            error = self.failure(quiescence.QuiescenceError, quiescence._pin_default, 7, self.identity(), held)
        canonical = OPAQUE + '; process 7 partial-pin cleanup: handle close failed: close failed'
        spanish = OPAQUE + '; Limpieza de la fijación parcial del proceso 7: El cierre del identificador falló: El cierre falló'
        self.error(error, canonical, spanish)
        self.assertIs(error.__cause__, primary)
        self.assertEqual(held[7].token, 91)

    def test_quiescence_table_error_and_stability_failure_keep_primary_types(self):
        kwargs = dict(read_table=Mock(side_effect=OSError(OPAQUE)), capture=Mock(),
                      terminate=None, quiesce=None, resume=None, pause=Mock())
        with patch.object(quiescence, '_pin_default', return_value=None):
            error = self.failure(quiescence.QuiescenceError, quiescence.quiesce_tree, self.identity(), [], **kwargs)
        self.error(error, 'process table unavailable during quiescence: ' + OPAQUE,
                   'Tabla de procesos no disponible durante la suspensión: ' + OPAQUE)
        kwargs['read_table'] = Mock()
        with patch.object(quiescence, '_pin_default', return_value=None), patch.object(quiescence, 'MAX_SCANS', 0):
            error = self.failure(quiescence.QuiescenceError, quiescence.quiesce_tree, self.identity(), [], **kwargs)
        self.error(error, 'quiesced process tree did not reach a stable snapshot',
                   'El árbol de procesos suspendido no alcanzó una instantánea estable')

    def test_posix_real_probes_and_reap_preserve_native_order(self):
        row, native = self.row(), Mock()
        with patch.object(launcher_rollback.os, 'killpg', create=True, side_effect=native):
            error = self.failure(launcher_rollback.LauncherRollbackError, launcher_rollback._rollback_posix, [row])
        canonical = 'controller process group 7 rollback unproven: process group remained alive'
        self.error(error, canonical, 'La reversión del grupo de procesos del controlador 7 no está demostrada: El grupo de procesos siguió activo')
        self.assertEqual([call.args for call in native.call_args_list],
                         [(7, launcher_rollback.signal.SIGTERM), (7, 0), (7, launcher_rollback.POSIX_SIGKILL), (7, 0)])
        self.assertEqual(self.double(row).wait.call_count, 2)

    def test_posix_interruption_notes_and_error_identity_are_unchanged(self):
        row, interrupt = self.row(), KeyboardInterrupt(OPAQUE)
        self.double(row).wait.side_effect = [interrupt, None]
        with patch.object(launcher_rollback.os, 'killpg', create=True, side_effect=[None, ProcessLookupError(), ProcessLookupError()]):
            error = self.failure(KeyboardInterrupt, launcher_rollback._rollback_posix, [row])
        self.assertIs(error, interrupt)
        self.assertEqual(error.__notes__, ['launcher rollback findings: controller process 7 reap wait failed: KeyboardInterrupt: ' + OPAQUE])

    def test_unknown_and_edited_primary_messages_remain_opaque(self):
        error = diagnostics.captured_failure(launcher_rollback.LauncherRollbackError, capture(text('rollback.root.live')))
        error.args = (OPAQUE,)
        with catalogue.using_language('spanish'):
            self.assertEqual(render_error(error), OPAQUE)
            self.assertEqual(render_error(launcher_rollback.LauncherRollbackError('process remained live')), 'process remained live')

    def test_fresh_recovery_note_translates_only_inside_primary_error(self):
        for fails in (False, True):
            startup = OSError(OPAQUE)
            rollback = diagnostics.captured_failure(launcher_rollback.LauncherRollbackError, capture(text('rollback.root.live')))
            journal = SimpleNamespace(path=Path('sentinel.json'), record_failure=Mock(side_effect=ValueError('journal owner') if fails else None))
            settings = SimpleNamespace(max_total_workers=2, stale_seconds=60.0)
            with self.subTest(fails=fails), ExitStack() as stack:
                for owner, name, replacement in [
                    (launcher.campaign_layout, 'require_campaign_folder', Mock(return_value=Path('campaign'))),
                    (launcher.campaign_layout, 'work_folder', Mock(return_value=Path('work'))),
                    (launcher.campaign_layout, 'require_work_folder', Mock()),
                    (Path, 'resolve', Mock(return_value=Path('campaign.json'))),
                    (Path, 'is_file', Mock(return_value=True)),
                    (launcher, 'load_settings', Mock(return_value=settings)),
                    (launcher, 'resolve_workers', Mock(return_value=1)),
                    (launcher.controller_rows, 'live', Mock(return_value=[])),
                    (launcher, '_work_folder', Mock(return_value=Path('work'))),
                    (launcher, '_capture_birth_identity', Mock(return_value=self.identity())),
                    (launcher.launcher_recovery, 'launch_id', Mock(return_value='fixed')),
                    (launcher.launcher_recovery, 'admission_directories', Mock(return_value=nullcontext([]))),
                    (launcher.launcher_recovery.LaunchJournal, 'create', Mock(return_value=journal)),
                    (launcher, '_PENDING_ROLLBACKS', []),
                    (launcher, '_spawn', Mock(side_effect=startup)),
                    (launcher, '_rollback_started', Mock(side_effect=rollback)),
                ]:
                    stack.enter_context(patch.object(owner, name, replacement))
                error = self.failure(launcher_rollback.LauncherRollbackError, launcher.launch,
                                     Path('campaign.json'), controllers=1, workers=1, provider='codex')
            note = ('launcher recovery update failed: ValueError: journal owner; sentinel: sentinel.json' if fails
                    else 'launcher recovery retained: sentinel.json')
            self.assertEqual(startup.__notes__, [note])
            self.assertEqual(rollback.__notes__, [note])
            self.assertIs(error.__cause__, startup)
            self.assertIn(note, str(error))
            self.assertEqual(journal.record_failure.call_args.args, (rollback,))
            with catalogue.using_language('spanish'):
                shown = render_error(error)
            self.assertIn('El proceso siguió activo', shown)
            self.assertIn('La actualización de recuperación del lanzador falló' if fails else 'Recuperación del lanzador conservada', shown)
            self.assertIn('sentinel.json', shown)
            self.assertNotIn(note, shown)
            self.assertIn(OPAQUE, shown)


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.reprose_engine.controllers.launcher_diagnostics',
                 'kaizen_components.reprose_engine.controllers.launcher',
                 'kaizen_components.reprose_engine.controllers.launcher_rollback',
                 'kaizen_components.reprose_engine.controllers.stop_control',
                 'kaizen_components.reprose_engine.controllers.stop_quiescence'],
}
