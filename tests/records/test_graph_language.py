"""Graph human errors project owned text; graph evidence and all effects remain canonical."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import copy
import io
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components import message_display as display, paths
from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.graph.knowledge import build, configuration, page, project, publish, reads, relationship_contract, store, typescript
from kaizen_components.manage import graph_service
from kaizen_components.output import emit
from kaizen_components.savmi import catalogue, runner


class GraphLanguageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))
        self.root = Path(__file__).resolve().parents[2] / 'work' / 'graph_language_uncreated_fixture'
        self.leaf = SimpleNamespace(family='manage', area='graph', verb='search')

    def error(self, kind, operation, *args, **kwargs):
        with self.assertRaises(kind) as caught:
            operation(*args, **kwargs)
        return caught.exception

    def translated(self, error, canonical, fragment):
        self.assertEqual(str(error), canonical)
        with catalogue.using_language('english'):
            self.assertEqual(display.render_error(error), canonical)
        with catalogue.using_language('spanish'):
            self.assertIn(fragment, display.render_error(error))
        self.assertEqual(json.loads(json.dumps({'error': str(error)}))['error'], canonical)

    def action(self, denied, canonical, fragment):
        self.assertEqual(denied.fields['required_action'], canonical)
        with catalogue.using_language('spanish'):
            self.assertIn(fragment, render_denial(denied)['required_action'])
        self.assertEqual(denied.fields['required_action'], canonical)

    def test_source_policy_shapes_and_numeric_bounds_keep_canonical_settings(self):
        base = {'knowledge_graph.source_policy.excluded_names': '', 'knowledge_graph.source_policy.excluded_paths': ''}
        for name, expected in (('excluded_names', 'literal component names'), ('excluded_paths', 'canonical root-relative paths using / separators')):
            values = {**base, 'knowledge_graph.source_policy.' + name: ' ../owner'}
            with patch.object(configuration.configuration_settings, 'boolean', return_value=True), \
                    patch.object(configuration.configuration_settings, 'source', return_value=self.root / 'configuration.toml'):
                denied = self.error(KaizenDenied, configuration.source_policy, values=values)
            setting = 'knowledge_graph.source_policy.' + name
            self.action(denied, f'declare `{setting}` as a string with one of {expected} per nonblank line, without surrounding whitespace', 'declara')
            self.assertEqual(denied.fields['setting'], setting)
            self.assertEqual(denied.fields['value'], ' ../owner')
        numbers = {configuration.key(name): 2 for name in configuration.NUMBERS}
        numbers[configuration.key('walk_depth')] = 3
        with patch.object(configuration.configuration_settings, 'snapshot', return_value={}), \
                patch.object(configuration.configuration_settings, 'integers', return_value=numbers), \
                patch.object(configuration.configuration_settings, 'boolean', return_value=True), \
                patch.object(configuration.configuration_settings, 'source', return_value=self.root / 'configuration.toml'), \
                patch.object(configuration, 'source_policy', return_value={}):
            denied = self.error(KaizenDenied, configuration.settings)
        self.action(denied, 'declare `knowledge_graph.walk_depth` at or below `knowledge_graph.walk_depth_limit` in configuration.toml', 'menor o igual')

    def test_project_admission_reasons_and_repository_spelling_are_owned(self):
        denied = self.error(KaizenDenied, project.select, '', self.root)
        self.action(denied, 'name an existing project directory after --repository', 'directorio de proyecto')
        with catalogue.using_language('spanish'):
            self.assertEqual(render_denial(denied)['reason'], 'la ruta del repositorio está vacía')
            self.assertIn(catalogue.surface_flag('--repository'), render_denial(denied)['required_action'])
        with patch.object(Path, 'is_dir', return_value=False):
            missing = self.error(KaizenDenied, project.identify, self.root)
        self.action(missing, 'name an existing project directory', 'directorio de proyecto')
        with patch.object(project, 'declared_roots', return_value=[('KAIZEN', self.root / 'inside')]):
            outside = self.error(KaizenDenied, project.placement, self.root)
        self.action(outside, 'move the repository under one of the roots named, or declare a root that holds it', 'raíces indicadas')
        self.assertEqual(outside.fields['roots'], ['KAIZEN'])

    def test_error_capture_preserves_original_format_conversion_once_and_opaque_os_paths(self):
        calls = []

        class Formatted(ValueError):
            def __format__(self, spec):
                calls.append(spec)
                return 'Owner {ñ}'

        captured = project.error_capture(Formatted('different str'))
        self.assertEqual(captured.canonical, 'Formatted: Owner {ñ}')
        self.assertIsNone(captured.message)
        self.assertEqual(calls, [''])
        os_error = OSError(13, 'Owner denied {ñ}', str(self.root / 'owner.txt'))
        with patch.object(project, 'shown', return_value='work/owner.txt'):
            opaque = project.error_capture(os_error)
        self.assertEqual(opaque.canonical, 'PermissionError: [Errno 13] Owner denied {ñ}: work/owner.txt')
        self.assertIsNone(opaque.message)

    def test_publication_bridge_clips_owned_reason_after_language_selection(self):
        owned = display.exception(ValueError, 'runtime.savmi.planning.text_required', field='ñ' * 400)
        selected = Mock()
        selected.repository_flag.return_value = ''
        selected.facts.return_value = {'checkout_id': 'owner-id'}
        failure = SimpleNamespace(error=owned, step='page rendering', outcome='no live artifact was touched', consistent=True, recovery=[])
        denied = graph_service.publication_failed(selected, failure)
        canonical = ('ValueError: ' + str(owned))[:300]
        self.assertEqual(denied.fields['reason'], canonical)
        with catalogue.using_language('spanish'):
            self.assertEqual(render_denial(denied)['reason'], ('ValueError: ' + display.render_error(owned))[:300])
        self.assertEqual(len(denied.fields['reason']), 300)
        self.assertEqual(denied.fields['outcome'], failure.outcome)
        denied.fields['reason'] = 'Owner changed'
        with catalogue.using_language('spanish'):
            self.assertEqual(render_denial(denied)['reason'], 'Owner changed')

    def test_build_source_and_lock_failures_precede_extraction_or_filesystem_effects(self):
        with patch.object(build, 'worktree_revision', side_effect=OSError('Owner source')):
            denied = self.error(KaizenDenied, build.extract, self.root, [], None)
        self.action(denied, 'restore access to the named source or wait for filesystem changes to finish, then retry; the previous graph remains in place', 'grafo anterior permanece')
        with patch.object(build, 'worktree_revision', return_value=([], {}, {'collection': {'consistent': False}}, {})), \
                patch.object(build, 'Revision') as revision:
            denied = self.error(KaizenDenied, build.extract, self.root, [], None)
        revision.assert_not_called()
        self.action(denied, 'restore access to the named source files and wait for writes to finish, then retry; the previous graph remains in place', 'escrituras')
        authority = Mock()
        authority.acquire_process_lock.side_effect = OSError('Owner lock')
        with patch.object(build, 'WorkspacePathAuthority', return_value=authority):
            denied = self.error(KaizenDenied, build.acquire_lock, self.root)
        self.action(denied, 'wait for the running build to finish and retry', 'construcción en curso')
        authority.close.assert_called_once_with()

    def build_failure(self, *, retained=None, reloaded=None, publication_error=None):
        data = {'built': 'owner-stamp'}
        identity = {'head': None, 'dirty': False, 'input_sha256': 'owner-hash'}
        with ExitStack() as stack:
            stack.enter_context(patch.object(Path, 'mkdir'))
            stack.enter_context(patch.object(build, 'acquire_lock', return_value=(Mock(), Mock())))
            stack.enter_context(patch.object(build, 'clean_staging', return_value=([], [])))
            stack.enter_context(patch.object(build, 'release_lock', return_value=[]))
            stack.enter_context(patch.object(build.retained_history, 'load', return_value=retained))
            stack.enter_context(patch.object(build.optional_history, 'probe', return_value={'available': False}))
            stack.enter_context(patch.object(build, 'compiler_status', return_value={'available': False, 'reason': None}))
            stack.enter_context(patch.object(build, 'extract', return_value=([], [], identity)))
            stack.enter_context(patch.object(build, 'assemble', return_value=data))
            stack.enter_context(patch.object(build.retained_history, 'merge', return_value=(data, [])))
            stack.enter_context(patch.object(build.store, 'write_candidate'))
            stack.enter_context(patch.object(build.store, 'open_readonly', return_value=Mock()))
            stack.enter_context(patch.object(build.store, 'load_payload', return_value=data if reloaded is None else reloaded))
            stack.enter_context(patch.object(build.store, 'counts', return_value={}))
            publisher = stack.enter_context(patch.object(build, 'publish', side_effect=publication_error))
            stack.enter_context(patch.object(build, 'stored_path', side_effect=lambda path: path.name))
            error = self.error(Exception, build.run, self.root, 'rebuild', {'history_commits': 2}, self.root / 'store', self.root / 'page',
                               self.root / 'stage', project={'checkout_id': 'owner'})
            return error, publisher.call_count

    def test_build_mismatch_reload_and_busy_remedies_preserve_canonical_data(self):
        mismatch, calls = self.build_failure(retained=({'project': {'checkout_id': 'other'}}, []))
        self.assertIsInstance(mismatch, KaizenDenied)
        self.assertEqual(calls, 0)
        self.action(mismatch, "restore the selected folder's own graph store before rebuilding", 'restaura el almacén')
        with catalogue.using_language('spanish'):
            self.assertIn('otra copia de trabajo', render_denial(mismatch)['reason'])
        reload_error, calls = self.build_failure(reloaded={'owner': 'changed'})
        self.assertEqual(calls, 0)
        self.translated(reload_error, 'the candidate store did not reload to the payload it was written from', 'almacén candidato')
        busy, calls = self.build_failure(publication_error=store.StoreBusy('Owner busy {ñ}'))
        self.assertEqual(calls, 1)
        self.action(busy, 'close every process reading the store and retry; the earlier store is still in place', 'almacén anterior permanece')
        self.assertEqual(busy.fields['reason'], 'Owner busy {ñ}')

    def test_page_validation_errors_are_owned_before_any_write(self):
        with patch.object(Path, 'glob', return_value=[]):
            error = self.error(RuntimeError, page.view_script)
        self.assertIn('view files [] differ', str(error))
        with catalogue.using_language('spanish'):
            self.assertIn('archivos de vista', display.render_error(error))
        for raw, expected in ((b'missing', 'page.element'),
                              ((page.DATA_OPEN + '{"owner":1}</script></html>').encode(), 'page.payload')):
            with patch.object(Path, 'read_bytes', return_value=raw):
                error = self.error(RuntimeError, page.verify_page, self.root, {})
            self.assertEqual(error._kaizen_message.key, 'runtime.manage.graph.' + expected)
        with patch.object(page, 'validate_payload'), patch.object(Path, 'read_text', return_value='missing'), \
                patch.object(Path, 'write_bytes') as write:
            error = self.error(RuntimeError, page.render_page, {}, self.root)
        self.translated(error, 'the template must carry each marker exactly once, in order', 'cada marcador exactamente una vez')
        write.assert_not_called()

    def test_relationship_checks_preserve_eight_types_and_canonical_failures(self):
        base = {'snapshot': {'relationship_version': 1}, 'nodes': [{'id': 'owner', 'kind': 'file', 'parent': None}], 'edges': [], 'stats': {}, 'revisions': []}
        variants = []
        for target, update, english in (
            ('snapshot', {'relationship_version': 0}, 'relationship version does not match'),
            ('node', {'kind': 'wrong'}, 'source node kind or containment does not match'),
            ('node', {'text': [{'kind': 'wrong'}]}, 'historical node variants must describe source kinds'),
            ('node', {'un': [['wrong']]}, 'unresolved sites must describe calls'),
            ('stats', {'types': {'wrong': 1}}, 'relationship accounting must describe calls'),
            ('stats', {'nodes': {'wrong': 1}}, 'node accounting must describe source kinds'),
        ):
            value = copy.deepcopy(base)
            (value['nodes'][0] if target == 'node' else value[target]).update(update)
            variants.append((value, english))
        for status, sites, english in (('wrong', [], 'relationships must be static calls between source nodes'),
                                        ('resolved', [], 'call evidence sites must be resolved or candidate')):
            value = copy.deepcopy(base)
            value['edges'] = [{'type': 'calls', 'ev': 'static', 'st': status, 's': 'owner', 't': 'owner', 'sites': sites}]
            variants.append((value, english))
        for value, english in variants:
            before = copy.deepcopy(value)
            error = self.error(relationship_contract.ContractMismatch, relationship_contract.validate_payload, value)
            self.assertEqual(error.args, (english,))
            with catalogue.using_language('spanish'):
                self.assertNotEqual(display.render_error(error), english)
            self.assertEqual(value, before)

    def test_store_sidecar_is_owned_and_sqlite_complaint_remains_opaque(self):
        with patch.object(Path, 'exists', return_value=True), patch.object(store, 'open_readonly') as connect:
            verdict = store._verify_capture(self.root / 'candidate')
            canonical = store.verify(self.root / 'candidate')
        connect.assert_not_called()
        self.assertEqual(canonical, 'sidecar candidate-journal present')
        self.assertEqual(verdict.canonical, canonical)
        with patch.object(Path, 'is_file', return_value=False), patch.object(store, '_verify_capture', return_value=verdict):
            error = self.error(RuntimeError, store.prepare, self.root / 'candidate', self.root / 'target')
        self.translated(error, 'candidate store failed its integrity check: ' + canonical, 'archivo auxiliar')
        conn = Mock()
        conn.execute.return_value.fetchone.return_value = ['Owner SQLite {ñ}']
        with patch.object(Path, 'exists', return_value=False), patch.object(store, 'open_readonly', return_value=conn):
            opaque = store._verify_capture(self.root)
        self.assertIsNone(opaque.message)
        self.assertEqual(opaque.canonical, 'Owner SQLite {ñ}')
        conn.close.assert_called_once_with()
        with patch.object(Path, 'is_file', return_value=False), patch.object(store, '_verify_capture', return_value=opaque):
            error = self.error(RuntimeError, store.prepare, self.root / 'candidate', self.root / 'target')
        with catalogue.using_language('spanish'):
            self.assertTrue(display.render_error(error).endswith('Owner SQLite {ñ}'))

    def test_publication_recovery_exhaustion_and_digest_errors_are_owned(self):
        def mkdir(path, *args, **kwargs):
            if path != self.root:
                raise FileExistsError('Owner collision')
        with patch.object(Path, 'mkdir', mkdir):
            error = self.error(FileExistsError, publish.new_directory, self.root)
        with catalogue.using_language('spanish'):
            self.assertIn('directorio de recuperación disponible', display.render_error(error))
        with patch.object(publish, 'file_sha256', return_value='changed'):
            error = self.error(ValueError, publish.checked, self.root, 'original', 'store')
        self.translated(error, "the live store's digest differs from the one it was published with", 'resumen de «store» en uso')

    def test_publication_owned_labels_translate_only_at_declared_callsites(self):
        for label, spanish in (('store', 'almacén'), ('page', 'página')):
            registration = {label + '_sha256': 'original'}
            recovery = Mock()
            recovery.remove.return_value = []
            def failed(step, error, *args):
                return publish.PublicationFailed(step, error, 'Canonical outcome')
            with patch.object(publish, 'prepare', return_value=(None, {}, 'text', None, recovery, {})), \
                    patch.object(publish.os, 'replace'), patch.object(Path, 'mkdir'), \
                    patch.object(publish, 'file_sha256', return_value='changed'), \
                    patch.object(publish, 'rolled_back', side_effect=failed):
                error = self.error(publish.PublicationFailed, publish.publish,
                                   self.root / 'candidate' if label == 'store' else None,
                                   self.root / 'page_candidate' if label == 'page' else None,
                                   self.root / 'store', self.root / 'page', None, registration)
            self.translated(error.error, f"the live {label}'s digest differs from the one it was published with",
                            '«' + spanish + '»')

    def test_recovery_default_strings_and_store_busy_composite_preserve_order(self):
        recovery = publish.Recovery(self.root)
        recovery.path = self.root / 'kept'
        with patch.object(Path, 'exists', return_value=True), patch.object(Path, 'iterdir', return_value=[recovery.path / 'copy']), \
                patch.object(Path, 'unlink', side_effect=OSError('Owner cleanup {ñ}')):
            canonical = recovery.remove()
            owned = recovery.remove(owned=True)
        self.assertEqual([value.canonical for value in owned], canonical)
        fake = Mock()
        fake.remove.return_value = owned
        with patch.object(publish, 'prepare', return_value=(None, {}, 'text', None, fake, {})), \
                patch.object(publish.os, 'replace', side_effect=OSError('Owner rename')):
            error = self.error(store.StoreBusy, publish.publish, self.root / 'candidate', None, self.root / 'store', self.root / 'page', None, {})
        self.assertEqual(str(error), 'OSError: Owner rename; ' + canonical[0])
        fake.remove.assert_called_once_with(owned=True)
        with catalogue.using_language('spanish'):
            rendered = display.render_error(error)
        self.assertTrue(rendered.startswith('OSError: Owner rename; no se eliminó la copia'))
        self.assertIn('Owner cleanup {ñ}', rendered)
        denied, _ = self.build_failure(publication_error=error)
        self.assertEqual(denied.fields['reason'], str(error))
        with catalogue.using_language('spanish'):
            self.assertEqual(render_denial(denied)['reason'], rendered)
        with patch.object(Path, 'exists', return_value=True), patch.object(Path, 'iterdir', return_value=[]), \
                patch.object(Path, 'rmdir', side_effect=OSError('Owner directory')):
            directory = recovery.remove(owned=True)
        with catalogue.using_language('spanish'):
            self.assertIn('no se eliminó el directorio', display.render(directory[0]))
        self.assertTrue(directory[0].canonical.endswith('OSError: Owner directory'))

    def test_typescript_surviving_exchange_error_is_owned_without_child_process(self):
        bridge = typescript.TypeScriptBridge(self.root, self.root / 'bridge')
        revision = SimpleNamespace(paths=['src.ts'], parsed={'src.ts'}, blobs={'src.ts': b'owner'})
        with patch.object(typescript, 'configurations', return_value=['tsconfig.json']), \
                patch.object(typescript, 'unread_configurations', return_value=[]), \
                patch.object(Path, 'mkdir'), patch.object(Path, 'write_text'), \
                patch.object(Path, 'read_text', return_value='{}'), patch.object(Path, 'exists', return_value=True), \
                patch.object(Path, 'unlink') as unlink, patch.object(typescript.subprocess, 'run', return_value=SimpleNamespace(returncode=0)) as process:
            error = self.error(RuntimeError, bridge, revision)
        self.translated(error, f'exchange file survived {paths.shown_path(self.root / "bridge" / "ts_input.json")}', 'archivo de intercambio sigue presente')
        process.assert_called_once()
        unlink.assert_called_once()

    def test_real_search_revision_denial_projects_human_and_keeps_json(self):
        selected = SimpleNamespace(root=self.root)
        settings = {'rows_limit': 10}
        for as_json in (False, True):
            output = io.StringIO()
            argv = ['manage', 'graph', 'search', '--query', 'Owner', '--revision', '9'] + (['--output_json'] if as_json else [])
            conn = Mock()
            with catalogue.using_language('spanish'), redirect_stderr(output), \
                    patch.object(runner, '_resolve_service', return_value=lambda leaf, options: graph_service.search(leaf, options, settings, selected)), \
                    patch.object(graph_service, 'located', return_value=(conn, {'path': 'opaque-store'})), \
                    patch.object(store, 'require_contract'), patch.object(reads, 'revision_rows', return_value=[{'rev': 1}]), \
                    patch.object(reads, 'node') as node:
                self.assertEqual(runner.savmi_main(argv), 2)
            node.assert_not_called()
            conn.close.assert_called_once_with()
            if as_json:
                self.assertEqual(json.loads(output.getvalue())['reason'], 'revision 9 is not held; the store holds revisions 1 to 1')
            else:
                self.assertIn('no se conserva la revisión 9', output.getvalue())

    def test_revision_adapter_uses_str_once_and_graph_readout_stays_canonical(self):
        calls = []
        class Opaque(Exception):
            def __str__(self):
                calls.append('str')
                return 'Owner revision'
            def __format__(self, spec):
                raise AssertionError('unexpected formatting')
        denied = graph_service.revision_absent(7, Opaque())
        self.assertEqual(calls, ['str'])
        self.assertEqual(denied.fields['reason'], 'Owner revision')
        payload = {'status': 'OK', 'text': 'Owner canonical graph readout {ñ}', 'history': {'detail': 'stored English evidence'}}
        before = copy.deepcopy(payload)
        for language in ('english', 'spanish'):
            with catalogue.using_language(language), redirect_stdout(io.StringIO()) as output:
                emit(payload)
            self.assertIn(f"text: {payload['text']}\n", output.getvalue())
        self.assertEqual(payload, before)


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.message_display', 'kaizen_components.manage.graph_service',
                 'kaizen_components.graph.knowledge.configuration', 'kaizen_components.graph.knowledge.project',
                 'kaizen_components.graph.knowledge.build', 'kaizen_components.graph.knowledge.page',
                 'kaizen_components.graph.knowledge.publish', 'kaizen_components.graph.knowledge.reads',
                 'kaizen_components.graph.knowledge.relationship_contract', 'kaizen_components.graph.knowledge.store',
                 'kaizen_components.graph.knowledge.typescript'],
}
