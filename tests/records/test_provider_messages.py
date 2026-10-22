"""Owned provider refusals preserve discovery identity and opaque diagnostics."""
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from kaizen_components.denial_display import render_denial
from kaizen_components.denials import KaizenDenied
from kaizen_components.manage import engine_launch_service as launch
from kaizen_components import paths
from kaizen_components.message_display import render_error
from kaizen_components.reprose_engine import provider_executable as provider
from kaizen_components.savmi import catalogue


OPAQUE = 'owner ñ {literal} --help'


class ProviderMessageChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Packs are read from files, so they load before any test mocks pathlib.
        cls.packs = {name: catalogue._load(name) for name in ('english', 'spanish')}

    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))
        self.enterContext(patch.object(catalogue, '_load', side_effect=self.packs.__getitem__))
        self.enterContext(patch.dict(provider.os.environ, {}, clear=True))
        provider._version_for_identity.cache_clear()
        self.addCleanup(provider._version_for_identity.cache_clear)
        self.path = Path(Path(__file__).anchor) / 'mock-provider' / 'claude.exe'
        self.shown = paths.shown_path(self.path)

    def failure(self, callback, *args):
        with self.assertRaises(provider.ProviderExecutableError) as caught:
            callback(*args)
        self.assertIs(type(caught.exception), provider.ProviderExecutableError)
        return caught.exception

    def languages(self, error, canonical, *opaque):
        self.assertEqual((str(error), error.args), (canonical, (canonical,)))
        for language in ('spanish', 'english', 'spanish'):
            with catalogue.using_language(language):
                display = render_error(error)
            self.assertEqual(display == canonical, language == 'english')
            for value in opaque:
                self.assertIn(value, display)
            self.assertEqual((str(error), error.args), (canonical, (canonical,)))
        return display

    def discovery(self, candidates, *, versions=None, exists=True):
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(provider, '_candidates', return_value=candidates))
        stack.enter_context(patch.object(Path, 'is_file', return_value=exists))
        stack.enter_context(patch.object(Path, 'resolve', autospec=True, side_effect=lambda value: value))
        stack.enter_context(patch.object(Path, 'stat', return_value=SimpleNamespace(
            st_dev=1, st_ino=2, st_size=3, st_mtime_ns=4)))
        if versions is not None:
            stack.enter_context(patch.object(provider, '_version_for_identity', side_effect=versions))
        return stack

    def test_probe_exit_and_size_bounds_have_owned_canonical_errors(self):
        for reply in ((1, b'', b'upstream'), (0, b'x' * 4097, b'')):
            with self.subTest(reply=reply[0]), patch.object(provider, '_version_output', return_value=reply):
                error = self.failure(provider._version_for_identity, str(self.path), (1,))
            self.languages(error, '--version failed or exceeded its output bound', '--version')

    def test_probe_brand_and_success_contract(self):
        with patch.object(provider, '_version_output', return_value=(0, b'other 1.2.3', b'')):
            error = self.failure(provider._version_for_identity, str(self.path), (1,))
        self.languages(error, '--version did not identify Claude Code', '--version', 'Claude Code')
        with patch.object(provider, '_version_output', return_value=(0, b'2.1.282 (Claude Code)\n', b'')):
            self.assertEqual(provider._version_for_identity(str(self.path), (2,)), (2, 1, 282))

    def test_invalid_pin_refuses_before_discovery_or_probe(self):
        for value in ('', 'relative.exe'):
            with self.subTest(value=value), patch.dict(provider.os.environ, {provider.CLAUDE_EXECUTABLE_ENV: value}), \
                    patch.object(provider, '_candidates') as candidates, patch.object(provider, '_version_output') as probe:
                error = self.failure(provider.resolve_claude)
                candidates.assert_not_called()
                probe.assert_not_called()
            self.languages(error, 'REPROSE_CLAUDE_EXECUTABLE must name an absolute Claude executable',
                           provider.CLAUDE_EXECUTABLE_ENV)

    def test_missing_pin_keeps_nested_warning_and_repair_advice(self):
        self.discovery([], exists=False)
        with patch.dict(provider.os.environ, {provider.CLAUDE_EXECUTABLE_ENV: str(self.path)}):
            error = self.failure(provider.resolve_claude)
        detail = f'{self.shown}: executable does not exist'
        canonical = (f'Claude executable unavailable: {detail}. Install or repair Claude Code; '
                     'REPROSE_CLAUDE_EXECUTABLE can select an existing executable by absolute path.')
        display = self.languages(error, canonical, self.shown, provider.CLAUDE_EXECUTABLE_ENV)
        self.assertIn('el ejecutable no existe', display)

    def test_no_candidates_owns_fallback(self):
        self.discovery([])
        error = self.failure(provider.resolve_claude)
        canonical = ('Claude executable unavailable: no installation was found. Install or repair Claude Code; '
                     'REPROSE_CLAUDE_EXECUTABLE can select an existing executable by absolute path.')
        self.assertIn('no se encontró ninguna instalación', self.languages(error, canonical))

    def test_owned_probe_warning_is_nested_without_rewriting_opaque_values(self):
        self.discovery([(str(self.path), 'launch-pin')])
        with patch.object(provider, '_version_output', return_value=(0, b'not Claude', b'')):
            error = self.failure(provider.resolve_claude)
        canonical = (f'Claude executable unavailable: {self.shown}: ProviderExecutableError: '
                     '--version did not identify Claude Code. Install or repair Claude Code; '
                     'REPROSE_CLAUDE_EXECUTABLE can select an existing executable by absolute path.')
        display = self.languages(error, canonical, self.shown, 'ProviderExecutableError')
        self.assertIn('--version no identificó a Claude Code', display)

    def test_multiple_warnings_keep_order_and_opaque_custom_error(self):
        second = self.path.with_name('second.exe')
        self.discovery([(str(self.path), 'a'), (str(second), 'b')], versions=[ValueError(OPAQUE), OSError('second')])
        error = self.failure(provider.resolve_claude)
        canonical = (f'Claude executable unavailable: {self.shown}: ValueError: {OPAQUE}; '
                     f'{paths.shown_path(second)}: OSError: second. Install or repair Claude Code; '
                     'REPROSE_CLAUDE_EXECUTABLE can select an existing executable by absolute path.')
        display = self.languages(error, canonical, OPAQUE, self.shown, paths.shown_path(second))
        self.assertLess(display.index(self.shown), display.index(paths.shown_path(second)))

    def test_opaque_error_formatting_occurs_once_and_is_snapshotted(self):
        class ChangingError(ValueError):
            calls = 0
            def __str__(self):
                self.calls += 1
                return OPAQUE + str(self.calls)
        cause = ChangingError()
        self.discovery([(str(self.path), 'a')], versions=[cause])
        error = self.failure(provider.resolve_claude)
        self.assertEqual(cause.calls, 1)
        self.assertIn(OPAQUE + '1', str(error))
        with catalogue.using_language('spanish'):
            self.assertIn(OPAQUE + '1', render_error(error))
        self.assertEqual(cause.calls, 1)

    def test_success_identity_and_warnings_remain_canonical_in_spanish(self):
        second = self.path.with_name('second.exe')
        self.discovery([(str(self.path), 'first'), (str(second), 'second')],
                       versions=[ValueError(OPAQUE), (2, 1, 282)])
        with catalogue.using_language('spanish'):
            result = provider.resolve_claude()
        expected = {'path': str(second), 'version': '2.1.282', 'source': 'second',
                    'warnings': (f'{self.shown}: ValueError: {OPAQUE}',)}
        self.assertEqual(result.as_dict(), expected)
        self.assertIsInstance(result.warnings[0], str)

    def test_managed_join_projects_owned_error_without_changing_denial(self):
        self.discovery([])
        error = self.failure(provider.resolve_claude)
        leaf = SimpleNamespace(family='manage', area='engines', verb='reprose')
        engine = SimpleNamespace(require_provider=lambda name: SimpleNamespace())
        with patch.object(launch, '_engine_campaign', return_value=(self.path, self.path.parent)), \
                patch.object(launch, '_provider', return_value=('claude', {})), \
                patch.object(launch.settings, 'load_settings', return_value=engine), \
                patch.object(launch.settings, 'resolve_workers', return_value=1), \
                patch.object(launch, '_preflight'), patch.object(launch, 'resolve_claude', side_effect=error), \
                patch.object(launch.launcher, 'launch') as start, catalogue.using_language('spanish'):
            with self.assertRaises(KaizenDenied) as caught:
                launch.join(leaf, {'--campaign': 'opaque', '--dry_run': True})
            denied = caught.exception
            self.assertEqual(denied.payload()['message'], str(error))
            self.assertIn('no se encontró ninguna instalación', render_denial(denied)['message'])
            start.assert_not_called()
        self.assertEqual(denied.payload()['message'], str(error))

    def test_mutated_or_unowned_provider_error_stays_opaque(self):
        self.discovery([])
        error = self.failure(provider.resolve_claude)
        error.args = (OPAQUE,)
        with catalogue.using_language('spanish'):
            self.assertEqual(render_error(error), OPAQUE)
            self.assertEqual(render_error(provider.ProviderExecutableError(OPAQUE)), OPAQUE)


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.reprose_engine.provider_executable',
                 'kaizen_components.manage.engine_launch_service'],
}
