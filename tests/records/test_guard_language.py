"""Deferred guard translations preserve native refusals, canonical evidence and cleanup order."""
from contextlib import contextmanager, redirect_stderr
import io
import json
import os
from pathlib import Path
import stat
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, Callable, ContextManager, cast
import unittest
from unittest.mock import Mock, patch

from kaizen_components.message_display import render_error, text
from kaizen_components.reprose_engine import discovery_roots as roots
from kaizen_components.reprose_engine.monitor import contained_io as contained
from kaizen_components.reprose_engine.monitor import controller_guard_support as support
from kaizen_components.reprose_engine.monitor import controller_publication_guard as guards
from kaizen_components.reprose_engine.monitor.controller_bounds import ControllerError
from kaizen_components.savmi import catalogue, runner

OPAQUE = 'native ñ {value} --help'


def snapshot(**values) -> os.stat_result:
    """A stand-in for a file's stat result, holding the fields the guards read."""

    fields = dict(st_mode=stat.S_IFREG, st_dev=1, st_ino=2, st_mtime_ns=3,
                  st_ctime_ns=4, st_size=5, st_birthtime_ns=6)
    fields.update(values)
    return cast(os.stat_result, SimpleNamespace(**fields))


@contextmanager
def inspection(values):
    observer = Mock(side_effect=values)
    system = SimpleNamespace(name='posix', fstat=observer, path=os.path)
    with patch.object(contained, 'os', system):
        yield observer


# The assertions are a mixin of test cases, which the type checker reads as a test case.
if TYPE_CHECKING:
    _Assertions = unittest.TestCase
else:
    _Assertions = object


class _LanguageAssertions(_Assertions):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def failure(self, error_type, callback, *args, **kwargs):
        with self.assertRaises(error_type) as caught:
            callback(*args, **kwargs)
        self.assertIs(type(caught.exception), error_type)
        return caught.exception

    def languages(self, error, canonical, *opaque):
        original = error.args
        self.assertEqual(str(error), canonical)
        for language in ('spanish', 'english', 'spanish'):
            with catalogue.using_language(language):
                shown = render_error(error)
            self.assertEqual(shown == canonical, language == 'english')
            self.assertEqual((str(error), error.args), (canonical, original))
            for value in opaque:
                self.assertIn(value, shown)
        return shown


