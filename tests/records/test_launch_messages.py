"""Launcher display ownership preserves canonical exceptions, evidence and native decisions."""
from contextlib import ExitStack, redirect_stderr
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any
import unittest
from unittest.mock import Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.message_display import render, render_error
from kaizen_components.manage import engine_launch_service as service, engine_service
from kaizen_components.reprose_engine.controllers import launcher, launcher_binding as binding, launcher_rollback
from kaizen_components.reprose_engine.controllers import launcher_job as jobs, launcher_process as acquisition
from kaizen_components.reprose_engine.controllers import launcher_reconciliation as reconciliation, launcher_recovery as recovery
from kaizen_components.savmi import catalogue, contract


OPAQUE = 'owner ñ {literal} --help'
LEAF = contract.LEAVES[('manage', 'engines', 'reprose')]

# The assertions are a mixin of test cases, which the type checker reads as a test case.
if TYPE_CHECKING:
    _TestCase = unittest.TestCase
else:
    _TestCase = object


class _Assertions(_TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def failure(self, kind, callback, *args, **kwargs):
        with self.assertRaises(kind) as caught:
            callback(*args, **kwargs)
        self.assertIs(type(caught.exception), kind)
        return caught.exception

    def languages(self, error, canonical, *opaque):
        original = error.args
        self.assertEqual(str(error), canonical)
        for language in ('spanish', 'english', 'spanish'):
            with catalogue.using_language(language):
                shown = render_error(error)
            self.assertEqual(shown == canonical, language == 'english')
            for value in opaque:
                self.assertIn(value, shown)
            self.assertEqual((str(error), error.args), (canonical, original))
        return shown

    def launch_guards(self, stack, *, exists=True):
        stack.enter_context(patch.object(launcher.campaign_layout, 'require_campaign_folder', side_effect=lambda path: path))
        stack.enter_context(patch.object(launcher.campaign_layout, 'work_folder', side_effect=lambda path: path))
        stack.enter_context(patch.object(launcher.campaign_layout, 'require_work_folder'))
        stack.enter_context(patch.object(Path, 'resolve', lambda path, **kwargs: path))
        stack.enter_context(patch.object(Path, 'is_file', return_value=exists))


class LauncherMessageChecks(_Assertions, unittest.TestCase):
    def test_early_launch_guards_keep_paths_and_bounds(self):
        path = Path(OPAQUE)
        cases = [(False, 1, None, FileNotFoundError, 'campaign file not found: ' + str(path)),
                 (True, 0, None, ValueError, 'controllers must be between 1 and 64'),
                 (True, 1, False, ValueError, 'max_files must be a positive integer')]
        for exists, controllers, maximum, kind, canonical in cases:
            with self.subTest(canonical=canonical), ExitStack() as stack:
                self.launch_guards(stack, exists=exists)
                settings = stack.enter_context(patch.object(launcher, 'load_settings'))
                error = self.failure(kind, launcher.launch, path, controllers=controllers,
                                     max_files=maximum, provider='codex')
                settings.assert_not_called()
            self.languages(error, canonical)

    def test_capacity_uses_active_flags_and_preserves_canonical_limit(self):
        with ExitStack() as stack:
            self.launch_guards(stack)
            settings = SimpleNamespace(max_total_workers=4, stale_seconds=60.0)
            stack.enter_context(patch.object(launcher, 'load_settings', return_value=settings))
            stack.enter_context(patch.object(launcher, 'resolve_workers', return_value=2))
            live = stack.enter_context(patch.object(launcher.controller_rows, 'live', return_value=[{'workers': 1}]))
            spawn = stack.enter_context(patch.object(launcher, '_spawn'))
            error = self.failure(ValueError, launcher.launch, Path('campaign.json'), controllers=3, provider='codex')
            live.assert_called_once_with(stale_seconds=60.0, path=None)
            spawn.assert_not_called()
        canonical = ('3 controllers x 2 workers, with 1 workers that live controllers already hold, exceeds '
                     'reprose_engine.max_total_workers (4); reduce --controllers or --workers, or wait for a '
                     'controller to end')
        shown = self.languages(error, canonical, '3', '2', '1', '4', 'reprose_engine.max_total_workers')
        with catalogue.using_language('spanish'):
            self.assertIn(catalogue.word('flag.controllers'), shown)
            self.assertIn(catalogue.word('flag.workers'), shown)

    def test_missing_started_process_and_private_child_argv(self):
        started = launcher_rollback._StartedController(None, None, False)
        self.languages(self.failure(launcher_rollback.LauncherRollbackError, lambda: started.pid), 'started controller has no process')
        with catalogue.using_language('spanish'):
            command = launcher.controller_command(Path('campaign.json'), 2, 'claude', max_files=3)
        self.assertEqual(command[2:], ['manage', 'engines', 'reprose', '--campaign', 'campaign.json',
                                      '--workers', '2', '--provider', 'claude', '--max_files', '3'])

    def test_binding_prepare_retains_guard_and_environment_effect(self):
        journal = SimpleNamespace(payload={'launch_id': 'invalid'}, _controller=Mock(return_value={'launch_token': 'a' * 32}),
                                  record_process=Mock())
        environment = {binding.ENVIRONMENT_KEY: 'old', 'owner': OPAQUE}
        error = self.failure(binding.ControllerError, binding.prepare, environment, journal, 1)
        self.languages(error, 'detached controller launch binding is malformed')
        self.assertEqual(environment, {'owner': OPAQUE})
        journal.record_process.assert_not_called()

    def test_binding_read_guards_keep_file_bounds_and_token_checks(self):
        cases = [(b'xxx', 1, 'launch journal exceeds its byte bound'),
                 (b'{}', binding.MAX_JOURNAL_BYTES, 'launch journal is malformed'),
                 (json.dumps({'schema': 'reprose-launcher-recovery/v4', 'kind': 'reprose-launcher-recovery',
                              'platform': 'windows', 'launch_id': 'id', 'controllers': []}).encode(),
                  binding.MAX_JOURNAL_BYTES, 'launch journal token does not match this controller')]
        for raw, maximum, canonical in cases:
            with self.subTest(canonical=canonical), patch.object(Path, 'open', return_value=io.BytesIO(raw)), \
                    patch.object(binding, 'MAX_JOURNAL_BYTES', maximum):
                error = self.failure(ValueError, binding._read_row, Path('journal'), 'id', 1, 'token', windows=True)
            self.languages(error, canonical)

    def test_foreground_binding_preserves_nested_metadata_and_format_count(self):
        journal = SimpleNamespace(payload={'launch_id': 'invalid'}, _controller=Mock(return_value={'launch_token': 'a' * 32}))
        inner = self.failure(binding.ControllerError, binding.prepare, {}, journal, 1)
        with patch.object(launcher, '_work_folder', return_value=Path('work')), \
                patch.object(launcher, '_capture_birth_identity', return_value={}), \
                patch.object(binding, 'capture', side_effect=inner):
            error = self.failure(recovery.RecoveryAdmissionError, launcher.admit_controller, Path('campaign.json'))
        self.assertIs(error.__cause__, inner)
        self.languages(error, str(inner))
        calls = []
        class Changing(binding.ControllerError):
            def __str__(self):
                calls.append('str')
                return OPAQUE
        with patch.object(launcher, '_work_folder', return_value=Path('work')), \
                patch.object(launcher, '_capture_birth_identity', return_value={}), \
                patch.object(binding, 'capture', side_effect=Changing('unused')):
            error = self.failure(recovery.RecoveryAdmissionError, launcher.admit_controller, Path('campaign.json'))
        with catalogue.using_language('spanish'):
            self.assertEqual(render_error(error), OPAQUE)
        self.assertEqual(calls, ['str'])

    def test_acquisition_guards_do_not_create_threads_or_processes(self):
        controller = SimpleNamespace(process=None)
        for rejected, canonical in ((True, 'launcher acquisition worker startup was rejected'),
                                    (False, 'launcher acquisition ended without an OS process or failure')):
            with self.subTest(rejected=rejected), ExitStack() as stack:
                worker = Mock()
                stack.enter_context(patch.object(acquisition.threading, 'Thread', return_value=worker))
                start = stack.enter_context(patch.object(acquisition, '_start_worker'))
                stack.enter_context(patch.object(acquisition, '_done', return_value=True))
                stack.enter_context(patch.object(acquisition, '_rejected', return_value=rejected))
                stack.enter_context(patch.object(acquisition, '_ambiguous', return_value=False))
                stack.enter_context(patch.object(acquisition, '_alive', return_value=False))
                error = self.failure(RuntimeError, acquisition.acquire, controller, (), {}, Mock())
                start.assert_called_once()
                worker.start.assert_not_called()
            self.languages(error, canonical)

    def test_job_identity_platform_and_environment_guards(self):
        self.languages(self.failure(ValueError, jobs.make_name, 'invalid', 1, 'a' * 32),
                       'detached controller job identity is malformed')
        self.languages(self.failure(ValueError, jobs.NamedJob.create, 'invalid'), 'detached controller job name is malformed')
        with patch.object(jobs, 'valid_name', return_value=True), patch.object(jobs, '_IS_WINDOWS', False):
            error = self.failure(OSError, jobs.NamedJob.create, 'valid')
        self.languages(error, 'detached controller jobs require Windows')
        self.languages(self.failure(ValueError, jobs._environment_block, {'key': 'bad\0value'}),
                       'invalid detached controller environment')

    def test_recovery_guard_precedes_any_journal_write(self):
        with patch.object(recovery, '_atomic_write') as write:
            error = self.failure(recovery.RecoveryAdmissionError, recovery.LaunchJournal.create,
                                 Path('controllers'), 'id', windows=True, creator_identity={})
            write.assert_not_called()
        self.languages(error, 'launcher creator identity is unavailable')
        journal = recovery.LaunchJournal(Path('journal'), {'controllers': []})
        self.languages(self.failure(RuntimeError, journal._controller, 4), 'launcher journal has no controller index 4', '4')

    def test_receipt_and_terminal_guards_keep_opaque_problems(self):
        with patch.object(Path, 'exists', return_value=True), patch.object(Path, 'read_text', return_value='{}'):
            error = self.failure(recovery.RecoveryAdmissionError, reconciliation._receipt_terminal, Path('journal'), {})
        self.languages(error, 'launcher receipt is malformed')
        with patch.object(recovery, '_record_problem', return_value=OPAQUE), patch.object(reconciliation, '_retire') as retire:
            error = self.failure(recovery.RecoveryAdmissionError, reconciliation._terminalize,
                                 Path('journal'), {}, 'absence-proven', {}, apply=True)
            retire.assert_not_called()
        self.languages(error, 'refusing malformed terminal journal: ' + OPAQUE, OPAQUE)

    def test_default_action_switches_language_and_custom_edits_remain_opaque(self):
        error = recovery.RecoveryAdmissionError(OPAQUE, findings=[{'owner': OPAQUE}])
        canonical = error.required_action
        self.assertIn('--dry_run', canonical)
        message = error.action_message
        assert message is not None
        for language in ('spanish', 'english', 'spanish'):
            with catalogue.using_language(language):
                shown = render(message)
                self.assertIn(catalogue.word('flag.dry_run'), shown)
            self.assertEqual(shown == canonical, language == 'english')
            self.assertEqual((str(error), error.args, error.required_action), (OPAQUE, (OPAQUE,), canonical))
        error.required_action = OPAQUE
        self.assertIsNone(error.action_message)
        self.assertEqual(error.findings, [{'owner': OPAQUE}])

    def test_public_recovery_projects_only_owned_action_and_keeps_json_fields(self):
        for custom in (False, True):
            error = recovery.RecoveryAdmissionError(OPAQUE, findings=[{'problem': OPAQUE}])
            if custom:
                error.required_action = OPAQUE
            with self.subTest(custom=custom), patch.object(engine_service, '_engine_campaign',
                    return_value=(Path('campaign.json'), Path('work'))), patch.object(Path, 'glob', return_value=[]), \
                    patch.object(launcher, 'check_recovery', side_effect=error), catalogue.using_language('spanish'):
                denied = self.failure(KaizenDenied, engine_service._engine_recover_launches,
                                      LEAF, {'--recover_launches': 'id', '--dry_run': True})
                raw = denied.payload()
                human = render_denial(denied)
            self.assertEqual(raw['required_action'], error.required_action)
            self.assertEqual(raw['recovery_findings'], error.findings)
            self.assertEqual(raw['message'], OPAQUE)
            self.assertEqual(human['required_action'] == raw['required_action'], custom)
            self.assertEqual(json.loads(json.dumps(raw))['required_action'], error.required_action)

    def test_public_launch_does_not_read_custom_action_properties(self):
        class OwnerError(OSError):
            required_action = OPAQUE
            @property
            def action_message(self):
                raise AssertionError('unowned property must not be read')
        error = OwnerError(OPAQUE)
        with patch.object(service, '_engine_campaign', return_value=(Path('campaign.json'), Path('work'))), \
                patch.object(service, '_provider', return_value=('codex', {})), \
                patch.object(launcher, 'admit_controller', side_effect=error), catalogue.using_language('spanish'):
            denied = self.failure(KaizenDenied, service.join, LEAF, {'--campaign': 'id'})
            human = render_denial(denied)
        self.assertEqual(human['message'], OPAQUE)
        self.assertEqual(human['required_action'], OPAQUE)

    def test_saved_failure_and_refusal_remain_canonical(self):
        inner = self.failure(ValueError, jobs.make_name, 'invalid', 1, 'a' * 32)
        journal = recovery.LaunchJournal(Path('journal'), {})
        stream = io.StringIO()
        with patch.object(journal, '_commit') as commit, catalogue.using_language('spanish'), redirect_stderr(stream):
            journal.record_failure(inner)
            binding.record_refusal({'owner': OPAQUE}, inner)
        commit.assert_called_once()
        self.assertEqual(journal.payload['failure'], 'ValueError: detached controller job identity is malformed')
        event = json.loads(stream.getvalue())
        self.assertEqual(event['message'], str(inner))
        self.assertEqual(event['launcher_binding'], {'owner': OPAQUE})


@unittest.skipUnless(os.name == 'nt', 'Windows native job construction')
class NativeJobMessageChecks(_Assertions, unittest.TestCase):
    def test_native_error_formats_action_and_upstream_once_in_order(self):
        calls = []
        class Value:
            def __init__(self, name):
                self.name = name
            def __format__(self, specification):
                calls.append((self.name, specification))
                return self.name + '{opaque}'
        def native(code):
            calls.append(('native', code))
            return Value('upstream')
        # An action of no declared type, which the error formats once.
        action: Any = Value('action')
        with patch.object(jobs.ctypes, 'get_last_error', return_value=5), patch.object(jobs.ctypes, 'WinError', side_effect=native):
            error = jobs._error(action)
        self.assertEqual(calls, [('action', ''), ('native', 5), ('upstream', '')])
        self.assertEqual(error.args, ('action{opaque}: upstream{opaque}',))
        with catalogue.using_language('spanish'):
            self.assertEqual(render_error(error), str(error))
        self.assertEqual(len(calls), 3)

    def test_native_create_refusal_has_translated_operation_and_unchanged_guard(self):
        native = SimpleNamespace(CreateJobObjectW=Mock(return_value=0), CloseHandle=Mock())
        with patch.object(jobs, 'valid_name', return_value=True), patch.object(jobs, '_kernel32', native), \
                patch.object(jobs.ctypes, 'set_last_error'), patch.object(jobs.ctypes, 'get_last_error', return_value=5), \
                patch.object(jobs.ctypes, 'WinError', return_value=OSError(OPAQUE)):
            error = self.failure(OSError, jobs.NamedJob.create, 'declared')
        self.languages(error, 'cannot create detached controller job: ' + OPAQUE, OPAQUE)
        native.CreateJobObjectW.assert_called_once_with(None, 'declared')
        native.CloseHandle.assert_not_called()

    def test_native_close_failure_preserves_retained_handle(self):
        native = SimpleNamespace(CloseHandle=Mock(return_value=False))
        job = jobs.NamedJob('declared', 71)
        with patch.object(jobs, '_kernel32', native), patch.object(jobs.ctypes, 'get_last_error', return_value=5), \
                patch.object(jobs.ctypes, 'WinError', return_value=OSError(OPAQUE)):
            error = self.failure(OSError, job.close)
        self.languages(error, 'cannot close detached controller job: ' + OPAQUE, OPAQUE)
        self.assertEqual(job._handle, 71)
        native.CloseHandle.assert_called_once_with(71)


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.reprose_engine.controllers.launcher',
                 'kaizen_components.reprose_engine.controllers.launcher_rollback',
                 'kaizen_components.reprose_engine.controllers.launcher_binding',
                 'kaizen_components.reprose_engine.controllers.launcher_job',
                 'kaizen_components.reprose_engine.controllers.launcher_process',
                 'kaizen_components.reprose_engine.controllers.launcher_recovery',
                 'kaizen_components.reprose_engine.controllers.launcher_reconciliation',
                 'kaizen_components.manage.engine_launch_service',
                 'kaizen_components.manage.engine_service'],
}
