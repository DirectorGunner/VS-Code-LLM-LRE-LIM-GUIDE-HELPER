"""Model catalogue display translates explicit ownership while preserving snapshot evidence."""
import copy
import io
import json
import os
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components import model_catalog as catalog, model_catalog_reconcile as reconcile, paths
from kaizen_components.manage import service
from kaizen_components.message_display import render_error
from kaizen_components.payload_display import render_payload
from kaizen_components.savmi import catalogue, runner


class ModelCatalogLanguageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))
        self.root = Path(os.environ['KAIZEN_TEST_FIXTURE_ROOT']) / 'model_catalog_language'
        self.args = {'workspace_root': str(self.root), 'action': 'check'}

    def _read_boundary(self, stack, *, descriptors=None, failure=None):
        stack.enter_context(patch.object(reconcile.capability_snapshots, 'read_snapshots', return_value={}))
        stack.enter_context(patch.object(reconcile, 'now', return_value='2026-10-02T00:00:00+00:00'))
        if failure is not None:
            stack.enter_context(patch.object(catalog, 'discover_target_descriptors', side_effect=failure))
        elif descriptors is not None:
            stack.enter_context(patch.object(catalog, 'discover_target_descriptors', return_value=descriptors))
        return stack.enter_context(patch.object(reconcile.capability_snapshots, 'upsert_provider_target_snapshot'))

    def test_public_register_human_and_json_keep_original_denial_semantics(self):
        observed = []
        for language in ('english', 'spanish'):
            for structured in (False, True):
                stream = io.StringIO()
                with ExitStack() as stack:
                    stack.enter_context(catalogue.using_language(language))
                    writes = self._read_boundary(stack)
                    stack.enter_context(patch.dict(os.environ, {'DEVROOT': 'relative-only'}))
                    stack.enter_context(patch.object(service, '_payload', return_value=dict(self.args)))
                    stack.enter_context(patch.object(paths, 'declared_path_value', side_effect=lambda value, **kw: value))
                    stack.enter_context(redirect_stdout(stream))
                    args = ['manage', 'model', 'register'] + (['--output_json'] if structured else [])
                    self.assertEqual(runner.savmi_main(args), 0)
                    writes.assert_not_called()
                if structured:
                    result = json.loads(stream.getvalue())
                    observed.append(result)
                    self.assertEqual(result['message'], 'DEVROOT must be absolute')
                    self.assertEqual(result['code'], 'DENIED_MODEL_CATALOG_RECONCILE')
                else:
                    self.assertIn('DEVROOT debe ser una ruta absoluta' if language == 'spanish' else 'DEVROOT must be absolute', stream.getvalue())
        self.assertEqual({key: value for key, value in observed[0].items() if key != 'required_action'},
                         {key: value for key, value in observed[1].items() if key != 'required_action'})
        self.assertEqual([result['required_action'] for result in observed],
                         [catalogue.ENGLISH_PACK['runtime.core.required_action.run_verify_database_check_integrity'],
                          'ejecuta `verify database check` con integridad, verifica la ubicación física del modelo '
                          'seleccionado y reintenta'])

    def test_path_capture_is_formatted_once_and_remains_opaque(self):
        class ObservedPath:
            calls = 0

            def __format__(self, spec):
                self.calls += 1
                return 'owned {path} ñ'

        value = ObservedPath()
        with patch.object(catalog, '_is_reparse', return_value=True):
            with self.assertRaises(catalog.CatalogError) as caught:
                catalog._physical_dir(value)
        self.assertEqual(value.calls, 1)
        self.assertEqual(caught.exception.args, ('not a physical directory: owned {path} ñ',))
        for language in ('english', 'spanish', 'english'):
            with catalogue.using_language(language):
                shown = render_error(caught.exception)
            self.assertIn('owned {path} ñ', shown)
            self.assertEqual(shown.startswith('no es un directorio físico'), language == 'spanish')
        self.assertEqual(value.calls, 1)

    def test_json_shape_and_size_failures_keep_paths_and_do_not_read_oversized_bytes(self):
        path = self.root / 'opaque {ñ}.json'
        for size, payload, english, spanish in (
                (catalog._MAX_JSON_BYTES + 1, '{}', 'JSON file is outside the bounded size', 'el tamaño del archivo JSON'),
                (3, '[]', 'JSON root is not an object', 'la raíz del JSON')):
            physical = Mock()
            physical.stat.return_value = SimpleNamespace(st_size=size)
            physical.read_text.return_value = payload
            with patch.object(catalog, '_physical_file', return_value=physical):
                with self.assertRaises(catalog.CatalogError) as caught:
                    catalog._read_json(path)
            self.assertEqual(str(caught.exception), english + ': ' + paths.shown_path(path))
            if size > catalog._MAX_JSON_BYTES:
                physical.read_text.assert_not_called()
            with catalogue.using_language('spanish'):
                self.assertIn(spanish, render_error(caught.exception))
                self.assertIn(paths.shown_path(path), render_error(caught.exception))

    def test_file_limit_formats_limit_before_root_without_walking_further(self):
        entry = Mock(path=str(self.root / 'one.gguf'))
        entry.is_dir.return_value = False
        entry.is_file.return_value = True
        scan = Mock()
        context = Mock()
        context.__enter__ = Mock(return_value=[entry])
        context.__exit__ = Mock(return_value=False)
        scan.return_value = context
        with patch.object(Path, 'exists', return_value=True), patch.object(catalog, '_physical_dir', return_value=self.root), \
                patch.object(catalog.os, 'scandir', scan), patch.object(catalog, '_MAX_FILES', 0):
            with self.assertRaises(catalog.CatalogError) as caught:
                list(catalog._walk_files(self.root))
        self.assertEqual(str(caught.exception), 'catalog exceeds 0 files: ' + paths.shown_path(self.root))
        with catalogue.using_language('spanish'):
            self.assertEqual(render_error(caught.exception),
                             'el catálogo supera los 0 archivos: ' + paths.shown_path(self.root))
        self.assertEqual(scan.call_count, 1)

    def test_relink_missing_payload_path_corrects_human_guidance_only(self):
        args = {**self.args, 'action': 'relink', 'target_id': 'llama_cpp', 'model_id': 'opaque.gguf'}
        with ExitStack() as stack:
            writes = self._read_boundary(stack, descriptors={'llama-cpp': {'models': []}})
            result = reconcile.reconcile_catalog(args)
            writes.assert_not_called()
        self.assertEqual(result['message'], 'relink requires --path')
        for language in ('english', 'spanish'):
            with catalogue.using_language(language):
                shown = render_payload(result)['message']
                self.assertIn(catalogue.word('field.path'), shown)
                self.assertIn(catalogue.word('flag.input_json'), shown)
                self.assertNotIn('--path', shown)
        self.assertEqual(json.loads(json.dumps(result))['message'], 'relink requires --path')

    def test_returned_recovery_localizes_fields_choices_and_command_without_mutating_json(self):
        cases = [({}, 'workspace_root', 'raíz_del_espacio_de_trabajo'),
                 ({**self.args, 'action': 'wrong'}, 'check, relink or delete', 'comprobar, volver_a_vincular o eliminar'),
                 ({**self.args, 'action': 'relink'}, 'target_id', 'id_del_destino')]
        for args, english, spanish in cases:
            with patch.object(reconcile.capability_snapshots, 'read_snapshots') as read:
                result = reconcile.reconcile_catalog(args)
                read.assert_not_called()
            canonical = json.dumps(result, ensure_ascii=False, sort_keys=True)
            self.assertIn(english, result['required_action'])
            with catalogue.using_language('spanish'):
                self.assertIn(spanish, render_payload(result)['required_action'])
                self.assertIn(catalogue.word('flag.input_json'), render_payload(result)['required_action'])
            self.assertEqual(json.dumps(result, ensure_ascii=False, sort_keys=True), canonical)
        with ExitStack() as stack:
            self._read_boundary(stack, failure=OSError('opaque diagnostic'))
            result = reconcile.reconcile_catalog(self.args)
        with catalogue.using_language('spanish'):
            self.assertIn('verificar base_de_datos comprobar', render_payload(result)['required_action'])
        self.assertIn('verify database check', result['required_action'])

    def test_owned_message_clipping_and_opaque_diagnostics_remain_bounded(self):
        path = self.root / ('á' * 700)
        with patch.object(catalog, '_is_reparse', return_value=True):
            with self.assertRaises(catalog.CatalogError) as caught:
                catalog._physical_file(path)
        with ExitStack() as stack:
            writes = self._read_boundary(stack, failure=caught.exception)
            result = reconcile.reconcile_catalog(self.args)
            writes.assert_not_called()
        self.assertEqual(result['message'], str(caught.exception)[:512])
        self.assertEqual(len(result['message']), 512)
        with catalogue.using_language('spanish'):
            self.assertEqual(render_payload(result)['message'], render_error(caught.exception)[:512])
        opaque = OSError('provider {DEVROOT must be absolute} ñ' * 30)
        with ExitStack() as stack:
            self._read_boundary(stack, failure=opaque)
            result = reconcile.reconcile_catalog(self.args)
        with catalogue.using_language('spanish'):
            self.assertEqual(render_payload(result)['message'], str(opaque)[:512])
            result['message'] = 'owner replacement {ñ}'
            self.assertEqual(render_payload(result)['message'], result['message'])

    def test_success_preserves_snapshot_descriptors_and_opaque_availability(self):
        descriptor = {'models': [{'id': 'opaque.gguf', 'availability': {'message': 'The GGUF file is present.'}}]}
        snapshots = []
        for language in ('english', 'spanish'):
            with ExitStack() as stack:
                stack.enter_context(catalogue.using_language(language))
                writes = self._read_boundary(stack, descriptors={'llama-cpp': copy.deepcopy(descriptor)})
                stack.enter_context(patch.object(reconcile.capability_snapshots, 'provider_target_snapshot', side_effect=lambda value: copy.deepcopy(value)))
                result = reconcile.reconcile_catalog(self.args)
            self.assertEqual(result['status'], 'OK')
            self.assertEqual(result['models'], {'llama-cpp': 1})
            snapshots.append(writes.call_args.args[1])
        self.assertEqual(snapshots[0], snapshots[1])
        self.assertEqual(snapshots[0]['llama-cpp'], descriptor)


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.model_catalog', 'kaizen_components.model_catalog_reconcile'],
}