class GuardLanguageChecks(_LanguageAssertions, unittest.TestCase):
    def test_directory_activity_name_and_scan_guards_precede_io(self):
        guard = guards.GuardedDirectory(Path('guarded'), ())
        for name in ('', '.', '..', 'a/b', 'a\\b'):
            error = self.failure(ControllerError, guard._entry_name, name)
            self.languages(error, 'guarded directory entry name is invalid')
        for limit in (0, -1, True, '1'):
            with patch.object(guards.os, 'scandir') as scan:
                error = self.failure(ControllerError, guard.scan_names, limit)
            scan.assert_not_called()
            self.languages(error, 'guarded directory scan limit must be positive')
        guard._invalidate()
        self.languages(self.failure(ControllerError, guard.entry_stat, 'safe'), 'guarded directory is inactive')

    def test_held_identity_and_revalidation_refusals_remain(self):
        guard = guards.GuardedDirectory(Path('guarded'), ())
        self.languages(self.failure(ControllerError, guard.revalidated_identity),
                       'guarded directory has no held native identity')
        guard._directory_fd = 9
        cause = OSError(OPAQUE)
        with patch.object(Path, 'lstat', side_effect=cause), patch.object(guards.os, 'fstat') as native:
            error = self.failure(ControllerError, guard.revalidated_identity)
        native.assert_not_called()
        self.assertIs(error.__cause__, cause)
        self.languages(error, 'cannot revalidate held directory: ' + OPAQUE, OPAQUE)
        with patch.object(Path, 'lstat', return_value=snapshot()), \
                patch.object(guards.os, 'fstat', return_value=snapshot()), \
                patch.object(guard, 'matches_stat', return_value=False):
            self.languages(self.failure(ControllerError, guard.revalidated_identity),
                           'held directory no longer matches its lexical path')

    def test_traversal_creation_and_publication_refuse_without_native_handle(self):
        guard = guards.GuardedDirectory(Path('guarded'), ())
        expected = snapshot()

        def refused(held: Callable[[], ContextManager[Any]], canonical: str) -> None:
            def enter():
                with held():
                    self.fail('unsafe guard yielded')
            self.languages(self.failure(ControllerError, enter), canonical)

        refused(lambda: guard.subdirectory('child', expected), 'platform cannot traverse a held directory')
        refused(lambda: guard.ensure_subdirectory('child'), 'platform cannot create a held directory')
        publisher = Mock()
        publication = guards.GuardedPublication(Path('held'), ())
        self.languages(self.failure(ControllerError, publication.publish, Path('elsewhere/file'), b'', publisher),
                       'the file to publish lies outside the held directory')
        publisher.assert_not_called()

    def test_support_component_identity_and_flag_checks_remain(self):
        for value in ('', '.', '..', 'a/b', 'a\\b'):
            self.languages(self.failure(ControllerError, support.component_paths, Path('root'), (value,)),
                           'guarded directory component is invalid')
        self.languages(self.failure(ControllerError, support.posix_identity, snapshot()),
                       'guarded handle is not a directory')
        self.assertEqual(support.posix_identity(snapshot(st_mode=stat.S_IFDIR)), support.DirectoryIdentity('posix', 1, 2, 4))
        with patch.object(support, 'os', SimpleNamespace()):
            self.languages(self.failure(ControllerError, support.posix_flags), 'platform cannot hold a no-follow directory')

    def test_cleanup_closes_all_handles_once_in_reverse_order_and_keeps_notes(self):
        calls = []
        primary = ValueError('primary ' + OPAQUE)
        failures = {1: OSError('first ' + OPAQUE), 3: OSError('last ' + OPAQUE)}
        def close(handle):
            calls.append(handle)
            if handle in failures:
                raise failures[handle]
        error = self.failure(support.GuardCleanupError, support.close_native_handles, [1, 2, 3], close,
                             label=text('guard.label.directory_handles'), primary=primary)
        self.assertEqual(calls, [3, 2, 1])
        self.assertIs(error.__cause__, primary)
        self.assertEqual(error.__notes__, [f'handle 3: OSError: last {OPAQUE}', f'handle 1: OSError: first {OPAQUE}',
                                          f'operation also failed: ValueError: primary {OPAQUE}'])
        self.assertEqual((error.retryable, error.written, error.cleanup_unproven), (False, False, True))
        self.languages(error, 'guarded directory handles cleanup could not be proved')
        self.languages(self.failure(ControllerError, error.retry_cleanup), 'guard cleanup is not safely retryable')
        success = Mock()
        self.assertIsNone(support.close_native_handles([1, 2], success, label='custom label'))
        self.assertEqual([row.args for row in success.call_args_list], [(2,), (1,)])

    def test_revalidate_paths_keeps_native_cause_and_failed_identity(self):
        path = Path('guarded')
        cause = OSError(OPAQUE)
        with patch.object(Path, 'lstat', side_effect=cause):
            error = self.failure(ControllerError, support.revalidate_held_paths, [path], {}, {})
        self.assertIs(error.__cause__, cause)
        self.languages(error, 'cannot revalidate held directory path: ' + OPAQUE, OPAQUE)
        with patch.object(Path, 'lstat', return_value=snapshot()):
            self.languages(self.failure(ControllerError, support.revalidate_held_paths,
                                        [path], {path: 1}, {path: snapshot()}, windows_match=lambda a, b: False),
                           'held directory no longer matches its lexical path')

    def test_contained_read_requires_absolute_guard_root(self):
        self.languages(self.failure(contained.ContainedReadError, contained.absolute_guard_paths, (Path('relative'),)),
                       'guarded directory root must be absolute')

    def test_read_initial_inspection_failure_keeps_cause_and_canonical_cleanup_note(self):
        cause = OSError(OPAQUE)
        handle = Mock()
        handle.close.side_effect = OSError('close ' + OPAQUE)
        with inspection([cause]):
            def read():
                with contained.bound_binary_handle(handle, snapshot(), label=text('guard.label.discovery')):
                    self.fail('failed inspection yielded')
            error = self.failure(contained.ContainedReadError, read)
        self.assertIs(error.__cause__, cause)
        handle.close.assert_called_once_with()
        self.assertEqual(error.__notes__, ['discovery roots file handle cannot be closed: close ' + OPAQUE])
        self.assertIn('archivo de raíces de descubrimiento', self.languages(
            error, 'discovery roots file handle cannot be inspected: ' + OPAQUE, OPAQUE))

    def test_read_identity_and_regular_file_failures_close_once(self):
        for observed, canonical in (
            (snapshot(st_ino=7), 'discovery roots file changed identity before opening'),
            (snapshot(st_mode=stat.S_IFDIR), 'discovery roots file opened handle is not a regular file'),
        ):
            handle = Mock()
            handle.close.side_effect = OSError(OPAQUE)
            with inspection([observed]):
                def read():
                    with contained.bound_binary_handle(handle, snapshot(), label=text('guard.label.discovery')):
                        self.fail('unsafe read yielded')
                error = self.failure(contained.ContainedReadError, read)
            handle.close.assert_called_once_with()
            self.assertEqual(error.__notes__, ['discovery roots file handle cannot be closed: ' + OPAQUE])
            self.languages(error, canonical)

    def test_changed_read_and_close_failure_compose_owned_display_with_canonical_args(self):
        handle = Mock()
        handle.close.side_effect = OSError(OPAQUE)
        with inspection([snapshot(), snapshot(st_size=6)]):
            def read():
                with contained.bound_binary_handle(handle, snapshot(), label=text('guard.label.discovery')) as opened:
                    self.assertIs(opened, handle)
            error = self.failure(contained.ContainedReadError, read)
        canonical = 'discovery roots file changed while reading; discovery roots file handle cannot be closed: ' + OPAQUE
        self.assertEqual(error.args, (canonical,))
        shown = self.languages(error, canonical, OPAQUE)
        self.assertIn('cambió durante la lectura; no se puede cerrar', shown)
        handle.close.assert_called_once_with()

    def test_read_recheck_failure_and_success_preserve_close_policy(self):
        handle = Mock()
        with inspection([snapshot(), OSError(OPAQUE)]):
            def read():
                with contained.bound_binary_handle(handle, snapshot(), label='custom ñ'):
                    pass
            error = self.failure(contained.ContainedReadError, read)
        self.languages(error, 'custom ñ handle cannot be rechecked: ' + OPAQUE, 'custom ñ', OPAQUE)
        handle.close.assert_called_once_with()
        handle = Mock()
        with inspection([snapshot(), snapshot()]) as observer:
            with contained.bound_binary_handle(handle, snapshot(), label='custom') as actual:
                self.assertIs(actual, handle)
        self.assertEqual(observer.call_count, 2)
        handle.close.assert_called_once_with()

    def test_read_interrupt_and_primary_exceptions_keep_identity_and_notes(self):
        for raised_in_body in (False, True):
            primary = KeyboardInterrupt('original interruption')
            handle = Mock()
            handle.close.side_effect = OSError(OPAQUE)
            values = [snapshot(), snapshot(st_size=6) if raised_in_body else primary]
            with inspection(values), self.assertRaises(KeyboardInterrupt) as caught:
                with contained.bound_binary_handle(handle, snapshot(), label=text('guard.label.discovery')):
                    if raised_in_body:
                        raise primary
            self.assertIs(caught.exception, primary)
            expected = ['discovery roots file handle cannot be closed: ' + OPAQUE]
            if raised_in_body:
                expected.insert(0, 'discovery roots file changed while reading')
            self.assertEqual(primary.__notes__, expected)
            handle.close.assert_called_once_with()

    def test_opaque_read_formatting_occurs_once_in_original_order(self):
        calls = []
        class Changing:
            def __format__(self, specification):
                calls.append(('label', specification))
                return 'label-' + str(len(calls))
        class ChangingError(OSError):
            def __format__(self, specification):
                calls.append(('error', specification))
                return 'error-' + str(len(calls))
        handle = Mock()
        # A label of no declared type, which the read formats once.
        label: Any = Changing()
        with inspection([ChangingError()]):
            def read():
                with contained.bound_binary_handle(handle, snapshot(), label=label):
                    pass
            error = self.failure(contained.ContainedReadError, read)
        self.assertEqual(calls, [('label', ''), ('error', '')])
        self.languages(error, 'label-1 handle cannot be inspected: error-2', 'label-1', 'error-2')
        self.assertEqual(len(calls), 2)

    def test_real_discovery_wrapper_preserves_guard_metadata_and_json(self):
        expected = snapshot()
        @contextmanager
        def reader(name, before, *, label):
            with inspection([OSError(OPAQUE)]):
                with contained.bound_binary_handle(Mock(), expected, label=label) as handle:
                    yield handle
        fake = SimpleNamespace(entry_stat=lambda name: expected, binary_reader=reader)
        @contextmanager
        def held(*args, **kwargs):
            yield fake
        root = Path(os.path.abspath('guard-root'))
        with patch.object(guards, 'held_directory_guard', held):
            error = self.failure(roots.DiscoveryRootsError, roots._read_registry, root / 'discovery.json', root)
        canonical = 'cannot read discovery roots file: discovery roots file handle cannot be inspected: ' + OPAQUE
        shown = self.languages(error, canonical, OPAQUE)
        self.assertIn('archivo de raíces de descubrimiento', shown)
        for as_json in (False, True):
            stream = io.StringIO()
            argv = ['manage', 'engines', 'reprose', '--list_campaigns'] + (['--output_json'] if as_json else [])
            with catalogue.using_language('spanish'), patch.object(runner, 'parse', return_value=object()), \
                    patch.object(runner, '_execute', side_effect=error), redirect_stderr(stream):
                self.assertEqual(runner.savmi_main(argv), 1)
            if as_json:
                self.assertEqual(json.loads(stream.getvalue())['message'], canonical)
            else:
                self.assertIn(shown, stream.getvalue())


