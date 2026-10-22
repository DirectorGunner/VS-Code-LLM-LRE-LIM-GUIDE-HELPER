"""Source projection refusals translate without changing analytical or hash results."""
import copy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.doctrine import discovery
from kaizen_components.doctrine import itemizer
from kaizen_components.doctrine import item_parsing as parsing
from kaizen_components.doctrine import definition_itemizer as definitions
from kaizen_components.doctrine import rule_itemizer as rules
from kaizen_components.doctrine import source_migration as migration
from kaizen_components.doctrine import vocabulary
from kaizen_components.doctrine.source_configuration import SourceConfiguration
from kaizen_components.manage import rules_service
from kaizen_components.savmi import catalogue


class ProjectionMessageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def denied(self, operation):
        with self.assertRaises(KaizenDenied) as caught:
            operation()
        return caught.exception

    def bilingual(self, denied, canonical, spanish, field='required_action'):
        before = copy.deepcopy(denied.payload())
        self.assertEqual(before[field], canonical)
        with catalogue.using_language('english'):
            self.assertEqual(render_denial(denied)[field], canonical)
        with catalogue.using_language('spanish'):
            self.assertIn(spanish, render_denial(denied)[field])
        self.assertEqual(json.loads(json.dumps(denied.payload())), before)

    def record(self, identity='DIC-001', **changes):
        return SimpleNamespace(metadata={'id': identity, 'data-semantic-key': 'owner.term', 'data-category': 'owner',
                                         'status': 'in-review'}, term='Owner ñ', category_label='owner', body='Owner meaning.', **changes)

    def test_actual_public_migration_projection_denial_precedes_transaction(self):
        config = SourceConfiguration('owner', ('guide',))
        doc = SimpleNamespace(path='guide/owner.md', raw=b'owner', text='owner', kind='rules', family='EXT')
        with patch.object(rules_service, 'command_context', return_value=(Path('root'), config)), \
                patch.object(rules_service, '_payload', return_value={'request_id': 'owner', 'migrate_sources': [{'owner': True}]}), \
                patch.object(itemizer, 'read_documents', return_value=(doc,)), patch.object(itemizer, '_parse_rule_doc', return_value=([], [])), \
                patch.object(migration, 'write_tx') as transaction:
            denied = self.denied(lambda: rules_service._execute(SimpleNamespace(area='rules'), 'sync', {}))
        self.bilingual(denied, "restore the marked source's rule entries", 'entradas de reglas')
        self.assertEqual(denied.fields['source_doc'], doc.path)
        self.assertEqual(denied.fields['family'], 'EXT')
        transaction.assert_not_called()

    def test_discovery_unreadable_and_fixed_marker_errors_preserve_source_diagnostics(self):
        root = MagicMock()
        child = root.__truediv__.return_value
        child.glob.return_value = []
        child.read_bytes.return_value = b'\xff'
        denied = self.denied(lambda: discovery.read_documents(root))
        self.bilingual(denied, 'restore a readable UTF-8 source document', 'documento fuente legible')
        self.assertEqual(denied.fields['reason'], 'UnicodeDecodeError')
        self.assertEqual(denied.fields['source_doc'], 'setup/SETUP.md')
        child.read_bytes.return_value = b'owner'
        with patch.object(discovery, 'document_kind', return_value='definitions'):
            denied = self.denied(lambda: discovery.read_documents(root))
        self.bilingual(denied, 'fixed framework/setup sources require a rules document marker', 'marcador de documento de reglas', field='reason')

    def test_attribute_syntax_and_closed_categories_keep_machine_identifiers(self):
        denied = self.denied(lambda: parsing._status_attributes(' status=approved', item_id='EXT-001', source_doc='guide/ñ.md'))
        self.bilingual(denied, 'use at most one lowercase status="value" attribute', 'status="valor"')
        self.assertEqual(denied.fields['attribute'], 'status')
        denied = self.denied(lambda: vocabulary.normalize_categories(['owner']))
        self.bilingual(denied, 'use only the closed doctrine category vocabulary', 'vocabulario cerrado')
        self.assertEqual(denied.fields['unknown'], ['owner'])
        self.assertEqual(denied.fields['vocabulary'], list(vocabulary.DOCTRINE_CATEGORIES))
        denied = self.denied(lambda: rules._rule_categories({'data-categories': 'cli,'}, rule_id='EXT-001', source_doc='owner.md'))
        self.bilingual(denied, 'data-categories requires nonempty category names', 'nombres de categoría no vacíos', field='reason')

    def test_definition_identity_and_normative_refusals_preserve_analytical_predicate(self):
        record = self.record()
        with patch.object(definitions, 'parse_records', return_value=[record, record]):
            denied = self.denied(lambda: definitions._parse_definition_doc('owner', 'guide/owner.md'))
        self.bilingual(denied, 'give every definition a unique id, semantic key, and term', 'término únicos')
        self.assertEqual(denied.fields['definition_id'], 'DIC-001')
        record.body = 'Owner MUST remain exact.'
        with patch.object(definitions, 'parse_records', return_value=[record]):
            denied = self.denied(lambda: definitions._parse_definition_doc('owner', 'guide/owner.md'))
        self.bilingual(denied, 'move the normative behavior into a rule and leave the definition neutral', 'mantenga neutral')
        self.assertEqual(denied.fields['token'], 'MUST')

    def test_definition_graph_refusals_keep_canonical_reference_ids_and_cycle_order(self):
        row = {'id': 'DIC-001', 'source_doc': 'owner.md', 'definition_ids': ['DIC-002']}
        denied = self.denied(lambda: definitions._validate_and_hash_definitions([row], []))
        self.bilingual(denied, 'restore the referenced DIC entry or remove the stale reference', 'referencia obsoleta')
        self.assertEqual(denied.fields['reason'], 'dangling-definition-reference')
        self.assertEqual(denied.fields['definition_id'], 'DIC-002')
        other = {'id': 'DIC-002', 'source_doc': 'owner.md', 'definition_ids': ['DIC-001']}
        denied = self.denied(lambda: definitions._validate_and_hash_definitions([row, other], []))
        self.bilingual(denied, 'rewrite definitions so their DIC references are acyclic', 'no formen ciclos')
        self.assertEqual(denied.fields['cycle'], ['DIC-001', 'DIC-002', 'DIC-001'])

    def test_framework_failures_capture_opaque_title_once_and_preserve_numeric_contract(self):
        denied = self.denied(lambda: rules._parse_ks('## 1. Owner\n\nSentence.', 'framework.md'))
        self.bilingual(denied, 'restore exactly the six ordered numbered framework sections, one rule each, and no supplemental numbered section',
                       'seis secciones numeradas')
        self.assertEqual(denied.fields['expected_sections'], [1, 2, 3, 4, 5, 6])
        source = '\n\n'.join('## ' + str(index) + '. ' + ('Owner {ñ}' if index == 1 else 'Section') + '\n\n' +
                             ('- Owner list' if index == 1 else 'Owner sentence.') for index in range(1, 7))
        denied = self.denied(lambda: rules._parse_ks(source, 'framework.md'))
        self.bilingual(denied, "open framework section 'Owner {ñ}' with its rule sentence as the first paragraph, before any list, table, fence, or quote",
                       "marco 'Owner {ñ}'")
        self.assertEqual(denied.fields['section'], 'Owner {ñ}')
        self.assertEqual(denied.fields['first_paragraph'], '- Owner list')

    def test_valid_definition_rule_projection_and_hashes_are_language_independent(self):
        definition = self.record()
        rule = SimpleNamespace(metadata={'id': 'EXT-001', 'data-categories': 'cli', 'status': 'in-review'}, body='Owner ñ uses DIC-001.')
        values = []
        for language in ('english', 'spanish'):
            with catalogue.using_language(language), patch.object(definitions, 'parse_records', return_value=[definition]), \
                    patch.object(rules, 'parse_records', return_value=[rule]):
                defined = definitions._parse_definition_doc('owner', 'definitions.md')
                parsed, findings = rules._parse_markdown_rules('EXT', 'owner', 'rules.md')
                definitions._validate_and_hash_definitions(defined, parsed)
                values.append((defined, parsed, findings))
        self.assertEqual(values[0], values[1])
        self.assertEqual(values[0][0][0]['definition_text'], 'Owner meaning.')
        self.assertEqual(values[0][1][0]['rule_text'], 'Owner ñ uses DIC-001.')
        self.assertEqual(values[0][1][0]['definition_ids'], ('DIC-001',))
        self.assertEqual(len(values[0][0][0]['semantic_hash']), 64)
        self.assertEqual(len(values[0][1][0]['effective_semantic_hash']), 64)

    def test_review_findings_remain_canonical_retained_evidence(self):
        results = []
        for language in ('english', 'spanish'):
            findings = []
            with catalogue.using_language(language):
                state = parsing._review_status('EXT', {'status': 'approved'}, 'owner-hash',
                    item_id='EXT-001', source_doc='owner.md', findings=findings)
            results.append((state, findings))
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0][0], 'in-review')
        self.assertEqual(results[0][1][0]['detail'], 'approved item carries no approved-sha256; downgraded to in-review')

    def test_definition_reference_syntax_and_disabled_reference_keep_reason_codes(self):
        denied = self.denied(lambda: parsing._definition_references('Owner DIC-X.', owner_id='EXT-001', source_doc='owner.md'))
        self.bilingual(denied, 'use an exact DIC-### identifier', 'identificador DIC-### exacto')
        self.assertEqual(denied.fields['reason'], 'noncanonical-definition-identifier')
        document = SimpleNamespace(path='owner.md', raw=b'owner', text='owner', kind='definitions')
        rows = [{'id': 'DIC-001', 'source_doc': 'owner.md', 'semantic_key': 'owner.one', 'term': 'One', 'status': 'disabled', 'definition_ids': []},
                {'id': 'DIC-002', 'source_doc': 'owner.md', 'semantic_key': 'owner.two', 'term': 'Two', 'status': 'in-review', 'definition_ids': ['DIC-001']}]
        with patch.object(itemizer, 'read_documents', return_value=(document,)), patch.object(itemizer, '_parse_definition_doc', return_value=rows), \
                patch.object(itemizer, '_validate_and_hash_definitions'):
            denied = self.denied(lambda: itemizer.parse_doctrine_projection(Path('root')))
        self.bilingual(denied, 're-enable the definition or first remove every live reference to it', 'referencias activas')
        self.assertEqual(denied.fields['reason'], 'disabled-definition-in-active-use')
        self.assertEqual(denied.fields['references'], ['DIC-002 -> DIC-001'])


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.doctrine.discovery', 'kaizen_components.doctrine.itemizer',
                 'kaizen_components.doctrine.item_parsing', 'kaizen_components.doctrine.definition_itemizer',
                 'kaizen_components.doctrine.rule_itemizer', 'kaizen_components.doctrine.vocabulary'],
}
