"""Helper display ownership preserves marker, root and mocked lock behavior."""
from contextlib import nullcontext, redirect_stderr, redirect_stdout
import errno
import io
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components import paths
from kaizen_components.message_display import exception, render_error
from kaizen_components.reprose_engine import campaign_root as roots, file_lock, subject_marker as marker
from kaizen_components.reprose_engine.campaign import campaign_commands as cli
from kaizen_components.savmi import catalogue


OPAQUE = 'owner ñ {literal} --help'
Lock = file_lock.ByteRangeFileLock


class CampaignHelperChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Packs are read from files, so they load before any test mocks pathlib.
        cls.packs = {name: catalogue._load(name) for name in ('english', 'spanish')}

    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))
        self.enterContext(patch.object(catalogue, '_load', side_effect=self.packs.__getitem__))

    def failure(self, kind, callback, *args, **kwargs):
        with self.assertRaises(kind) as caught:
            callback(*args, **kwargs)
        self.assertIs(type(caught.exception), kind)
        return caught.exception

    def languages(self, error, canonical, *opaque):
        self.assertEqual((str(error), error.args), (canonical, (canonical,)))
        for language in ('spanish', 'english', 'spanish'):
            with catalogue.using_language(language):
                rendered = render_error(error)
            self.assertEqual(rendered == canonical, language == 'english')
            for value in opaque:
                self.assertIn(value, rendered)
            self.assertEqual((str(error), error.args), (canonical, (canonical,)))
        return rendered

    def test_marker_absence_and_success_keep_document_contract(self):
        with patch.object(Path, 'is_file', return_value=False), patch.object(Path, 'read_text') as read:
            self.assertIsNone(marker.load(Path('source')))
            read.assert_not_called()
        document = marker.document('owner_skill', ['INDEX.md', 'generated/*'])
        expected = {'schema_version': 1, 'kind': 'reprose-subject', 'skill': 'owner_skill',
                    'manifest_exclude': ['INDEX.md', 'generated/*']}
        self.assertEqual(document, expected)
        with patch.object(Path, 'is_file', return_value=True), patch.object(Path, 'read_text', return_value=json.dumps(document)):
            result = marker.load(Path('source'))
        self.assertEqual((result.skill, result.manifest_exclude), ('owner_skill', ('INDEX.md', 'generated/*')))
        self.assertTrue(marker.excluded('nested/INDEX.md', result.manifest_exclude))
        self.assertFalse(marker.excluded('nested/source.md', result.manifest_exclude))

    def test_each_marker_shape_refusal_preserves_canonical_values(self):
        valid = marker.document('skill')
        path = paths.shown_path(marker.marker_path(Path('source')))
        cases = (([], 'subject marker must be a JSON object'),
                 ({**valid, 'schema_version': 'bad'}, "subject marker declares schema_version 'bad', expected 1"),
                 ({**valid, 'kind': 'opaque-kind'}, "subject marker declares kind 'opaque-kind', expected 'reprose-subject'"),
                 ({**valid, 'other': 1}, "subject marker carries unknown keys ['other']"),
                 ({**valid, 'skill': '../skill'}, 'subject marker skill must be one path component'),
                 ({**valid, 'manifest_exclude': ['']}, 'subject marker manifest_exclude must be strings'))
        for value, expected in cases:
            with self.subTest(value=value), patch.object(Path, 'is_file', return_value=True), \
                    patch.object(Path, 'read_text', return_value=json.dumps(value)):
                error = self.failure(marker.SubjectMarkerError, marker.load, Path('source'))
            self.languages(error, expected + ': ' + path, path)

    def test_marker_io_error_preserves_opaque_cause_once(self):
        cause = OSError(OPAQUE)
        with patch.object(Path, 'is_file', return_value=True), patch.object(Path, 'read_text', side_effect=cause):
            error = self.failure(marker.SubjectMarkerError, marker.load, Path('source'))
        path = paths.shown_path(marker.marker_path(Path('source')))
        self.assertIs(error.__cause__, cause)
        self.languages(error, f'cannot load subject marker from {path}: {OPAQUE}', OPAQUE, path)
        cause.args = ('later change',)
        self.assertIn(OPAQUE, render_error(error))

    def test_root_binding_precedes_environment_and_resolution_creates_nothing(self):
        bound, environment = Path('bound'), Path('environment')
        self.enterContext(patch.object(roots, '_bound', None))
        with patch.object(roots, '_allocated', side_effect=lambda value: bound if value == 'bind' else environment) as allocated, \
                patch.dict(roots.os.environ, {roots.ENVIRONMENT_KEY: 'environment'}), patch.object(Path, 'mkdir') as mkdir:
            self.assertEqual(roots.bind('bind'), bound)
            self.assertEqual(roots.campaign_root(), bound)
            allocated.assert_called_once_with('bind')
            roots.unbind()
            self.assertEqual(roots.declared_root(), environment)
            allocated.assert_called_with('environment')
            mkdir.assert_not_called()

    def test_root_missing_preserves_environment_and_binding_api_spelling(self):
        with patch.object(roots, '_bound', None), patch.dict(roots.os.environ, {roots.ENVIRONMENT_KEY: ''}):
            self.assertIsNone(roots.declared_root())
            error = self.failure(roots.CampaignRootError, roots.campaign_root)
        expected = 'no campaign root is declared: call bind(root) or set REPROSE_CAMPAIGN_ROOT to the campaign directory'
        self.languages(error, expected, 'REPROSE_CAMPAIGN_ROOT', 'bind(root)')

    def test_root_containment_cause_keeps_explicit_nested_ownership(self):
        cause = exception(roots.WorkContainmentError, 'campaign.validation.layout.timezone')
        with patch.object(roots.campaign_layout, 'require_work_folder', side_effect=cause):
            error = self.failure(roots.CampaignRootError, roots._allocated, 'opaque')
        self.assertIs(error.__cause__, cause)
        rendered = self.languages(error, 'campaign root refused: allocation time must be timezone-aware')
        self.assertIn('deben incluir la zona horaria', rendered)

    def test_lock_timing_and_duplicate_entry_refuse_before_io(self):
        for arguments in ({'timeout': -1}, {'poll_interval': 0}):
            with self.subTest(arguments=arguments):
                error = self.failure(ValueError, Lock, Path('lease'), **arguments)
                self.languages(error, 'timeout must be nonnegative and poll_interval positive', 'timeout', 'poll_interval')
        lock = Lock(Path('lease'))
        lock._thread_key = 'existing'
        with patch.object(Path, 'mkdir') as mkdir:
            error = self.failure(file_lock.FileLockError, lock.__enter__)
            mkdir.assert_not_called()
        self.languages(error, 'the same lock instance cannot be entered twice: lease', 'lease')

    def test_registry_drift_preserves_registry_and_identity(self):
        current, supplied = object(), object()
        registry = {OPAQUE: (current, 2)}
        with patch.object(Lock, '_registry', registry), patch.object(Lock, '_registry_guard', nullcontext()):
            error = self.failure(file_lock.FileLockError, Lock._unregister_thread_lock, OPAQUE, supplied)
        self.languages(error, 'thread lock registry drifted for ' + OPAQUE, OPAQUE)
        self.assertEqual(registry, {OPAQUE: (current, 2)})

    def test_lock_directory_error_does_not_register_thread_lock(self):
        cause = OSError(OPAQUE)
        lock = Lock(Path('lease'))
        with patch.object(Path, 'mkdir', side_effect=cause), patch.object(Lock, '_register_thread_lock') as register:
            error = self.failure(file_lock.FileLockError, lock.__enter__)
            register.assert_not_called()
        self.assertIs(error.__cause__, cause)
        self.languages(error, 'cannot prepare lock directory for lease: ' + OPAQUE, OPAQUE)

    def mocked_lock(self, *, acquired=True):
        lock, thread, handle, depths = Lock(Path('lease')), Mock(), Mock(), {}
        thread.acquire.return_value = acquired
        self.enterContext(patch.object(Path, 'mkdir'))
        self.enterContext(patch.object(Path, 'resolve', return_value=Path('resolved')))
        opening = self.enterContext(patch.object(Path, 'open', return_value=handle))
        self.enterContext(patch.object(Lock, '_register_thread_lock', return_value=thread))
        unregister = self.enterContext(patch.object(Lock, '_unregister_thread_lock'))
        self.enterContext(patch.object(Lock, '_depths', return_value=depths))
        self.enterContext(patch.object(file_lock.time, 'monotonic', return_value=0))
        self.enterContext(patch.object(file_lock.time, 'sleep', side_effect=AssertionError('test must not sleep')))
        self.enterContext(patch.object(file_lock.os, 'fstat', return_value=SimpleNamespace(st_size=1)))
        return lock, thread, handle, depths, opening, unregister

    def test_thread_timeout_unregisters_without_opening_or_releasing(self):
        lock, thread, handle, depths, opening, unregister = self.mocked_lock(acquired=False)
        error = self.failure(file_lock.FileLockTimeout, lock.__enter__)
        self.languages(error, 'timed out acquiring lock lease', 'lease')
        unregister.assert_called_once_with('resolved', thread)
        opening.assert_not_called()
        thread.release.assert_not_called()
        self.assertIsNone(lock._thread_key)

    def test_file_open_failure_cleans_up_thread_registration(self):
        lock, thread, handle, depths, opening, unregister = self.mocked_lock()
        cause = OSError(OPAQUE)
        opening.side_effect = cause
        error = self.failure(file_lock.FileLockError, lock.__enter__)
        self.assertIs(error.__cause__, cause)
        self.languages(error, 'cannot access lock lease: ' + OPAQUE, OPAQUE)
        thread.release.assert_called_once_with()
        unregister.assert_called_once_with('resolved', thread)
        self.assertEqual((lock._thread_key, lock._thread_lock), (None, None))

    def test_os_acquisition_failure_keeps_cause_and_cleans_all_handles(self):
        lock, thread, handle, depths, opening, unregister = self.mocked_lock()
        cause = OSError(errno.EIO, OPAQUE)
        with patch.object(lock, '_try_acquire', side_effect=cause):
            error = self.failure(file_lock.FileLockError, lock.__enter__)
        self.assertIs(error.__cause__, cause)
        self.languages(error, 'cannot acquire lock lease: ' + str(cause), OPAQUE)
        handle.close.assert_called_once_with()
        thread.release.assert_called_once_with()
        unregister.assert_called_once_with('resolved', thread)
        self.assertEqual((lock._thread_key, lock._thread_lock, depths), (None, None, {}))

    def test_contended_os_timeout_retains_specific_type_and_cleanup(self):
        lock, thread, handle, depths, opening, unregister = self.mocked_lock()
        cause = OSError(errno.EAGAIN, OPAQUE)
        with patch.object(lock, '_try_acquire', side_effect=cause), \
                patch.object(file_lock.time, 'monotonic', side_effect=[0, 0, 100]):
            error = self.failure(file_lock.FileLockTimeout, lock.__enter__)
        self.assertIs(error.__cause__, cause)
        self.languages(error, 'timed out acquiring lock lease', 'lease')
        handle.close.assert_called_once_with()
        thread.release.assert_called_once_with()
        unregister.assert_called_once_with('resolved', thread)

    def test_release_failure_still_closes_and_unregisters_every_resource(self):
        lock, thread, handle, depths, opening, unregister = self.mocked_lock()
        with patch.object(lock, '_try_acquire'):
            self.assertIs(lock.__enter__(), lock)
        cause = OSError(OPAQUE)
        with patch.object(lock, '_release', side_effect=cause):
            error = self.failure(file_lock.FileLockError, lock.__exit__, None, None, None)
        self.assertIs(error.__cause__, cause)
        self.languages(error, 'cannot release lock lease: ' + OPAQUE, OPAQUE)
        handle.close.assert_called_once_with()
        thread.release.assert_called_once_with()
        unregister.assert_called_once_with('resolved', thread)
        self.assertEqual((lock._thread_key, lock._thread_lock, lock._handle, depths), (None, None, None, {}))

    def test_reentrant_exit_keeps_outer_depth_and_never_touches_os_handle(self):
        lock, thread, handle, depths, opening, unregister = self.mocked_lock()
        depths['resolved'] = 1
        with patch.object(lock, '_try_acquire') as acquire, patch.object(lock, '_release') as release:
            self.assertIs(lock.__enter__(), lock)
            self.assertEqual(depths['resolved'], 2)
            lock.__exit__(None, None, None)
            acquire.assert_not_called()
            release.assert_not_called()
        opening.assert_not_called()
        self.assertEqual(depths['resolved'], 1)
        thread.release.assert_called_once_with()
        unregister.assert_called_once_with('resolved', thread)

    def test_default_campaign_cli_root_refusal_translates_only_stderr(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        with catalogue.using_language('spanish'), patch.object(roots, '_bound', None), \
                patch.dict(roots.os.environ, {roots.ENVIRONMENT_KEY: ''}), redirect_stdout(stdout), redirect_stderr(stderr):
            code = cli.main(['status'])
        self.assertEqual(code, 3)
        canonical = 'no campaign root is declared: call bind(root) or set REPROSE_CAMPAIGN_ROOT to the campaign directory'
        self.assertEqual(json.loads(stdout.getvalue())['error'], canonical)
        self.assertIn('no se declaró ninguna raíz de campaña', stderr.getvalue())
        self.assertIn('REPROSE_CAMPAIGN_ROOT', stderr.getvalue())


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.reprose_engine.subject_marker', 'kaizen_components.reprose_engine.campaign_root',
                 'kaizen_components.reprose_engine.file_lock'],
}
