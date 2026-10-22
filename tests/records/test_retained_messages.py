"""Retained-row integrity errors localize through the public graph denial without storage effects."""
import copy
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components import retained_test_rows as rows
from kaizen_components.denial_display import render_denial
from kaizen_components.graph.knowledge import publish
from kaizen_components.manage import graph_service
from kaizen_components.message_display import render_error
from kaizen_components.savmi import catalogue
from kaizen_components.test_data_contract import TestDataError


class RetainedMessageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def refused(self, snapshots):
        source, replacement = Mock(), Mock()
        with patch.object(rows, 'snapshot_test_rows', side_effect=snapshots):
            with self.assertRaises(TestDataError) as caught:
                rows.preserve_test_rows(source, replacement)
        return caught.exception, source, replacement

    def test_existing_conflict_refuses_before_copy_and_preserves_canonical_error(self):
        error, source, replacement = self.refused([(('source {ñ}',),), (('other',),)])
        canonical = 'replacement shard already contains different retained test rows'
        self.assertEqual(error.args, (canonical,))
        source.execute.assert_not_called()
        replacement.execute.assert_not_called()
        with catalogue.using_language('english'):
            self.assertEqual(render_error(error), canonical)
        with catalogue.using_language('spanish'):
            self.assertEqual(render_error(error), 'el fragmento de reemplazo ya contiene filas de prueba retenidas diferentes')
            self.assertEqual(render_error(TestDataError(canonical)), canonical)

    def test_post_copy_mismatch_preserves_transaction_sequence_and_opaque_rows(self):
        source_row = ('opaque {ñ}',)
        error, source, replacement = self.refused([(source_row,), (), (('changed',),)])
        self.assertEqual(str(error), 'replacement shard did not preserve retained test rows exactly')
        self.assertEqual(replacement.execute.call_args_list[0].args, ('BEGIN IMMEDIATE',))
        self.assertEqual(replacement.execute.call_args_list[1].args, (rows._INSERT_TEST_SQL, source_row))
        self.assertEqual(replacement.execute.call_args_list[2].args, ('COMMIT',))
        source.execute.assert_not_called()
        with catalogue.using_language('spanish'):
            self.assertIn('no conservó exactamente', render_error(error))

    def test_fingerprint_mismatch_is_owned_without_changing_snapshot_values(self):
        snapshot = (tuple(range(13)),)
        with patch.object(rows, 'snapshot_test_rows', return_value=snapshot), \
                patch.object(rows, 'test_rows_fingerprint', side_effect=[{'hash': 'a'}, {'hash': 'b'}]):
            with self.assertRaises(TestDataError) as caught:
                rows.preserve_test_rows(Mock(), Mock())
        self.assertEqual(caught.exception.args, ('replacement shard did not preserve retained test rows exactly',))
        with catalogue.using_language('spanish'):
            self.assertIn('filas de prueba retenidas', render_error(caught.exception))

    def test_success_returns_exact_fingerprint_in_both_languages_without_copy(self):
        snapshot = (tuple(range(13)),)
        expected = rows.test_rows_fingerprint(snapshot)
        for language in ('english', 'spanish'):
            source, replacement = Mock(), Mock()
            with catalogue.using_language(language), patch.object(rows, 'snapshot_test_rows', return_value=snapshot):
                self.assertEqual(rows.preserve_test_rows(source, replacement), expected)
            source.execute.assert_not_called()
            replacement.execute.assert_not_called()

    def test_actual_publication_wrapper_renders_owned_reason_and_keeps_json_and_foreign_text(self):
        error, _, _ = self.refused([(('source',),), (('other',),)])
        selected = SimpleNamespace(facts=lambda: {'root': 'owner {ñ}'})
        with patch.object(graph_service, '_repository_flag', return_value=''):
            failure = publish.PublicationFailed(publish.STEPS[2], error, publish.UNTOUCHED)
            denied = graph_service.publication_failed(selected, failure)
        before = copy.deepcopy(denied.payload())
        self.assertEqual(before['reason'], 'TestDataError: ' + str(error))
        with catalogue.using_language('spanish'):
            self.assertIn('filas de prueba retenidas diferentes', render_denial(denied)['reason'])
            with patch.object(graph_service, '_repository_flag', return_value=''):
                opaque = graph_service.publication_failed(selected, publish.PublicationFailed(
                    publish.STEPS[2], TestDataError(str(error)), publish.UNTOUCHED))
            self.assertEqual(render_denial(opaque)['reason'], 'TestDataError: ' + str(error))
        self.assertEqual(json.loads(json.dumps(denied.payload())), before)
        self.assertEqual(denied.code, 'DENIED_GRAPH_PUBLICATION_FAILED')


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.retained_test_rows', 'kaizen_components.manage.graph_service'],
}
