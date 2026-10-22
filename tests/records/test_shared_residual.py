"""Shared refusal text translates without changing annotation or search filter behavior."""
import copy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.savmi import catalogue, search_filters, annotation_support
from kaizen_components.scope import service


class SharedResidualChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def denied(self, function, *args, **kwargs):
        with self.assertRaises(KaizenDenied) as caught:
            function(*args, **kwargs)
        return caught.exception

    def test_annotation_public_route_refuses_wrong_layer_before_write(self):
        leaf = SimpleNamespace(family='scope', area='annotation', verb='add')
        with patch.object(service, '_payload', return_value={'owning_layer': 'verify'}), \
                patch('kaizen_components.annotation_records.write_annotation') as write:
            error = self.denied(service._annotation, leaf, 'add', {})
        write.assert_not_called()
        before = copy.deepcopy(error.payload())
        self.assertEqual(before['required_action'], 'each family writes its own layer; use `verify annotation` to record a verify annotation')
        with catalogue.using_language('spanish'):
            shown = render_denial(error)['required_action']
            self.assertIn('verificar', shown)
            self.assertIn('anotación', shown)
        self.assertEqual(error.payload(), before)

    def test_arbitrary_layer_keeps_original_format_evaluation_and_opaque_text(self):
        calls = []

        class OwnerLayer:
            def __str__(self):
                calls.append('str')
                return 'owner'

            def __format__(self, specification):
                calls.append('format')
                return 'owner {ñ}'

        error = self.denied(annotation_support.own_layer_payload, SimpleNamespace(family='scope'), {'owning_layer': OwnerLayer()})
        self.assertEqual(calls, ['str', 'format', 'format'])
        with catalogue.using_language('spanish'):
            shown = render_denial(error)['required_action']
        self.assertEqual(shown.count('owner {ñ}'), 2)
        self.assertEqual(calls, ['str', 'format', 'format'])

    def test_annotation_query_conflict_translates_flags_without_reading_records(self):
        with patch('kaizen_components.annotation_records.search_annotations') as search:
            error = self.denied(service._annotation, SimpleNamespace(family='scope', area='annotation'), 'search',
                                {'--query': 'owner {ñ}', '--id': 'owner-id'})
        search.assert_not_called()
        before = copy.deepcopy(error.payload())
        self.assertEqual(before['required_action'], 'lexical --query cannot combine with a position; use --id and/or --match for positional retrieval')
        with catalogue.using_language('spanish'):
            self.assertIn(catalogue.surface_flag('--query'), render_denial(error)['required_action'])
            self.assertIn(catalogue.surface_flag('--match'), render_denial(error)['required_action'])
        self.assertEqual(error.payload(), before)

    def test_filter_refusal_keeps_machine_flags_and_successful_rows(self):
        report = {'status': 'OK', 'report': {'owner': 'ñ'}}
        error = self.denied(search_filters.read_filters, report, {'--query': 'owner'})
        self.assertEqual(error.fields['flags'], ['--query'])
        before = copy.deepcopy(error.payload())
        with catalogue.using_language('spanish'):
            self.assertIn('informe', render_denial(error)['required_action'])
            self.assertEqual(render_denial(error)['flags'], ['--query'])
            rows = search_filters.read_filters({'records': [{'body': 'Owner ñ'}, {'body': 'other'}]}, {'--query': 'owner'})
        self.assertEqual(error.payload(), before)
        self.assertEqual(rows, {'records': [{'body': 'Owner ñ'}], 'count': 1, 'filtered_from': 2})
        self.assertEqual(report, {'status': 'OK', 'report': {'owner': 'ñ'}})


KAIZEN_TEST_DECLARATIONS = {'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.savmi.annotation_support', 'kaizen_components.savmi.search_filters']}
