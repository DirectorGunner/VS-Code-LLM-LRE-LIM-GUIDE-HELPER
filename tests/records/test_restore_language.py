"""Restore guidance localizes while confirmation evidence and recovery guards stay exact."""
from contextlib import ExitStack
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from kaizen_components import paths
from kaizen_components.db_recovery import apply, backup_root, planning, rescue, spec_bundles, staging, verification
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi import catalogue


class RestoreLanguageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))
        self.root = paths.TOOL_ROOT / 'work' / 'restore {ñ}'
        self.targets = planning.RestoreTargets(self.root, self.root / 'backups', self.root / 'rescue',
            self.root / 'control.db', self.root / 'vectors', self.root / 'funnel', self.root / 'supervisor.pid')

    def denied(self, operation, *args, **kwargs):
        with self.assertRaises(KaizenDenied) as caught:
            operation(*args, **kwargs)
        self.assertEqual(caught.exception.exit_code, 2)
        return caught.exception

    def test_backup_admission_translates_without_creating_directories(self):
        for language in ('english', 'spanish'):
            with catalogue.using_language(language), patch.object(Path, 'mkdir') as mkdir, \
                    patch.object(backup_root, 'shown_path', side_effect=str):
                required = self.denied(backup_root.resolve_backup_dir, self.targets.backups_root, None)
                escaped = self.denied(backup_root.resolve_backup_dir, self.targets.backups_root, '../opaque {owner}')
                with patch.object(Path, 'is_dir', return_value=False):
                    absent = self.denied(backup_root.resolve_backup_dir, self.targets.backups_root, 'one')
                with patch.object(Path, 'is_dir', return_value=True), patch.object(backup_root, '_is_reparse', return_value=False):
                    root = self.denied(backup_root.resolve_backup_dir, self.targets.backups_root, '.')
                with patch.object(Path, 'is_dir', side_effect=[True, False]), patch.object(backup_root, '_is_reparse', return_value=False):
                    missing = self.denied(backup_root.resolve_backup_dir, self.targets.backups_root, 'one')
                with patch.object(backup_root, '_is_reparse', return_value=True):
                    linked = self.denied(backup_root._refuse_reparse_chain, self.targets.backups_root, self.targets.backups_root / 'one')
                command = ' '.join(catalogue.word(key) for key in ('family.manage', 'area.database', 'verb.backup'))
            self.assertEqual([error.code for error in (required, escaped, absent, root, missing, linked)], [
                'DENIED_RESTORE_PATH_REQUIRED', 'DENIED_RESTORE_PATH_ESCAPE', 'DENIED_RESTORE_BACKUP_NOT_FOUND',
                'DENIED_RESTORE_PATH_ESCAPE', 'DENIED_RESTORE_BACKUP_NOT_FOUND', 'DENIED_RESTORE_PATH_REPARSE'])
            self.assertIn(command, absent.fields['required_action'])
            self.assertEqual(absent.fields['path'], 'one')
            self.assertEqual(absent.fields['reason'].startswith('este'), language == 'spanish')
            self.assertEqual(required.fields['required_action'].startswith('indica'), language == 'spanish')
            mkdir.assert_not_called()

    def test_backup_directory_resolves_from_its_bare_name_and_its_stored_form(self):
        stored = paths.relative_posix(paths.TOOL_ROOT, self.targets.backups_root / 'one')
        with patch.object(Path, 'is_dir', return_value=True), patch.object(backup_root, '_is_reparse', return_value=False):
            by_name = backup_root.resolve_backup_dir(self.targets.backups_root, 'one')
            by_stored_form = backup_root.resolve_backup_dir(self.targets.backups_root, stored)
        self.assertEqual(by_stored_form, by_name)
        self.assertEqual(by_name.name, 'one')

    def test_manifest_failures_preserve_hashes_and_upstream_parse_reason(self):
        cases = [
            ('missing', 'DENIED_RESTORE_MANIFEST_MISSING'), ('unhashed', 'DENIED_RESTORE_MANIFEST_UNHASHED'),
            ('changed', 'DENIED_RESTORE_MANIFEST_TAMPERED'), ('parse', 'DENIED_RESTORE_MANIFEST_MALFORMED'),
            ('shape', 'DENIED_RESTORE_MANIFEST_SHAPE'),
        ]
        for language in ('english', 'spanish'):
            for case, code in cases:
                def exists(path):
                    return case != 'missing' and not (case == 'unhashed' and path.name.endswith('.sha256'))
                raw = b'{' if case == 'parse' else b'[]'
                with self.subTest(language=language, case=case), catalogue.using_language(language), \
                        patch.object(Path, 'is_file', autospec=True, side_effect=exists), patch.object(Path, 'read_bytes', return_value=raw), \
                        patch.object(Path, 'read_text', return_value='recorded' if case == 'changed' else 'digest'), \
                        patch.object(verification, 'file_sha256', return_value='digest'), patch.object(Path, 'write_bytes') as writes:
                    error = self.denied(verification.load_manifest, self.targets.backups_root / 'one')
                self.assertEqual(error.code, code)
                self.assertIn(paths.shown_path(self.targets.backups_root), error.fields['backup_dir'])
                if case == 'changed':
                    self.assertEqual((error.fields['recorded_sha256'], error.fields['actual_sha256']), ('recorded', 'digest'))
                if case == 'parse':
                    self.assertEqual(error.fields['reason'], str(error.__cause__)[:200])
                self.assertEqual(error.fields['required_action'].startswith('restaura') or error.fields['required_action'].startswith('el manifiesto') or error.fields['required_action'].startswith('un manifiesto'), language == 'spanish')
                writes.assert_not_called()
            with catalogue.using_language(language):
                newer = self.denied(verification.classify_schema, {'schema_version': verification.SCHEMA_VERSION + 1})
            self.assertEqual(newer.code, 'DENIED_RESTORE_SCHEMA_NEWER')
            self.assertEqual(newer.fields['backup_schema_version'], verification.SCHEMA_VERSION + 1)
            self.assertEqual(newer.fields['required_action'].startswith('esta'), language == 'spanish')

    def test_manifest_without_control_refuses_before_database_observation(self):
        for language in ('english', 'spanish'):
            with catalogue.using_language(language), patch.object(planning, 'resolve_backup_dir', return_value=self.root), \
                    patch.object(verification, 'load_manifest', return_value=({'files': []}, 'opaque-digest')), \
                    patch.object(verification, 'open_immutable') as opened:
                error = self.denied(planning.plan_restore, 'backup', targets=self.targets)
            self.assertEqual(error.code, 'DENIED_RESTORE_MANIFEST_MALFORMED')
            self.assertEqual(error.fields['backup_dir'], paths.shown_path(self.root))
            self.assertEqual(error.fields['reason'].startswith('el manifiesto'), language == 'spanish')
            self.assertEqual(error.fields['required_action'].startswith('restaura'), language == 'spanish')
            opened.assert_not_called()

    def test_missing_stale_and_blocked_confirmations_never_start_rescue(self):
        for language in ('english', 'spanish'):
            with catalogue.using_language(language), patch.object(rescue, 'new_rescue_dir') as create:
                missing = self.denied(apply.apply_restore, 'backup', targets=self.targets, confirm_plan=None)
                with patch.object(planning, 'plan_restore', return_value={'plan_sha256': 'new-hash', 'applicable': False, 'blockers': [{'detail': 'canonical {owner}'}]}):
                    stale = self.denied(apply.apply_restore, 'backup', targets=self.targets, confirm_plan='old-hash')
                with patch.object(planning, 'plan_restore', return_value={'plan_sha256': 'same', 'applicable': False, 'blockers': [{'detail': 'canonical {owner}'}], 'backup_dir': 'opaque'}):
                    blocked = self.denied(apply.apply_restore, 'backup', targets=self.targets, confirm_plan='same')
                command = ' '.join(catalogue.word(key) for key in ('family.manage', 'area.database', 'verb.restore'))
                choice = catalogue.word('choice.plan_action.plan')
            self.assertEqual(missing.code, 'DENIED_RESTORE_CONFIRM_REQUIRED')
            self.assertIn(command, missing.fields['required_action'])
            self.assertIn(choice, missing.fields['required_action'])
            self.assertEqual((stale.fields['expected'], stale.fields['confirmed']), ('new-hash', 'old-hash'))
            self.assertEqual(blocked.fields['blockers'], [{'detail': 'canonical {owner}'}])
            self.assertEqual(blocked.fields['required_action'].startswith('resuelve'), language == 'spanish')
            create.assert_not_called()

    def test_no_rescue_guidance_names_the_actual_admitted_payload_field(self):
        snapshot = rescue.Rescue(False, None, None, 'opaque-integrity', 'failed', 'canonical {owner}')
        for language in ('english', 'spanish'):
            with catalogue.using_language(language), patch.object(planning, 'plan_restore', return_value={'plan_sha256': 'same', 'applicable': True}), \
                    patch.object(rescue, 'new_rescue_dir', return_value=self.targets.rescue_root), patch.object(rescue, 'take_rescue', return_value=snapshot), \
                    patch.object(Path, 'is_file', return_value=True), patch.object(staging, 'stage_sibling') as staged:
                error = self.denied(apply.apply_restore, 'backup', targets=self.targets, confirm_plan='same')
                field, flag = catalogue.word('field.accept_missing_rescue'), catalogue.word('flag.input_json')
            self.assertEqual(error.code, 'DENIED_RESTORE_NO_RESCUE')
            self.assertIn(field + '=true', error.fields['required_action'])
            self.assertIn(flag, error.fields['required_action'])
            self.assertNotIn('--accept-missing-rescue', error.fields['required_action'])
            self.assertEqual(error.fields['rescue']['reason'], 'canonical {owner}')
            staged.assert_not_called()

    def test_staging_refuses_missing_or_redirected_destination_before_copy(self):
        for language in ('english', 'spanish'):
            with catalogue.using_language(language), patch.object(staging, 'copy_flushed') as copied:
                with patch.object(Path, 'is_dir', return_value=False):
                    missing = self.denied(staging.stage_sibling, self.root / 'source', self.targets.target_db)
                with patch.object(Path, 'is_dir', return_value=True), patch.object(staging.os.path, 'lexists', return_value=True), \
                        patch.object(staging.os.path, 'islink', return_value=True):
                    redirected = self.denied(staging.stage_sibling, self.root / 'source', self.targets.target_db)
            self.assertEqual((missing.code, redirected.code), ('DENIED_RESTORE_TARGET_DIR_MISSING', 'DENIED_RESTORE_TARGET_REPARSE'))
            self.assertEqual(redirected.fields['target'], str(self.targets.target_db))
            self.assertEqual(redirected.fields['required_action'].startswith('el destino'), language == 'spanish')
            copied.assert_not_called()

    def test_swap_failures_preserve_attempt_count_diagnostics_and_rollback(self):
        for language in ('english', 'spanish'):
            for existed, unwind in ((False, False), (True, False), (True, True)):
                failure = OSError('opaque OS {ñ}')
                rollback = OSError('opaque rollback')
                effects = [failure] if not existed else [None, failure, rollback if unwind else None]
                with self.subTest(language=language, existed=existed, unwind=unwind), catalogue.using_language(language), \
                        patch.object(Path, 'exists', return_value=existed), patch.object(staging, 'sibling', return_value=self.root / 'retired'), \
                        patch.object(staging.os, 'rename', side_effect=effects) as renamed:
                    error = self.denied(staging.swap_into_place, self.root / 'staged', self.targets.target_db)
                self.assertEqual(renamed.call_count, len(effects))
                self.assertEqual(error.fields['attempts'], 1)
                self.assertEqual(error.fields['reason'], str(failure))
                if unwind:
                    self.assertEqual(error.code, 'DENIED_RESTORE_SWAP_UNWIND_FAILED')
                    self.assertEqual(error.fields['unwind_reason'], str(rollback))
                else:
                    self.assertEqual(error.fields['rolled_back'], existed)
                    self.assertEqual(error.fields['required_action'].startswith('cierra'), language == 'spanish')

    def test_terminal_and_successful_rollback_keep_canonical_evidence(self):
        snapshot = rescue.Rescue(True, self.root / 'snapshot', 'hash', 'ok', 'valid', 'canonical rescue')
        for language in ('english', 'spanish'):
            with catalogue.using_language(language):
                error = rescue.terminal_denial(target_db=self.targets.target_db, rescue=snapshot, reason='canonical failure {owner}',
                    preserved=['opaque artifact'], render=str)
                attempt = Mock()
                attempt.render.side_effect = str
                attempt.preserved.return_value = ['opaque artifact']
                with patch.object(staging, 'quarantine'), patch.object(staging, 'clear_exact_sidecars'), \
                        patch.object(rescue, 'restore_rescue', return_value={'valid': True}):
                    restored = apply._roll_back(attempt, snapshot, self.targets.rescue_root, self.targets, 'canonical failure {owner}')
            self.assertEqual(error.fields['reason'], 'canonical failure {owner}')
            self.assertEqual(error.fields['deleted'], [])
            self.assertEqual(error.fields['preserved'], ['opaque artifact'])
            self.assertEqual(error.fields['required_action'].startswith('detén'), language == 'spanish')
            self.assertTrue(restored.fields['rolled_back'])
            self.assertEqual(restored.fields['reason'], 'canonical failure {owner}')
            self.assertEqual(restored.fields['required_action'].startswith('la base'), language == 'spanish')

    def test_confirmation_hash_and_caught_specification_reason_do_not_change_with_language(self):
        answers = []
        controls = {'name': 'control.db', 'verified': True, 'expected_sha256': 'same', 'actual_sha256': 'same', 'bytes': 4, 'integrity': 'ok'}
        with ExitStack() as stack:
            for owner, name, value in (
                    (planning, 'resolve_backup_dir', self.targets.backups_root),
                    (verification, 'load_manifest', ({'files': [{'role': 'control'}]}, 'manifest-hash')),
                    (verification, 'verify_entry', controls), (verification, 'read_schema_stamp', {}),
                    (verification, 'classify_schema', {'classification': 'current'}), (verification, 'read_corpora', []),
                    (planning, '_corpora_to_prove_quiet', []),
                    (planning, 'stale_sidecars', []), (planning.process_absence, 'engine_absence', {'live': False, 'pid': None})):
                stack.enter_context(patch.object(owner, name, return_value=value))
            stack.enter_context(patch.object(planning, '_shard_dispositions', side_effect=lambda *args: ([], [])))
            stack.enter_context(patch.object(spec_bundles, 'plan_spec_bundles', side_effect=KaizenDenied(
                'DENIED_RESTORE_DESIGN_SPEC', {'reason': spec_bundles.TEXT['manifest_absent']}, exit_code=2)))
            for language in ('english', 'spanish'):
                with catalogue.using_language(language):
                    answers.append(planning.plan_restore('backup', targets=self.targets))
        self.assertIsNot(answers[0]['blockers'], answers[1]['blockers'])
        self.assertEqual(answers[0], answers[1])
        self.assertEqual(answers[0]['blockers'][0]['detail'], 'required specification manifest is absent')
        self.assertEqual(answers[0]['plan_sha256'], planning.plan_sha256(answers[0]))


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.db_recovery.apply', 'kaizen_components.db_recovery.backup_root',
                 'kaizen_components.db_recovery.planning', 'kaizen_components.db_recovery.verification',
                 'kaizen_components.db_recovery.staging', 'kaizen_components.db_recovery.rescue'],
}
