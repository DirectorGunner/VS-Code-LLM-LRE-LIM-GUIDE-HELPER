"""Discovery language changes preserve canonical warnings, scan guards and opaque diagnostics."""
from contextlib import ExitStack, nullcontext, redirect_stderr, redirect_stdout
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import stat
from types import SimpleNamespace
from typing import Any
import unittest
from unittest.mock import Mock, patch

from kaizen_components.message_display import attach, render, render_error, text as owned_text
from kaizen_components.manage import engine_service
from kaizen_components.reprose_engine import discovery_roots as roots
from kaizen_components.reprose_engine.database import campaigns
from kaizen_components.reprose_engine.monitor import controller_publication_guard as guards
from kaizen_components.savmi import catalogue, runner


OPAQUE = 'owner ñ {literal} --help'
IDENTIFIER = '202609291200_readable_campaign'


class DiscoveryLanguageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def failure(self, callback, *args, **kwargs):
        with self.assertRaises(roots.DiscoveryRootsError) as caught:
            callback(*args, **kwargs)
        self.assertIs(type(caught.exception), roots.DiscoveryRootsError)
        return caught.exception

    def languages(self, error, canonical, *opaque):
        self.assertEqual((str(error), error.args), (canonical, (canonical,)))
        for language in ('spanish', 'english', 'spanish'):
            with catalogue.using_language(language):
                shown = render_error(error)
            self.assertEqual(shown == canonical, language == 'english')
            for value in opaque:
                self.assertIn(value, shown)
            self.assertEqual((str(error), error.args), (canonical, (canonical,)))
        return shown

    def test_declared_path_guards_preserve_raw_repr_and_resolved_success(self):
        cases = [(' padded ', 'declared path must be nonblank and untrimmed: '),
                 ('a\\b', 'declared path must be relative to its root with forward slashes: '),
                 ('../escape', 'declared path may not contain . or .. segments: ')]
        for value, prefix in cases:
            with self.subTest(value=value):
                self.languages(self.failure(roots._resolve_declared, value, Path('root')), prefix + repr(value), repr(value))
        with patch.object(Path, 'resolve', side_effect=RuntimeError(OPAQUE)):
            error = self.failure(roots._resolve_declared, 'safe', Path('root'))
        self.languages(error, "declared path cannot be resolved safely: 'safe'", "'safe'")
        self.assertEqual(str(error.__cause__), OPAQUE)
        with patch.object(Path, 'resolve', side_effect=[Path('elsewhere/path'), Path('root')]):
            error = self.failure(roots._resolve_declared, 'safe', Path('root'))
        self.languages(error, "declared path escapes its root: 'safe'")
        with patch.object(Path, 'resolve', lambda value, **kwargs: Path(os.path.abspath(value))):
            self.assertEqual(roots._resolve_declared('child', Path('root')), Path(os.path.abspath('root/child')))

    def test_root_entry_shapes_fields_bounds_and_duplicates_remain_refused(self):
        cases = [({}, 'campaign_roots must be a list'),
                 ([{}] * (roots.MAX_ROOTS_PER_KIND + 1), 'campaign_roots exceeds its 64-root bound'),
                 ([False], 'campaign_roots[0] must be an object'),
                 ([{'extra': 1}], "campaign_roots[0] carries unknown keys: ['extra']"),
                 ([{'path': 1}], 'campaign_roots[0].path must be a string'),
                 ([{'path': 'same', 'depth': True}], 'campaign_roots[0].depth must be an integer from 1 to 8'),
                 ([{'path': 'same', 'depth': 1}] * 2, "campaign_roots[1].path is declared twice: 'same'")]
        for raw, canonical in cases:
            before = deepcopy(raw)
            with self.subTest(canonical=canonical), patch.object(roots, '_resolve_declared', return_value=Path('safe')):
                error = self.failure(roots._read_roots, raw, 'campaign_roots', Path('root'))
            self.languages(error, canonical)
            self.assertEqual(raw, before)

    def test_registry_json_shape_schema_kind_and_unknown_fields_stay_canonical(self):
        base = {'schema_version': 1, 'kind': roots.REGISTRY_KIND}
        cases = [([], 'discovery roots must be a JSON object: registry.json'),
                 ({**base, 'schema_version': True}, 'discovery roots declare schema_version True, expected 1'),
                 ({**base, 'kind': 'unknown'}, "discovery roots declare kind 'unknown', expected 'reprose-discovery-roots'"),
                 ({**base, 'extra': 1}, "discovery roots carry unknown keys: ['extra']")]
        for raw, canonical in cases:
            with self.subTest(canonical=canonical), patch.object(roots, '_read_registry', return_value=json.dumps(raw).encode()):
                error = self.failure(roots.load, Path('registry.json'), tool_root=Path('root'))
            self.languages(error, canonical)
        with patch.object(roots, '_read_registry', return_value=json.dumps(base).encode()):
            self.assertEqual(roots.load(Path('registry.json'), tool_root=Path('root')), roots.DiscoveryRoots((), ()))

    def test_registry_upstream_parse_error_remains_opaque(self):
        with patch.object(roots, '_read_registry', return_value=b'{'):
            error = self.failure(roots.load, Path('registry.json'), tool_root=Path('root'))
        diagnostic = str(error.__cause__)
        self.assertIsInstance(error.__cause__, json.JSONDecodeError)
        self.languages(error, 'cannot load discovery roots from registry.json: ' + diagnostic, diagnostic)

    def test_registry_regular_file_and_byte_ceiling_guards_remain(self):
        guard = SimpleNamespace(entry_stat=Mock(return_value=SimpleNamespace(st_mode=stat.S_IFLNK)), binary_reader=Mock())
        with patch.object(guards, 'held_directory_guard', return_value=nullcontext(guard)):
            error = self.failure(roots._read_registry, Path('root/registry.json'), Path('root'))
        self.languages(error, 'discovery roots file is redirected or not regular')
        guard.binary_reader.assert_not_called()
        guard.entry_stat.return_value = SimpleNamespace(st_mode=stat.S_IFREG)
        guard.binary_reader.return_value = nullcontext(io.BytesIO(b'x' * (roots.MAX_REGISTRY_BYTES + 1)))
        with patch.object(guards, 'held_directory_guard', return_value=nullcontext(guard)):
            error = self.failure(roots._read_registry, Path('root/registry.json'), Path('root'))
        self.languages(error, 'discovery roots file exceeds its byte bound')

    def test_marker_name_and_count_bounds_precede_native_inspection(self):
        root = roots.DiscoveryRoot(Path('root'), 'root', 2)
        cases = [('../unsafe', {}, 'marker name must be one safe path component'),
                 ('campaign.json', {'entry_limit': False}, 'marker entry bound must be positive'),
                 ('campaign.json', {'marker_limit': 0}, 'marker file bound must be positive')]
        for marker, options, canonical in cases:
            with self.subTest(canonical=canonical), patch.object(Path, 'lstat') as inspect:
                error = self.failure(roots._visit_marker_files, root, marker, Mock(), **options)
                inspect.assert_not_called()
            self.languages(error, canonical)

    def test_scan_bounds_keep_no_partial_success_and_native_causes(self):
        root = roots.DiscoveryRoot(Path('root'), 'declared-root', 2)
        guard = SimpleNamespace(scan_names=Mock(return_value=(['a', 'b'], False)))
        visitor = Mock()
        with patch.object(Path, 'lstat', return_value=SimpleNamespace(st_mode=stat.S_IFDIR)), \
                patch.object(guards, 'held_directory_guard', return_value=nullcontext(guard)):
            error = self.failure(roots._visit_marker_files, root, 'campaign.json', visitor, entry_limit=1)
        self.languages(error, 'marker scan exceeds 1 entries: declared-root', 'declared-root')
        visitor.assert_not_called()
        opaque = PermissionError(OPAQUE)
        with patch.object(Path, 'lstat', side_effect=opaque):
            error = self.failure(roots._visit_marker_files, root, 'campaign.json', visitor)
        self.languages(error, 'cannot inspect discovery root declared-root: ' + OPAQUE, OPAQUE)
        self.assertIs(error.__cause__, opaque)

    def fixture(self, stack, *, operation='inspect entry', error=None):
        error = PermissionError('owner detail\nunsafe control') if error is None else error
        marker = Path('campaigns') / IDENTIFIER / 'campaign.json'
        denied_path = Path('guarded\nñ')
        def visit(root, selected, visitor, **kwargs):
            denied = kwargs['on_permission_denied']
            if denied is None:
                raise error
            denied(denied_path, operation, error)
            visitor(None, marker.name, None, marker)
        stack.enter_context(patch.object(roots, 'load', return_value=SimpleNamespace(campaign_roots=[object()])))
        stack.enter_context(patch.object(roots, '_visit_marker_files', side_effect=visit))
        # The campaign database beside an anchor that does not exist reads as an empty one and is never created.
        layout = campaigns.campaign_layout
        stack.enter_context(patch.object(layout, 'CAMPAIGNS_ROOT', Path('absent') / 'generation/reprose/campaigns'))
        stack.enter_context(patch.object(campaigns, '_declared_skill', return_value='cpp'))
        stack.enter_context(patch.object(layout, 'require_campaign_folder', side_effect=lambda path: path))
        stack.enter_context(patch.object(layout, 'campaign_id', return_value=IDENTIFIER))
        stack.enter_context(patch.object(layout, 'pair_for', return_value=SimpleNamespace(
            campaign_folder=marker.parent, work_folder=Path('work') / IDENTIFIER)))
        stack.enter_context(patch.object(campaigns.paths, 'stored_path', side_effect=str))
        return ''.join(char if char.isprintable() else '?' for char in f'Excluded {denied_path}: {operation}: {error}')

    def test_warning_sidecars_preserve_plain_strings_json_and_runtime_language(self):
        warnings, messages = [], {}
        with ExitStack() as stack:
            canonical = self.fixture(stack)
            entries = campaigns.search(['readable'], warnings=warnings, warning_messages=messages)
        self.assertEqual([entry['id'] for entry in entries], [IDENTIFIER])
        self.assertEqual(warnings, [canonical])
        self.assertIs(type(warnings[0]), str)
        serialized = json.dumps({'warnings': warnings}, ensure_ascii=False)
        for language in ('english', 'spanish', 'english'):
            with catalogue.using_language(language):
                shown = render(messages[0])
                result = engine_service._engine_listing(entries, {'--output_json': True}, warnings=warnings, warning_messages=messages)
            self.assertEqual(shown == canonical, language == 'english')
            self.assertIn('owner detail?unsafe control', shown)
            self.assertEqual(result['warnings'], [canonical])
            self.assertEqual(json.dumps({'warnings': result['warnings']}, ensure_ascii=False), serialized)

    def test_public_list_and_search_render_spanish_stderr_and_readable_stdout(self):
        for flag, value in (('--list_campaigns', True), ('--search_campaigns', 'readable')):
            stdout, stderr = io.StringIO(), io.StringIO()
            with self.subTest(flag=flag), ExitStack() as stack, catalogue.using_language('spanish'), \
                    redirect_stdout(stdout), redirect_stderr(stderr):
                canonical = self.fixture(stack, operation='open directory')
                result = engine_service._engine(None, 'reprose', {flag: value})
            self.assertEqual(result['warnings'], [canonical])
            self.assertIn(IDENTIFIER, stdout.getvalue())
            self.assertIn('Se excluyó', stderr.getvalue())
            self.assertIn('abrir el directorio', stderr.getvalue())
            self.assertNotIn('Excluded', stderr.getvalue())
            self.assertNotIn('Se excluyó', stdout.getvalue())

    def test_custom_or_edited_warnings_are_not_translated_by_sidecars(self):
        message = campaigns._permission_warning(Path('guarded'), 'inspect entry', PermissionError('owner'))
        # A sidecar may hold any value; the listing translates only an owned message whose canonical text matches.
        cases: tuple[tuple[list[str], dict[int, Any]], ...] = (
            ([message.canonical + ' edited'], {0: message}), ([OPAQUE], {}), ([OPAQUE], {0: 'unowned'}))
        for warnings, sidecars in cases:
            stderr = io.StringIO()
            with self.subTest(warnings=warnings), catalogue.using_language('spanish'), redirect_stderr(stderr):
                result = engine_service._engine_listing([], {}, warnings=warnings, warning_messages=sidecars)
            self.assertIn(warnings[0], stderr.getvalue())
            self.assertEqual(result['warnings'], warnings)

    def test_strict_discovery_still_raises_original_permission_error(self):
        error = PermissionError(OPAQUE)
        with ExitStack() as stack:
            self.fixture(stack, error=error)
            with self.assertRaises(PermissionError) as caught:
                campaigns.known(warning_messages={})
        self.assertIs(caught.exception, error)

    def test_warning_formats_opaque_values_once_in_original_order(self):
        calls = []
        class Changing:
            def __init__(self, name):
                self.name = name
            def __format__(self, specification):
                calls.append((self.name, specification))
                return self.name + '\n' + str(len(calls))
        stand_ins: list[Any] = [Changing('path'), Changing('operation'), Changing('error')]
        message = campaigns._permission_warning(*stand_ins)
        self.assertEqual(calls, [('path', ''), ('operation', ''), ('error', '')])
        self.assertEqual(message.canonical, 'Excluded path?1: operation?2: error?3')
        with catalogue.using_language('spanish'):
            self.assertEqual(render(message), 'Se excluyó path?1: operation?2: error?3')
        self.assertEqual(len(calls), 3)

    def test_public_error_boundary_renders_owned_error_but_json_keeps_canonical(self):
        error = self.failure(roots._read_roots, {}, 'campaign_roots', Path('root'))
        for as_json in (False, True):
            stream = io.StringIO()
            argv = ['manage', 'engines', 'reprose', '--list_campaigns'] + (['--output_json'] if as_json else [])
            with self.subTest(as_json=as_json), catalogue.using_language('spanish'), \
                    patch.object(runner, 'parse', return_value=object()), patch.object(runner, '_execute', side_effect=error), \
                    redirect_stderr(stream):
                self.assertEqual(runner.savmi_main(argv), 1)
                expected = render_error(error)
            if as_json:
                self.assertEqual(json.loads(stream.getvalue())['message'], str(error))
            else:
                self.assertIn(expected, stream.getvalue())

    @unittest.skipUnless(os.name == 'nt', 'Windows native error construction')
    def test_nested_native_warning_keeps_json_and_sanitizes_human_output(self):
        from kaizen_components.reprose_engine.monitor import windows_directory_io as native
        with patch.object(native.ctypes, 'WinError', return_value=OSError('owner\n\x1b[31m {literal}')):
            error = native._error(5, owned_text('guard.native.hold'))
        self.assertIs(type(error), PermissionError)
        original = (str(error), error.args)
        warnings, messages = [], {}
        with ExitStack() as stack:
            canonical = self.fixture(stack, error=error)
            campaigns.known(warnings=warnings, warning_messages=messages)
        self.assertEqual(warnings, [canonical])
        serialized = json.dumps({'warnings': warnings}, ensure_ascii=False)
        for language in ('english', 'spanish', 'english'):
            stderr = io.StringIO()
            with self.subTest(language=language), catalogue.using_language(language), redirect_stderr(stderr):
                result = engine_service._engine_listing([], {}, warnings=warnings, warning_messages=messages)
                machine = engine_service._engine_listing([], {'--output_json': True},
                                                          warnings=warnings, warning_messages=messages)
            shown = stderr.getvalue()
            label = ('cannot hold guarded directory' if language == 'english'
                     else 'no se puede retener el directorio protegido')
            self.assertIn(label, shown)
            self.assertIn('owner??[31m {literal}', shown)
            self.assertNotIn('\x1b', shown)
            self.assertTrue(all(char.isprintable() for char in shown.rstrip('\n')))
            self.assertEqual(result['warnings'], [canonical])
            self.assertEqual(json.dumps({'warnings': machine['warnings']}, ensure_ascii=False), serialized)
            self.assertEqual((str(error), error.args), original)

    def test_nested_warning_snapshots_once_and_preserves_edited_or_opaque_errors(self):
        calls = []
        class CountingPermission(PermissionError):
            def __format__(self, specification):
                calls.append(specification)
                return str(self)
        owned = owned_text('guard.native.hold')
        error = attach(CountingPermission(owned.canonical), owned)
        message = campaigns._permission_warning(Path('guarded'), 'inspect entry', error)
        self.assertEqual(calls, [''])
        error.args = ('owner edited\n{literal}',)
        edited = campaigns._permission_warning(Path('guarded'), 'inspect entry', error)
        opaque = campaigns._permission_warning(Path('guarded'), 'inspect entry', PermissionError(owned.canonical))
        self.assertEqual(calls, ['', ''])
        for language in ('spanish', 'english', 'spanish'):
            stderr = io.StringIO()
            with self.subTest(language=language), catalogue.using_language(language), redirect_stderr(stderr):
                engine_service._engine_listing([], {}, warnings=[message.canonical, edited.canonical, opaque.canonical],
                                               warning_messages={0: message, 1: edited, 2: opaque})
            lines = stderr.getvalue().splitlines()
            self.assertEqual(len(lines), 3)
            label = ('no se puede retener el directorio protegido' if language == 'spanish'
                     else owned.canonical)
            self.assertIn(label, lines[0])
            self.assertIn('owner edited?{literal}', lines[1])
            self.assertIn(owned.canonical, lines[2])
        self.assertEqual(calls, ['', ''])
        self.assertEqual(error.args, ('owner edited\n{literal}',))



KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.reprose_engine.discovery_roots',
                 'kaizen_components.reprose_engine.database.campaigns',
                 'kaizen_components.manage.engine_service'],
}
