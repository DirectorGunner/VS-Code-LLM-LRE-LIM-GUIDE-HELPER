"""Restore display ownership preserves canonical recovery records and confirmation hashes."""
import io
import json
import os
from contextlib import ExitStack, nullcontext, redirect_stderr
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from kaizen_components import paths
from kaizen_components.db_recovery import apply, planning, rescue, spec_bundles, staging, verification
from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.hashing import utc_text_hash
from kaizen_components.payload_display import capture_field, render_payload
from kaizen_components.savmi import catalogue, runner


class RestoreDisplayChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))
        self.root = Path(os.environ['KAIZEN_TEST_FIXTURE_ROOT']) / 'restore_display'
        self.targets = planning.RestoreTargets(self.root, self.root / 'backups', self.root / 'rescue',
            self.root / 'control.db', self.root / 'vectors', self.root / 'funnel', self.root / 'supervisor.pid')

    def _verification(self, *, exists=True, digest='expected', integrity='ok', schema='current'):
        with patch.object(Path, 'is_file', return_value=exists), patch.object(verification, 'file_sha256', return_value=digest), \
                patch.object(verification, 'integrity_of', return_value=integrity), \
                patch.object(verification, 'read_schema_stamp', return_value={}), \
                patch.object(verification, 'classify_schema', return_value={'classification': schema}):
            return verification.validate_database(self.targets.target_db, expected_sha256='expected', control=True)

    def _attempt(self):
        attempt = Mock()
        attempt.render.side_effect = str
        attempt.preserved.return_value = ['opaque {artifact} ñ']
        return attempt

    def _rollback(self, source, *, available=False, failure=None, valid=False):
        snapshot = rescue.Rescue(available, self.root / 'snapshot' if available else None,
                                'hash' if available else None, 'ok', 'current', 'canonical rescue {ñ}')
        with patch.object(staging, 'quarantine') as quarantine, patch.object(staging, 'clear_exact_sidecars') as clear, \
                patch.object(rescue, 'restore_rescue', side_effect=failure, return_value={'valid': valid}) as restore:
            denied = apply._roll_back(self._attempt(), snapshot, self.targets.rescue_root, self.targets, source)
        self.assertEqual(quarantine.call_count, 1)
        self.assertEqual(clear.call_count, 1)
        self.assertEqual(restore.call_count, int(available))
        self.assertEqual(denied.fields['rescue'], snapshot.record(str))
        return denied

    def test_four_verification_reasons_project_late_without_changing_evidence(self):
        cases = [({'exists': False}, 'no database is at the path the restore installed it to', 'no hay una base de datos'),
                 ({'digest': 'wrong'}, 'the installed bytes are not the bytes that were verified', 'los bytes instalados'),
                 ({'integrity': 'bad'}, 'SQLite integrity_check did not return ok', 'integrity_check de SQLite'),
                 ({'schema': 'incompatible_migration'}, 'the restored control schema is incompatible_migration', 'el esquema de control restaurado')]
        for options, canonical, translated in cases:
            result = self._verification(**options)
            before = json.dumps(result, sort_keys=True)
            digest = utc_text_hash(result)
            self.assertEqual(result['reason'], canonical)
            for language in ('spanish', 'english'):
                with catalogue.using_language(language):
                    shown = render_payload(result)
                self.assertEqual(shown['reason'].startswith(translated), language == 'spanish')
                self.assertEqual(shown['path'], paths.shown_path(self.targets.target_db))
                self.assertEqual(json.dumps(result, sort_keys=True), before)
                self.assertEqual(utc_text_hash(result), digest)
            self.assertEqual(render_payload(dict(result)), dict(result))

    def test_validation_success_and_newer_schema_code_remain_unowned(self):
        self.assertTrue(self._verification()['valid'])
        with patch.object(Path, 'is_file', return_value=True), patch.object(verification, 'file_sha256', return_value='expected'), \
                patch.object(verification, 'integrity_of', return_value='ok'), patch.object(verification, 'read_schema_stamp', return_value={}), \
                patch.object(verification, 'classify_schema', side_effect=KaizenDenied('DENIED_SCHEMA_NEWER', {}, 2)):
            result = verification.validate_database(self.targets.target_db, expected_sha256='expected', control=True)
        self.assertEqual(result['reason'], 'DENIED_SCHEMA_NEWER')
        self.assertIsNone(capture_field(result, 'reason').message)
        with catalogue.using_language('spanish'):
            self.assertEqual(render_payload(result), result)

    def test_rollback_ladder_projects_nested_owned_reason_and_keeps_operation_counts(self):
        result = self._verification(exists=False)
        source = capture_field(result, 'reason')
        cases = [(False, None, False, '; no rescue copy was available to restore', 'no había una copia de rescate'),
                 (True, OSError('opaque OS detail'), False, '; restoring the rescue copy failed with OSError', 'falló con OSError'),
                 (True, None, False, '; the restored rescue copy failed validation', 'no superó la validación'),
                 (True, None, True, '', 'no hay una base de datos')]
        for available, failure, valid, suffix, spanish in cases:
            denied = self._rollback(source, available=available, failure=failure, valid=valid)
            self.assertEqual(denied.fields['reason'], result['reason'] + suffix)
            canonical = denied.payload()
            with catalogue.using_language('spanish'):
                shown = render_denial(denied)
            self.assertIn('no hay una base de datos', shown['reason'])
            self.assertIn(spanish, shown['reason'])
            self.assertEqual(denied.payload(), canonical)
            self.assertEqual(shown['rescue'], canonical['rescue'])
            self.assertEqual(denied.fields.get('rolled_back', False), valid)

    def test_opaque_reason_is_never_inferred_from_english_or_provider_text(self):
        opaque = 'the restored database failed validation {provider} ñ'
        denied = self._rollback(opaque)
        with catalogue.using_language('spanish'):
            shown = render_denial(denied)
        self.assertTrue(shown['reason'].startswith(opaque + '; '))
        self.assertIn('no había una copia de rescate', shown['reason'])
        self.assertEqual(denied.fields['reason'], opaque + '; no rescue copy was available to restore')

    def test_public_error_boundary_keeps_json_canonical_and_localizes_human_reason(self):
        denied = self._rollback(capture_field(self._verification(exists=False), 'reason'))
        before = denied.payload()
        for language in ('english', 'spanish'):
            for structured in (False, True):
                stream = io.StringIO()
                handler = Mock(side_effect=denied)
                with catalogue.using_language(language), patch.object(runner, '_resolve_service', return_value=handler), redirect_stderr(stream):
                    args = ['manage', 'database', 'restore'] + (['--output_json'] if structured else [])
                    self.assertEqual(runner.savmi_main(args), 2)
                if structured:
                    self.assertEqual(json.loads(stream.getvalue()), {**before, 'exit_code': denied.exit_code})
                else:
                    self.assertIn(denied.code, stream.getvalue())
                    self.assertEqual('no había una copia de rescate' in stream.getvalue(), language == 'spanish')
        self.assertEqual(denied.payload(), before)

    def test_apply_forwards_owned_installed_reason_and_owned_missing_default(self):
        for installed, expected in ((self._verification(exists=False), 'no hay una base de datos'),
                                    ({'valid': False}, 'la base de datos restaurada no superó la validación'),
                                    ({'valid': False, 'reason': None}, 'None')):
            with ExitStack() as stack:
                stack.enter_context(patch.object(planning, 'plan_restore', return_value={
                    'plan_sha256': 'same', 'applicable': True, 'specifications': [],
                    'control': {'source': 'backup/control.db', 'sha256': 'expected'}}))
                stack.enter_context(patch.object(apply, '_Attempt', return_value=self._attempt()))
                stack.enter_context(patch.object(rescue, 'new_rescue_dir', return_value=self.targets.rescue_root))
                stack.enter_context(patch.object(rescue, 'take_rescue', return_value=rescue.Rescue(False, None, None, 'missing', 'absent')))
                stack.enter_context(patch.object(Path, 'is_file', return_value=False))
                stack.enter_context(patch.object(spec_bundles, 'installed_spec_bundles', side_effect=lambda *a: nullcontext({'control_may_reference': False})))
                stack.enter_context(patch.object(staging, 'clear_exact_sidecars', return_value=[]))
                stack.enter_context(patch.object(staging, 'stage_sibling', return_value=self.root / 'staged'))
                swap = stack.enter_context(patch.object(staging, 'swap_into_place', return_value={'retired': self.root / 'retired'}))
                stack.enter_context(patch.object(staging, 'quarantine'))
                stack.enter_context(patch.object(verification, 'validate_database', side_effect=[{'valid': True}, installed]))
                write = stack.enter_context(patch.object(apply, '_write_result'))
                with self.assertRaises(KaizenDenied) as caught:
                    apply.apply_restore('backup', targets=self.targets, confirm_plan='same')
                write.assert_not_called()
                self.assertEqual(swap.call_count, 1)
            with catalogue.using_language('spanish'):
                self.assertTrue(render_denial(caught.exception)['reason'].startswith(expected))

    def test_specification_defaults_translate_only_explicit_owned_map_members(self):
        keys = ('cleanup_outside', 'cleanup_reparse', 'cleanup_failed', 'changed', 'installed')
        for key in keys:
            with self.assertRaises(KaizenDenied) as caught:
                spec_bundles._deny(key, path='opaque {path} ñ')
            denied = caught.exception
            with catalogue.using_language('spanish'):
                shown = render_denial(denied)
            self.assertNotEqual(shown['reason'], spec_bundles.TEXT[key])
            self.assertNotEqual(shown['required_action'], spec_bundles.TEXT['action'])
            self.assertEqual(denied.fields['reason'], spec_bundles.TEXT[key])
            self.assertEqual(shown['path'], 'opaque {path} ñ')
        with self.assertRaises(KaizenDenied) as caught:
            spec_bundles._deny('manifest_absent')
        with catalogue.using_language('spanish'):
            self.assertEqual(render_denial(caught.exception)['reason'], spec_bundles.TEXT['manifest_absent'])

    def test_map_replacement_member_override_and_field_override_stay_opaque(self):
        original = dict(spec_bundles.TEXT)
        cases = [(patch.object(spec_bundles, 'TEXT', original), original['changed'], original['action']),
                 (patch.dict(spec_bundles.TEXT, {'changed': 'custom reason {ñ}', 'action': 'custom action'}), 'custom reason {ñ}', 'custom action')]
        for context, reason, action in cases:
            with context, self.assertRaises(KaizenDenied) as caught:
                spec_bundles._deny('changed')
            with catalogue.using_language('spanish'):
                shown = render_denial(caught.exception)
            self.assertEqual(shown['reason'], reason)
            self.assertEqual(shown['required_action'], action)
        with self.assertRaises(KaizenDenied) as caught:
            spec_bundles._deny('changed', required_action='caller action')
        with catalogue.using_language('spanish'):
            self.assertEqual(render_denial(caught.exception)['required_action'], 'caller action')

    def test_plan_and_hash_keep_caught_specification_reason_canonical(self):
        answers = []
        control = {'name': 'control.db', 'verified': True, 'expected_sha256': 'same', 'actual_sha256': 'same', 'bytes': 4, 'integrity': 'ok'}
        with ExitStack() as stack:
            for owner, name, value in ((planning, 'resolve_backup_dir', self.targets.backups_root),
                    (verification, 'load_manifest', ({'files': [{'role': 'control'}]}, 'manifest-hash')),
                    (verification, 'verify_entry', control), (verification, 'read_schema_stamp', {}),
                    (verification, 'classify_schema', {'classification': 'current'}), (verification, 'read_corpora', []),
                    (planning, '_corpora_to_prove_quiet', []), (planning, 'stale_sidecars', []),
                    (planning.process_absence, 'engine_absence', {'live': False, 'pid': None})):
                stack.enter_context(patch.object(owner, name, return_value=value))
            stack.enter_context(patch.object(planning, '_shard_dispositions', side_effect=lambda *args: ([], [])))
            stack.enter_context(patch.object(spec_bundles, 'plan_spec_bundles', side_effect=lambda *args: spec_bundles._deny('changed')))
            for language in ('english', 'spanish'):
                with catalogue.using_language(language):
                    answers.append(planning.plan_restore('backup', targets=self.targets))
        self.assertEqual(answers[0], answers[1])
        self.assertEqual(answers[0]['blockers'][0]['detail'], spec_bundles.TEXT['changed'])
        self.assertEqual(answers[0]['plan_sha256'], planning.plan_sha256(answers[0]))


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.db_recovery.apply', 'kaizen_components.db_recovery.verification',
                 'kaizen_components.db_recovery.spec_bundles', 'kaizen_components.db_recovery.rescue'],
}
