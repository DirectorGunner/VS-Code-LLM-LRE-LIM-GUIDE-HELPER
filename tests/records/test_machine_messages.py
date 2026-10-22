"""Machine doctrine messages preserve captured policy and native-effect boundaries."""
import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.doctrine import instruction_preservation as preservation
from kaizen_components.doctrine import instruction_candidates as candidates
from kaizen_components.doctrine import instruction_retirement as retirement
from kaizen_components.doctrine import machine_identity as identity
from kaizen_components.doctrine import machine_rule_selection as selection
from kaizen_components.doctrine.source_configuration import SourceConfiguration
from kaizen_components.manage import rules_service
from kaizen_components.savmi import catalogue


class MachineMessageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def denied(self, operation):
        with self.assertRaises(KaizenDenied) as caught:
            operation()
        return caught.exception

    def bilingual(self, denied, canonical, spanish, field='reason'):
        before = copy.deepcopy(denied.payload())
        self.assertEqual(before[field], canonical)
        with catalogue.using_language('english'):
            self.assertEqual(render_denial(denied)[field], canonical)
        with catalogue.using_language('spanish'):
            self.assertIn(spanish, render_denial(denied)[field])
        self.assertEqual(json.loads(json.dumps(denied.payload())), before)

    def test_public_preservation_blank_request_refuses_before_transaction_or_native_observation(self):
        config = SourceConfiguration('owner', ('user/files/machine_rules',), scope='machine')
        with patch.object(rules_service, 'command_context', return_value=(Path('owner-root'), config)), \
                patch.object(rules_service, '_payload', return_value={'request_id': ' ', 'preserve_stored_instructions': True}), \
                patch.object(preservation, 'write_tx') as transaction, patch.object(preservation, '_mirrors') as mirrors:
            denied = self.denied(lambda: rules_service._execute(SimpleNamespace(area='rules'), 'sync', {}))
        self.bilingual(denied, 'request_id must be nonblank', 'no debe estar vacío')
        transaction.assert_not_called()
        mirrors.assert_not_called()

    def test_mirror_directory_and_link_refusals_do_not_read_or_mutate_files(self):
        root = MagicMock()
        directory = root.__truediv__.return_value
        directory.exists.return_value = True
        directory.is_dir.return_value = False
        with patch.object(preservation, 'is_link', return_value=False):
            denied = self.denied(lambda: preservation._mirrors([root]))
        self.bilingual(denied, 'mirror directory is not a regular directory', 'directorio normal')
        directory.rglob.assert_not_called()
        directory.is_dir.return_value = True
        path = Mock()
        directory.rglob.return_value = [path]
        with patch.object(preservation, 'is_link', side_effect=lambda value: value is path):
            denied = self.denied(lambda: preservation._mirrors([root]))
        self.bilingual(denied, 'mirror tree contains a linked path', 'ruta enlazada')
        path.read_bytes.assert_not_called()
        path.unlink.assert_not_called()

    def test_preservation_keeps_canonical_archive_descriptors_and_detects_source_change(self):
        tables = {'private_policy': {'rows': []}}
        captured = []

        def save(conn, **values):
            captured.append(copy.deepcopy(values['payload']))
            return {'id': 'archive', 'payload_sha256': 'owner-hash'}

        for language in ('english', 'spanish'):
            with catalogue.using_language(language), patch.object(preservation, '_tables', return_value=tables), \
                    patch.object(preservation, '_mirrors', return_value={}), patch.object(preservation, 'save_archive', side_effect=save), \
                    patch.object(preservation, 'read_archive', side_effect=lambda conn, identity: {'payload': captured[-1]}), \
                    patch.object(preservation, 'write_tx', side_effect=lambda operation: operation(Mock(), 0)):
                result = preservation.preserve_instructions(request_id='owner', installation_root='root', user_root='user')
            self.assertTrue(result['verified'])
        self.assertEqual(captured[0], captured[1])
        self.assertEqual(captured[0]['matching'], 'canonical prefix; active protected-path rows from every stored scope')
        self.assertEqual(captured[0]['built_in_protections'], 'unchanged and outside optional configured values')
        with patch.object(preservation, '_tables', return_value=tables), patch.object(preservation, '_mirrors', side_effect=[{}, {'changed': {}}]), \
                patch.object(preservation, 'save_archive', return_value={'id': 'archive'}), \
                patch.object(preservation, 'write_tx', side_effect=lambda operation: operation(Mock(), 0)):
            denied = self.denied(lambda: preservation.preserve_instructions(request_id='owner', installation_root='root', user_root='user'))
        self.bilingual(denied, 'source changed during archival', 'durante el archivado')

    def test_candidate_admission_preserves_generated_restriction_and_user_instruction_bytes(self):
        conn = Mock()
        with patch.object(candidates, 'write_tx', side_effect=lambda operation: operation(conn, 0)), \
                patch.object(candidates, 'read_archive', return_value={'kind': 'other'}), patch.object(candidates, 'machine_id_hash') as observe:
            denied = self.denied(lambda: candidates.prepare_instruction_candidates(archive_id='owner', request_id='owner'))
        self.bilingual(denied, 'source is not an operating-instruction archive', 'instrucciones operativas')
        conn.execute.assert_not_called()
        observe.assert_not_called()
        for language in ('english', 'spanish'):
            with catalogue.using_language(language):
                generated, finding = candidates._candidates({'status': 'active', 'trigger': 'protected-path', 'body': 'D:/Owner/ñ\n'})
                authored, _ = candidates._candidates({'status': 'active', 'trigger': 'session-start', 'body': 'Owner {ñ}\r\n'})
            self.assertEqual(generated[0]['body'], 'Do not write files under D:/Owner/ñ.')
            self.assertEqual(generated[0]['metadata']['protection']['prefixes'], ['D:/Owner/ñ'])
            self.assertEqual(authored[0]['body'], 'Owner {ñ}\r\n')
            self.assertEqual(finding, {})

    def test_retirement_bad_conversion_and_dispositions_stop_before_publication_or_reads(self):
        source = {'id': 'archive', 'payload_sha256': 'hash', 'payload': {'tables': {'private_policy': {'rows': []}}}}
        conversion = {'kind': 'instruction_candidates', 'payload': {'source_archive_id': 'archive', 'source_sha256': 'hash', 'dispositions': []}}
        cases = [(conversion | {'kind': 'other'}, [], 'conversion does not identify this exact source archive', 'archivo exacto de fuentes'),
                 (conversion, {}, 'provide one explicit disposition per captured instruction', 'resolución explícita')]
        for selected, dispositions, reason, spanish in cases:
            conn = Mock()
            with patch.object(retirement, 'read_generation') as generation, patch.object(retirement, 'read_machine_sources') as sources:
                denied = self.denied(lambda: retirement._validate_dispositions(conn, source, selected, dispositions, Path('root')))
            self.bilingual(denied, reason, spanish)
            conn.execute.assert_not_called()
            generation.assert_not_called()
            sources.assert_not_called()

    def test_retirement_changed_source_precedes_table_removal_archive_write_and_mirror_cleanup(self):
        conn = Mock()
        conn.execute.return_value.fetchone.return_value = None
        source = {'kind': 'operating_instructions', 'payload': {'tables': {'old': True}, 'mirrors': {}}}
        with patch.object(retirement, 'write_tx', side_effect=lambda operation: operation(conn, 0)), \
                patch.object(retirement, 'read_archive', return_value=source), patch.object(retirement, '_tables', return_value={'changed': True}), \
                patch.object(retirement, 'save_archive') as save, patch.object(retirement, '_remove_mirrors') as remove, \
                patch.object(Path, 'resolve', side_effect=lambda: Path('root')):
            denied = self.denied(lambda: retirement.retire_instructions(request_id='owner', archive_id='archive', conversion_archive_id='conversion',
                dispositions=[], installation_root='root', user_root='user'))
        self.bilingual(denied, 'active instruction sources changed after archival', 'cambiaron después del archivado')
        self.assertEqual(len(conn.execute.call_args_list), 1)
        self.assertTrue(conn.execute.call_args.args[0].startswith('SELECT'))
        save.assert_not_called()
        remove.assert_not_called()

    def test_retirement_outside_mirror_refuses_without_path_observation_or_deletion(self):
        with patch.object(Path, 'exists') as exists, patch.object(Path, 'unlink') as unlink:
            denied = self.denied(lambda: retirement._remove_mirrors({'other/owner.md': {'sha256': 'hash'}}, (Path('root'),)))
        self.bilingual(denied, 'captured mirror is outside the admitted installation roots', 'raíces de instalación admitidas')
        exists.assert_not_called()
        unlink.assert_not_called()

    def test_machine_identity_recoveries_keep_opaque_os_error_and_exact_hash(self):
        unsupported = self.denied(lambda: identity.machine_id_hash(platform_key='owner-platform', reader=Mock()))
        self.bilingual(unsupported, 'run on Windows, Linux, or macOS; machine identity has no other id source',
                       'no tiene otra fuente de ID', field='required_action')
        self.assertEqual(unsupported.fields['platform_key'], 'owner-platform')
        error = OSError('owner diagnostic {ñ}')
        inaccessible = self.denied(lambda: identity.machine_id_hash(platform_key='win32', reader=Mock(side_effect=error)))
        self.bilingual(inaccessible, 'restore read access to the OS install id source; identity never falls back to hostname',
                       'restaure el acceso de lectura', field='required_action')
        self.assertEqual(inaccessible.fields['error'], str(error))
        self.assertIs(inaccessible.__cause__, error)
        empty = self.denied(lambda: identity.machine_id_hash(platform_key='win32', reader=lambda: ' '))
        self.bilingual(empty, 'restore the OS install id source; identity never falls back to hostname',
                       'restaure la fuente', field='required_action')
        self.assertEqual(empty.fields['error'], 'id source empty')
        for language in ('english', 'spanish'):
            with catalogue.using_language(language):
                self.assertEqual(identity.machine_id_hash(platform_key='win32', reader=lambda: ' owner-ñ\n'), hashlib.sha256('owner-ñ'.encode()).hexdigest())

    def test_machine_selection_preserves_nested_findings_and_custom_recovery(self):
        sources = SimpleNamespace(state='unavailable', status=lambda: {'findings': [{'required_action': 'owner nested {ñ}'}]})
        denied = self.denied(lambda: selection.matching_machine_items(sources, {}))
        self.bilingual(denied, selection.ACTION, 'resuelva con el usuario', field='required_action')
        with catalogue.using_language('spanish'):
            self.assertEqual(render_denial(denied)['findings'], [{'required_action': 'owner nested {ñ}'}])
        with patch.object(selection, 'ACTION', 'owner {ñ}'), catalogue.using_language('spanish'):
            denied = self.denied(lambda: selection.matching_machine_items(SimpleNamespace(state='missing'), {'owner': {}}))
            self.assertEqual(render_denial(denied), denied.payload())


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.doctrine.instruction_preservation', 'kaizen_components.doctrine.instruction_candidates',
                 'kaizen_components.doctrine.instruction_retirement', 'kaizen_components.doctrine.machine_identity',
                 'kaizen_components.doctrine.machine_rule_selection'],
}
