"""Fresh authoring remedies localize without database, source publication or stored-text effects."""
from contextlib import redirect_stderr
import io
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.doctrine import authoring_context, authored_hashes, item_authoring, item_drafts
from kaizen_components.doctrine import item_layout, item_metadata, item_queries, item_references, item_store
from kaizen_components.savmi import catalogue, runner


class DoctrineAuthoringChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def _denied(self, operation):
        with self.assertRaises(KaizenDenied) as caught:
            operation()
        return caught.exception

    def _bilingual(self, operation, module, member, fragment):
        with catalogue.using_language('english'):
            english = self._denied(operation)
        with catalogue.using_language('spanish'):
            spanish = self._denied(operation)
        self.assertEqual(english.fields['required_action'], module.TEXT[member])
        self.assertIn(fragment, spanish.fields['required_action'])
        self.assertEqual(english.code, spanish.code)
        self.assertEqual(english.exit_code, spanish.exit_code)
        self.assertEqual({key: value for key, value in english.fields.items() if key != 'required_action'},
                         {key: value for key, value in spanish.fields.items() if key != 'required_action'})
        return spanish

    def test_create_edit_and_draft_shape_denials_precede_database_work(self):
        context = dict(kind='rule', document={}, path='docs/opaque.md', config=object(), root=Path('unused'))
        with patch.object(item_authoring, 'authoring_target'), patch.object(item_authoring, 'write_tx') as write:
            self._bilingual(lambda: item_authoring.create_item(None, **context), item_authoring, 'create', 'elemento nuevo')
            self._bilingual(lambda: item_authoring.edit_item({}, **context), item_authoring, 'edit', 'editar requiere')
            write.assert_not_called()
        with patch.object(item_drafts, 'creator_provenance') as provenance, patch.object(item_drafts, 'write_tx') as write:
            self._bilingual(lambda: item_drafts.prepare_draft_write({}, kind='rule', namespace_id='opaque', audience='project'),
                            item_drafts, 'shape', 'un request_id estable')
            provenance.assert_not_called()
            write.assert_not_called()

    def test_authoring_target_refusal_precedes_path_resolution(self):
        with patch.object(authoring_context, 'confined_path') as confined:
            with catalogue.using_language('english'):
                english = self._denied(lambda: authoring_context.authoring_target(Path('unused'), object(), 'opaque', {}, 'unknown'))
            with catalogue.using_language('spanish'):
                spanish = self._denied(lambda: authoring_context.authoring_target(Path('unused'), object(), 'opaque', {}, 'unknown'))
        self.assertEqual(english.code, 'DENIED_RULE_AUTHORING_TARGET')
        self.assertEqual(spanish.code, english.code)
        self.assertTrue(english.fields['required_action'].startswith('select a model-editable source'))
        self.assertIn('el modelo pueda editar', spanish.fields['required_action'])
        confined.assert_not_called()

    def test_strict_metadata_and_protection_validation_retains_fields(self):
        denied = self._bilingual(lambda: item_metadata.validate_item_metadata('rule', {'categories': ['opaque'], 'critical': 1}, scope='project'),
                                  item_metadata, 'metadata', 'metadatos de elemento admitidos')
        self.assertEqual(denied.fields['field'], 'critical')
        values = {'categories': ['opaque'], 'protection': {'kind': 'protected-path', 'prefixes': ['opaque/path']}}
        self._bilingual(lambda: item_metadata.validate_item_metadata('rule', values, scope='project'),
                        item_metadata, 'protection', 'reglas de máquina')
        self.assertEqual(values['protection']['prefixes'], ['opaque/path'])

    def test_assignment_and_layout_validation_keep_conflicting_identities(self):
        placement = json.dumps({'document_id': 'document {ñ}', 'display_id': 'R-1', 'order': 1})
        conn = SimpleNamespace(execute=Mock(return_value=[('first', placement), ('second', placement)]))
        denied = self._bilingual(lambda: item_metadata.validate_assignments(conn, 'opaque', 'project', r'R-\d+'),
                                  item_metadata, 'assignment', 'posición únicos')
        self.assertEqual(denied.fields['entity_id'], 'second')
        self.assertEqual(denied.fields['conflicting_entity_id'], 'first')
        self._bilingual(lambda: item_layout._assignments({'request_id': 'opaque', 'assignments': []}, 'order'),
                        item_layout, 'shape', 'revisiones esperadas exactas')

    def test_reference_rejections_preserve_target_and_graph_identity(self):
        identity = 'definition_' + 'a' * 64 + '_1'
        owner = {'namespace_id': 'left', 'audience': 'project'}
        target = {'entity_id': identity, 'namespace_id': 'right', 'audience': 'project', 'revision_sha256': 'b' * 64}
        denied = self._bilingual(lambda: item_references.resolve_references(owner, [{'entity_id': identity}], {'revision': target}, {identity: 'revision'}),
                                  item_references, 'namespace', 'espacio de nombres declarado')
        self.assertEqual(denied.fields['entity_id'], identity)
        target |= {'namespace_id': 'left', 'kind': 'definition', 'placement': {'display_id': 'Term'},
                   'metadata': {'references': [{'entity_id': identity}]}}
        denied = self._bilingual(lambda: item_references.verify_reference_graph({'revision': target}, {identity: 'revision'}),
                                  item_references, 'cycle', 'ciclo de dependencias')
        self.assertEqual(denied.fields['revision_ids'], ['revision'])

    def _revision(self):
        body, term = '  Exact é e\u0301\r\n\r\n{opaque}\r\n ', '  Term {ñ}  '
        metadata = {'semantic_key': 'opaque', 'category': 'technical', 'critical': True}
        placement = {'document_id': 'arbitrary', 'display_id': 'Term', 'order': 1}
        identity = 'definition_' + 'a' * 64 + '_1'
        envelope = authored_hashes.revision_envelope(entity_id=identity, kind='definition', body=body, term=term,
            metadata=metadata, placement=placement, predecessor=None)
        digest = authored_hashes.envelope_sha256(envelope)
        return {'id': 'revision_' + digest, 'entity_id': identity, 'kind': 'definition', 'namespace_id': 'opaque',
                'audience': 'project', 'body': body, 'term': term, 'metadata_json': json.dumps(metadata),
                'placement_json': json.dumps(placement), 'body_sha256': authored_hashes.body_sha256(body),
                'revision_sha256': digest, 'previous_revision_id': None, 'previous_sha256': None}

    def test_revision_readback_and_hashes_are_language_independent(self):
        raw = self._revision()
        cursor = SimpleNamespace(description=[(key,) for key in raw], fetchone=lambda: tuple(raw.values()))
        conn = SimpleNamespace(execute=Mock(return_value=cursor))
        answers = []
        with patch.object(item_store, 'include_import_origin'):
            for language in ('english', 'spanish'):
                with catalogue.using_language(language):
                    answers.append(item_store.read_revision(conn, raw['id']))
        self.assertEqual(answers[0], answers[1])
        for field in ('body', 'term', 'body_sha256', 'revision_sha256', 'id'):
            self.assertEqual(answers[0][field], raw[field])
        self.assertEqual(answers[0]['metadata']['critical'], True)
        raw['body_sha256'] = '0' * 64
        with patch.object(item_store, 'include_import_origin'):
            denied = self._bilingual(lambda: item_store.read_revision(conn, raw['id']), item_store, 'integrity', 'revisión de autoría intacta')
        self.assertEqual(denied.fields['revision_id'], raw['id'])

    def test_missing_revision_and_query_selectors_fail_without_mutation(self):
        conn = SimpleNamespace(execute=Mock(return_value=SimpleNamespace(fetchone=lambda: None)))
        denied = self._bilingual(lambda: item_store.read_revision(conn, 'revision {ñ}'), item_store, 'missing', 'revisión exacta existente')
        self.assertEqual(denied.fields['revision_id'], 'revision {ñ}')
        with patch.object(item_queries, 'read_retry') as read:
            self._bilingual(lambda: item_queries.search_items(namespace_id='opaque', kind='rule', limit=0), item_queries, 'query', 'entre 1 y 100')
            self._bilingual(lambda: item_queries.return_item(namespace_id='opaque', kind='rule', identifier=''), item_queries, 'selector', 'entidad o revisión exacta')
            read.assert_not_called()

    def test_document_recovery_renders_the_actual_active_flag(self):
        with patch.object(item_queries, 'read_retry') as read:
            for language in ('english', 'spanish'):
                with catalogue.using_language(language):
                    denied = self._denied(lambda: item_queries.return_document(namespace_id='opaque', kind='rule', document_id='x', state='draft'))
                    expected = catalogue.word('flag.document_id')
                self.assertIn(expected, denied.fields['required_action'])
                if language == 'english':
                    self.assertEqual(denied.fields['required_action'], item_queries.TEXT['document'])
                else:
                    self.assertIn('documento publicado', denied.fields['required_action'])
            read.assert_not_called()

    def test_custom_member_and_replacement_maps_remain_opaque_even_when_matching_defaults(self):
        modules = (item_authoring, item_metadata, item_drafts, item_layout, item_references, item_queries)
        with catalogue.using_language('spanish'):
            for module in modules:
                member = next(iter(module.TEXT))
                original = module.TEXT[member]
                with self.subTest(module=module.__name__), patch.object(module, 'TEXT', dict(module.TEXT)):
                    self.assertEqual(self._denied(lambda: module._deny(member)).fields['required_action'], original)
                with patch.dict(module.TEXT, {member: 'operator override {ñ}'}):
                    self.assertEqual(self._denied(lambda: module._deny(member)).fields['required_action'], 'operator override {ñ}')
            conn = SimpleNamespace(execute=Mock(return_value=SimpleNamespace(fetchone=lambda: None)))
            with patch.object(item_store, 'TEXT', dict(item_store.TEXT)):
                self.assertEqual(self._denied(lambda: item_store.read_revision(conn, 'x')).fields['required_action'], item_store.TEXT['missing'])
            with patch.dict(item_store.TEXT, {'missing': 'operator override {ñ}'}):
                self.assertEqual(self._denied(lambda: item_store.read_revision(conn, 'x')).fields['required_action'], 'operator override {ñ}')

    def test_actual_public_error_output_keeps_canonical_code_and_localizes_recovery(self):
        with catalogue.using_language('spanish'):
            denied = self._denied(lambda: item_metadata.validate_item_metadata('rule', {}, scope='project'))
        for structured in (False, True):
            stream = io.StringIO()
            with catalogue.using_language('spanish'), redirect_stderr(stream), \
                    patch.object(runner, '_resolve_service', return_value=Mock(side_effect=denied)):
                args = ['manage', 'rules', 'search'] + (['--output_json'] if structured else [])
                self.assertEqual(runner.savmi_main(args), 2)
            self.assertIn('DENIED_RULE_ITEM_METADATA', stream.getvalue())
            if structured:
                self.assertEqual(json.loads(stream.getvalue()), {**denied.payload(), 'exit_code': 2})
            else:
                self.assertIn('metadatos de elemento admitidos', stream.getvalue())


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.doctrine.item_authoring', 'kaizen_components.doctrine.item_metadata',
                 'kaizen_components.doctrine.item_drafts', 'kaizen_components.doctrine.item_layout',
                 'kaizen_components.doctrine.authoring_context', 'kaizen_components.doctrine.item_store',
                 'kaizen_components.doctrine.item_references', 'kaizen_components.doctrine.item_queries'],
}
