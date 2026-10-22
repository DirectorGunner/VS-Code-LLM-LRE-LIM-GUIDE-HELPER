"""Public snapshot diagnostics preserve database evidence and opaque identifiers."""
from contextlib import redirect_stdout
import io
import json
from unittest import TestCase
from unittest.mock import Mock, patch

from kaizen_components import capability_snapshots as snapshots, message_display as display, model_catalog, model_catalog_reconcile
from kaizen_components.output import emit
from kaizen_components.paths import SOURCE_ROOT
from kaizen_components.savmi import catalogue


class SnapshotLanguageChecks(TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def failed_read(self, raw):
        with patch.object(snapshots, 'read_retry', return_value=[('owner ñ {id}', raw, None, 'stamp')]):
            with self.assertRaises(ValueError) as caught:
                snapshots.read_snapshots(str(SOURCE_ROOT))
        return caught.exception

    def test_invalid_and_non_object_json_keep_causes_args_and_engine_identity(self):
        for raw, marker in [('{', 'no es válido'), ('[]', 'no es un objeto')]:
            error = self.failed_read(raw)
            canonical = str(error)
            self.assertEqual(error.args, (canonical,))
            self.assertEqual(error.__cause__ is not None, raw == '{')
            with catalogue.using_language('spanish'):
                shown = display.render_error(error)
                self.assertIn(marker, shown)
                self.assertIn('owner ñ {id}', shown)
            self.assertEqual(str(error), canonical)
            with catalogue.using_language('english'):
                self.assertEqual(display.render_error(error), canonical)

    def test_schema_mismatch_precedes_snapshot_query_and_preserves_exception(self):
        connection = Mock()
        connection.execute.return_value.fetchone.return_value = None
        with patch.object(snapshots, 'read_retry', side_effect=lambda callback: callback(connection)):
            with self.assertRaises(RuntimeError) as caught:
                snapshots.read_snapshots(str(SOURCE_ROOT))
        self.assertEqual(connection.execute.call_count, 1)
        self.assertIn('schema_version', connection.execute.call_args.args[0])
        self.assertEqual(caught.exception.args, ('capability snapshot schema identity mismatch',))
        with catalogue.using_language('spanish'):
            self.assertIn('identidad del esquema', display.render_error(caught.exception))

    def test_occupied_write_preserves_sql_parameters_hash_and_refusal(self):
        connection = Mock()
        connection.execute.return_value.rowcount = 0
        value = {'owner': 'ñ {opaque}'}
        with patch.object(snapshots, 'write_tx', side_effect=lambda callback: callback(connection, 0)), \
                patch.object(snapshots, 'utc_text_hash', return_value='fixed_hash'):
            with self.assertRaises(ValueError) as caught:
                snapshots._upsert_snapshot(str(SOURCE_ROOT), 'engine', value, probed_at='fixed_stamp')
        self.assertEqual(connection.execute.call_count, 1)
        sql, parameters = connection.execute.call_args.args
        self.assertIn('ON CONFLICT(workspace_root, engine_id)', sql)
        self.assertEqual(parameters[1:], ('engine', '{"owner":"ñ {opaque}"}', None, 'fixed_stamp', 'fixed_hash'))
        self.assertEqual(caught.exception.args, ('a retained legacy test snapshot occupies this identity',))
        with catalogue.using_language('spanish'):
            self.assertIn('ocupa esta identidad', display.render_error(caught.exception))

    def test_actual_reconcile_projection_preserves_canonical_json_and_unknown_errors(self):
        owned = self.failed_read('{')
        for error, translated in [(owned, True), (ValueError(str(owned)), False)]:
            with patch.object(snapshots, 'read_snapshots', side_effect=error), \
                    patch.object(model_catalog, 'discover_target_descriptors') as discover:
                payload = model_catalog_reconcile.reconcile_catalog({'workspace_root': str(SOURCE_ROOT)})
            discover.assert_not_called()
            canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True)
            for language in ('english', 'spanish'):
                stream = io.StringIO()
                with catalogue.using_language(language), redirect_stdout(stream):
                    emit(payload)
                shown = stream.getvalue()
                self.assertIn('owner ñ {id}', shown)
                if language == 'spanish' and translated:
                    self.assertIn('no es válido', shown)
                else:
                    self.assertIn(str(error), shown)
                self.assertEqual(json.dumps(payload, ensure_ascii=False, sort_keys=True), canonical)

    def test_valid_snapshot_data_and_identifier_conversion_remain_opaque(self):
        rows = [('engine', '{"message":"owner ñ {opaque}"}', 'hash', 'stamp')]
        expected = {'engine': {'snapshot': {'message': 'owner ñ {opaque}'}, 'endpoint_config_hash': 'hash', 'probed_at': 'stamp'}}
        for language in ('english', 'spanish'):
            with catalogue.using_language(language), patch.object(snapshots, 'read_retry', return_value=rows):
                self.assertEqual(snapshots.read_snapshots(str(SOURCE_ROOT)), expected)


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.capability_snapshots', 'kaizen_components.model_catalog',
                 'kaizen_components.model_catalog_reconcile'],
}
