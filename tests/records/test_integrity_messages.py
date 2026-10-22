"""Public integrity errors translate without changing retained bytes or effect guards."""
import copy
import hashlib
import io
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components import message_display as display
from kaizen_components import output
from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.doctrine import authored_hashes as hashes
from kaizen_components.doctrine import source_ownership as ownership
from kaizen_components.doctrine import source_attributes as attributes
from kaizen_components.doctrine import design_sync
from kaizen_components.doctrine import import_origin
from kaizen_components.doctrine import item_sync as sync
from kaizen_components.doctrine import item_integrity as integrity
from kaizen_components.doctrine import source_archives as archives
from kaizen_components.doctrine import publication_engine as publication
from kaizen_components.doctrine.source_configuration import SourceConfiguration
from kaizen_components.manage import rules_service
from kaizen_components.savmi import catalogue


class IntegrityMessageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))
        self.root = Path('owner-root')
        self.config = SourceConfiguration('owner', ('guide',))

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

    def exception(self, operation, error_type, canonical, spanish):
        with self.assertRaises(error_type) as caught:
            operation()
        error = caught.exception
        self.assertEqual(error.args, (canonical,))
        with catalogue.using_language('english'):
            self.assertEqual(display.render_error(error), canonical)
        with catalogue.using_language('spanish'):
            self.assertIn(spanish, display.render_error(error))
        self.assertEqual(str(error), canonical)
        return error

    def test_public_application_float_refusal_precedes_transaction_and_retains_payload(self):
        payload = {'request_id': 'owner', 'application': {'owner {ñ}': 1.25}}
        before = copy.deepcopy(payload)
        with patch.object(publication, 'write_tx') as transaction:
            self.exception(lambda: rules_service._apply(payload, verb='edit', noun='rules', root=self.root, config=self.config),
                TypeError, hashes.TEXT['json_type'], 'objetos JSON, listas')
        self.assertEqual(payload, before)
        transaction.assert_not_called()

    def test_public_hash_checks_malformed_retained_body_and_metadata_without_writes(self):
        record = {'id': 'revision_owner', 'entity_id': 'rule_owner', 'kind': 'rule', 'body': 'Owner ñ\r\n',
                  'term': '', 'metadata_json': '{}', 'placement_json': '{}', 'previous_revision_id': None,
                  'previous_sha256': None, 'body_sha256': hashes.body_sha256('Owner ñ\r\n'), 'revision_sha256': 'owner',
                  'revision_number': 1}
        for changes, name, spanish in [({'body': None}, 'authored_type', 'cadena Unicode'),
                                        ({'metadata_json': '[]'}, 'object_type', 'deben ser objetos')]:
            supplied = record | changes
            cursor = Mock(description=[(key,) for key in supplied])
            cursor.fetchone.return_value = tuple(supplied.values())
            conn = Mock()
            conn.execute.return_value = cursor
            with patch.object(integrity, 'read_retry', side_effect=lambda operation: operation(conn)), \
                    patch.object(integrity, 'revision_candidates', return_value=[{'revision_id': 'revision_owner'}]), \
                    patch.object(integrity, 'include_import_origin', side_effect=lambda _conn, row: row), \
                    patch.object(rules_service, 'command_context', return_value=(self.root, self.config)):
                self.exception(lambda: rules_service._execute(SimpleNamespace(area='rules'), 'hash', {}),
                               TypeError, hashes.TEXT[name], spanish)
            self.assertEqual(cursor.fetchone.return_value, tuple(supplied.values()))
            self.assertEqual(conn.execute.call_count, 1)
            self.assertTrue(conn.execute.call_args.args[0].startswith('SELECT r.*'))

    def test_public_archive_return_tags_anomalous_stored_checksum_without_mutation(self):
        payload = {'revision_sha256': 'owner-hash', 'owner {ñ}': ['exact']}
        row = ('request_owner', 'instructions', json.dumps(payload, ensure_ascii=False), '0' * 64, 'owner-time')
        conn = Mock()
        conn.execute.return_value.fetchone.return_value = row
        with patch.object(archives, 'read_retry', side_effect=lambda operation: operation(conn)):
            self.exception(lambda: archives.return_archive('source_archive_owner'), ValueError,
                           hashes.TEXT['checksum'], 'su propia suma de verificación')
        self.assertEqual(conn.execute.return_value.fetchone.return_value, row)
        self.assertEqual(conn.execute.call_count, 1)
        self.assertTrue(conn.execute.call_args.args[0].startswith('SELECT request_id'))

    def test_valid_authored_bytes_hashes_and_envelopes_are_language_independent(self):
        body = 'Owner e\u0301 ñ\r\n\n'
        values = []
        for language in ('english', 'spanish'):
            with catalogue.using_language(language):
                envelope = hashes.revision_envelope(entity_id='rule_owner', kind='rule', body=body, term='',
                    metadata={'owner': [None, True, 12, 'ñ']}, placement={'order': 2}, predecessor=None)
                values.append((hashes.authored_bytes(body), hashes.body_sha256(body), envelope, hashes.envelope_sha256(envelope)))
        self.assertEqual(values[0], values[1])
        self.assertEqual(values[0][0], body.encode('utf-8'))
        self.assertEqual(values[0][1], hashlib.sha256(body.encode('utf-8')).hexdigest())

    def test_hash_map_overrides_and_unowned_matching_text_remain_opaque(self):
        canonical = hashes.TEXT['json_type']
        replacement = ''.join([canonical, ' '])[:-1]
        self.assertIsNot(replacement, canonical)
        with catalogue.using_language('spanish'):
            for replacement_map in (None, dict(hashes.TEXT)):
                context = patch.dict(hashes.TEXT, {'json_type': replacement}) if replacement_map is None else patch.object(hashes, 'TEXT', replacement_map)
                with context, self.assertRaises(TypeError) as caught:
                    hashes.canonical_bytes(1.25)
                self.assertEqual(display.render_error(caught.exception), canonical)
                self.assertFalse(hasattr(caught.exception, '_kaizen_message'))
            self.assertEqual(display.render_error(TypeError(canonical)), canonical)
            with self.assertRaises(TypeError) as caught:
                hashes.canonical_bytes({2: 'owner'})
            self.assertEqual(display.render_error(caught.exception), hashes.TEXT['key_type'])

    def test_source_ownership_and_stale_guards_refuse_before_unlink_or_promotion(self):
        target = Mock()
        raw = b'owner-source'
        target.exists.return_value = True
        target.read_bytes.return_value = raw
        cases = [({'edit_ownership': 'human'}, hashlib.sha256(raw).hexdigest(), 'human', 'solo puede editarlo una persona'),
                 ({'edit_ownership': 'model'}, 'stale', 'stale', 'nueva versión de referencia'),
                 ({}, hashlib.sha256(raw).hexdigest(), 'metadata', 'quién puede editar')]
        with patch.object(ownership, 'confined_path', return_value=target), \
                patch.object(ownership, 'document_metadata', return_value=None), patch.object(ownership.os, 'replace') as promote:
            for metadata, checksum, name, spanish in cases:
                denied = self.denied(lambda: ownership.remove_source(self.root, self.config, 'guide/owner.md',
                                     expected_sha256=checksum, metadata=metadata))
                self.bilingual(denied, ownership.TEXT[name], spanish)
                self.assertEqual(denied.fields['path'], 'guide/owner.md')
            denied = self.denied(lambda: ownership.promote_source(self.root, self.config, 'guide/owner.md',
                staged_relative='outside', expected_sha256='owner', output_sha256='owner', proposed_metadata={}))
            self.bilingual(denied, ownership.TEXT['stage'], 'archivos de preparación')
        target.unlink.assert_not_called()
        promote.assert_not_called()

    def test_ownership_map_replacements_preserve_custom_text_even_when_equal(self):
        canonical = ownership.TEXT['human']
        with patch.object(ownership, 'TEXT', dict(ownership.TEXT)), catalogue.using_language('spanish'):
            denied = self.denied(lambda: ownership.assert_model_editable({'edit_ownership': 'human'}, 'owner.md'))
            self.assertEqual(render_denial(denied)['required_action'], canonical)
        custom = 'Owner instructions {ñ}'
        with patch.dict(ownership.TEXT, {'human': custom}), catalogue.using_language('spanish'):
            denied = self.denied(lambda: ownership.assert_model_editable({'edit_ownership': 'human'}, 'owner.md'))
            self.assertEqual(render_denial(denied)['required_action'], custom)

    def test_attribute_errors_and_success_keep_transport_grammar_exact(self):
        self.exception(lambda: attributes.render_attributes(b'', ['../owner.md']), ValueError,
                       'attributes require confined repository-relative source paths', 'contenidas en él')
        denied = self.denied(lambda: attributes.render_attributes(attributes.OPEN + b'\n', ['guide/ñ.md']))
        self.bilingual(denied, 'repair the single kaizen-authored-bytes region in .gitattributes before publication', 'antes de publicar')
        before = b'*.raw binary\r\n'
        values = []
        for language in ('english', 'spanish'):
            with catalogue.using_language(language):
                values.append(attributes.render_attributes(before, ['guide/ñ.md']))
        self.assertEqual(values[0], values[1])
        self.assertTrue(values[0].startswith(before))
        self.assertIn(b' -text -eol -filter -ident -working-tree-encoding\n', values[0])

    def test_design_sync_refuses_unreadable_source_before_archival(self):
        source = Mock()
        source.read_bytes.return_value = b'\xff'
        with patch.object(design_sync, 'relative_posix', return_value='owner {ñ}.html'), patch.object(design_sync, 'write_tx') as transaction:
            denied = self.denied(lambda: design_sync.archive_design(source, request_id='owner', application={}, config=self.config, root=self.root))
        self.bilingual(denied, 'select one marked design HTML source whose exact content matches the approved document operation', 'operación de documento aprobada')
        transaction.assert_not_called()

    def test_import_origin_integrity_refuses_before_modifying_record(self):
        conn = Mock()
        conn.execute.return_value.fetchone.return_value = ('owner.md', 'owner-hash', 'null', '{}')
        record = {'id': 'revision_owner', 'revision_number': 2, 'previous_revision_id': 'previous'}
        before = dict(record)
        denied = self.denied(lambda: import_origin.include_import_origin(conn, record))
        self.bilingual(denied, 'restore the immutable imported boundary and its available local chain', 'cadena local disponible')
        self.assertEqual(record, before)

    def test_sync_admission_and_replay_preserve_request_and_refuse_writes(self):
        source = Mock()
        source.read_bytes.return_value = b'owner'
        arguments = dict(source_path=source, request_id='owner', document={}, path='guide/owner.md',
                         root=self.root, config=self.config, kind='rule')
        with patch.object(sync, 'authoring_target'), patch.object(sync, 'write_tx') as transaction:
            denied = self.denied(lambda: sync.sync_file(**arguments, first_order=False))
        self.bilingual(denied, 'request_id and a positive first_order are required', 'valor positivo de first_order', field='reason')
        source.read_bytes.assert_not_called()
        transaction.assert_not_called()
        conn = Mock()
        conn.execute.return_value.fetchone.return_value = ('different-input-hash',)
        with patch.object(sync, 'authoring_target'), patch.object(sync, 'relative_posix', return_value='source {ñ}.md'), \
                patch.object(sync, 'sync_candidates', return_value=()), patch.object(sync, 'write_tx', side_effect=lambda operation: operation(conn, 0)):
            denied = self.denied(lambda: sync.sync_file(**arguments))
        self.bilingual(denied, 'request_id was already used for different inputs', 'otros datos de entrada', field='reason')
        self.assertEqual(conn.execute.call_count, 1)
        self.assertTrue(conn.execute.call_args.args[0].startswith('SELECT request_sha256'))

    def test_sync_retained_findings_and_custom_action_are_unchanged(self):
        raw = b'owner'
        conn = Mock()
        cursor = Mock()
        cursor.fetchone.return_value = ('source.md', raw, hashlib.sha256(raw).hexdigest())
        findings = [{'reason': 'invalid item metadata', 'detail': 'Owner ñ'}]
        conn.execute.side_effect = [cursor, [(1, 0, 5, None, None, None, json.dumps(findings))]]
        with catalogue.using_language('spanish'):
            result = sync._result(conn, 'owner')
        self.assertEqual(result['items'][0]['findings'], findings)
        conn = Mock()
        conn.execute.return_value.fetchone.return_value = None
        with patch.object(sync, 'ACTION', 'Owner custom {ñ}'):
            denied = self.denied(lambda: sync._result(conn, 'owner'))
        self.bilingual(denied, 'retained original is missing or its checksum differs', 'original conservado', field='reason')
        with catalogue.using_language('spanish'), patch('sys.stderr', new_callable=io.StringIO) as stream:
            output.emit_error(render_denial(denied))
        self.assertIn('original conservado', stream.getvalue())
        self.assertIn('Owner custom {ñ}', stream.getvalue())
        self.assertEqual(denied.fields['required_action'], 'Owner custom {ñ}')


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.doctrine.source_ownership', 'kaizen_components.doctrine.source_attributes',
                 'kaizen_components.doctrine.design_sync', 'kaizen_components.doctrine.import_origin',
                 'kaizen_components.doctrine.item_sync', 'kaizen_components.doctrine.authored_hashes'],
}