@unittest.skipUnless(os.name == 'nt', 'Windows native structures require Windows')
class WindowsGuardLanguageChecks(_LanguageAssertions, unittest.TestCase):
    def test_native_errno_subclasses_arguments_and_opaque_detail_are_preserved(self):
        from kaizen_components.reprose_engine.monitor import windows_directory_io as native
        for code, expected in ((2, FileNotFoundError), (3, FileNotFoundError), (5, PermissionError), (87, native.WindowsDirectoryError)):
            with patch.object(native.ctypes, 'WinError', return_value=OSError(OPAQUE)) as system:
                error = native._error(code, text('guard.native.hold'))
            system.assert_called_once_with(code)
            self.assertIs(type(error), expected)
            self.assertEqual((error.errno, error.args), (code, (code, 'cannot hold guarded directory: ' + OPAQUE)))
            self.languages(error, f'[Errno {code}] cannot hold guarded directory: {OPAQUE}', OPAQUE)
        with patch.object(native.ctypes, 'WinError', return_value=OSError(OPAQUE)):
            error = native._error(5, 'custom operation')
        with catalogue.using_language('spanish'):
            self.assertEqual(render_error(error), str(error))

    def test_native_operation_and_error_format_once_in_original_order(self):
        from kaizen_components.reprose_engine.monitor import windows_directory_io as native
        calls = []
        class Changing:
            def __init__(self, label):
                self.label = label
            def __format__(self, specification):
                calls.append(self.label)
                return self.label + str(len(calls))
        def failure(code):
            calls.append('WinError')
            return Changing('error')
        # An operation of no declared type, which the error formats once.
        operation: Any = Changing('operation')
        with patch.object(native.ctypes, 'WinError', side_effect=failure):
            error = native._error(5, operation)
        self.assertEqual(calls, ['operation', 'WinError', 'error'])
        self.assertEqual(error.args, (5, 'operation1: error3'))
        with catalogue.using_language('spanish'):
            self.assertEqual(render_error(error), '[Errno 5] operation1: error3')
        self.assertEqual(len(calls), 3)

    def test_windows_name_and_identity_guards_precede_native_work(self):
        from kaizen_components.reprose_engine.monitor import windows_directory_io as native
        with patch.object(native, '_api') as api:
            for name in ('', '.', '..', 'a/b', 'a\\b'):
                self.languages(self.failure(native.WindowsDirectoryError, native._relative_handle, 1, name, 0, 0),
                               'guarded directory entry name is invalid')
            api.assert_not_called()
        for found, canonical in (
            (snapshot(), 'guarded entry is not a directory'),
            (snapshot(st_mode=stat.S_IFDIR, st_ino=0), 'guarded directory has no stable file identity'),
            (snapshot(st_mode=stat.S_IFDIR, st_birthtime_ns=native._MISSING_CREATION_NS),
             'guarded directory has no stable creation generation'),
        ):
            with patch.object(native, '_stat_handle', return_value=found):
                self.languages(self.failure(native.WindowsDirectoryError, native._directory_stat, 1), canonical)
        with patch.object(native.msvcrt, 'get_osfhandle', return_value=-1):
            self.languages(self.failure(native.WindowsDirectoryError, native.binary_handle_stat, Mock()),
                           'guarded binary handle is invalid')

    def test_windows_close_failure_keeps_nonretryable_flags_and_interrupt_identity(self):
        from kaizen_components.reprose_engine.monitor import windows_directory_io as native
        close = Mock(return_value=False)
        with patch.object(native.ctypes, 'get_last_error', return_value=5), \
                patch.object(native.ctypes, 'WinError', return_value=OSError(OPAQUE)):
            error = self.failure(support.GuardCleanupError, native._close_native, 123, close=close)
        self.assertEqual(close.call_count, 1)
        self.assertIsInstance(error.__cause__, PermissionError)
        self.assertTrue(error.cleanup_unproven)
        self.assertFalse(error.retryable)
        self.languages(error, 'guarded handle cleanup could not be proved: [Errno 5] cannot close guarded handle: ' + OPAQUE, OPAQUE)
        interrupt = KeyboardInterrupt(OPAQUE)
        with self.assertRaises(KeyboardInterrupt) as caught:
            native._close_native(123, close=Mock(side_effect=interrupt))
        self.assertIs(caught.exception, interrupt)


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.reprose_engine.monitor.controller_publication_guard',
                 'kaizen_components.reprose_engine.monitor.controller_guard_support',
                 'kaizen_components.reprose_engine.monitor.contained_io',
                 'kaizen_components.reprose_engine.monitor.windows_directory_io',
                 'kaizen_components.reprose_engine.discovery_roots'],
}
