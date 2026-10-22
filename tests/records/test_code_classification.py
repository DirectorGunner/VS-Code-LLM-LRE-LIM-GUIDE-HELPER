"""Classification ownership stays outside canonical dataclass fields and audit evidence."""
import copy
import os
import tempfile
from dataclasses import asdict, fields, FrozenInstanceError, replace
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.savmi import catalogue
from kaizen_components import code_classification as classification
from kaizen_components.verify.code_audit import command
from kaizen_components.verify import code_line_audit_scan as scan


class CodeClassificationChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))
        self.root = Path(__file__).resolve().parents[2]

    def _classification(self, relative, *, link=False):
        with patch.object(classification, '_is_link', return_value=link), \
                patch.object(classification, 'data_folder_keys', return_value=('owned',)), \
                patch.object(Path, 'open', side_effect=OSError('external {ñ}')):
            return classification.classify_file(self.root / relative, self.root)

    def _denied(self, result, *, full=False):
        error = classification.NonCodeTargetError(self.root / 'opaque {ñ}', result)
        operation = command._run_audit if full else command.limit_findings
        with patch.object(command, '_workspace', side_effect=error), patch.object(command, 'begin_run') as begin, \
                self.assertRaises(KaizenDenied) as caught:
            operation(SimpleNamespace())
        begin.assert_not_called()
        self.assertIs(caught.exception.__cause__, error)
        return caught.exception

    def test_all_owned_negative_reasons_preserve_dataclass_contract_and_translate_human_denials(self):
        cases = [
            ('linked.py', True, 'link', 'links and junctions are excluded', 'enlaces y uniones'),
            ('owned/code.py', False, 'private-or-runtime', 'owned/ is always excluded', 'owned/ siempre se excluye'),
            ('node_modules/code.py', False, 'dependency-build-cache-vcs', 'node_modules/ is always excluded', 'node_modules/ siempre se excluye'),
            ('package-lock.json', False, 'generated-artifact', 'generated lock/data artifacts are excluded', 'artefactos generados'),
            ('README.md', False, 'governance-or-documentation', 'governance and documentation files are excluded', 'gobernanza y documentación'),
            ('docs/page.html', False, 'documentation-html', 'documentation HTML is excluded', 'HTML de documentación'),
            ('script', False, 'unreadable', 'file could not be inspected: external {ñ}', 'inspeccionar el archivo: external {ñ}'),
            ('asset.unknown', False, 'unsupported-role', 'file role is not an authored code role', 'código de autoría'),
        ]
        for relative, link, role, reason, spanish in cases:
            with self.subTest(relative=relative):
                selected = self._classification(relative, link=link)
                canonical = classification.CodeClassification(False, role, reason)
                self.assertEqual(selected, canonical)
                self.assertEqual(repr(selected), repr(canonical))
                self.assertEqual(asdict(selected), {'is_code': False, 'role': role, 'reason': reason})
                self.assertEqual([field.name for field in fields(selected)], ['is_code', 'role', 'reason'])
                denied = self._denied(selected)
                before = denied.payload()
                with catalogue.using_language('english'):
                    self.assertEqual(render_denial(denied)['reason'], reason)
                with catalogue.using_language('spanish'):
                    self.assertIn(spanish, render_denial(denied)['reason'])
                self.assertEqual(denied.payload(), before)
                self.assertEqual(before['reason'], reason)
                self.assertEqual(before['classification'], role)

    def test_a_folder_whose_own_gitignore_ignores_everything_holds_generated_files(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory(
            dir=os.environ.get('KAIZEN_TEST_FIXTURE_ROOT'), prefix='self-ignored-'))).resolve()
        (root / 'plugin' / 'types' / 'tools').mkdir(parents=True)
        (root / 'plugin' / 'types' / '.gitignore').write_bytes(b'# made by the tool\n*\n')
        (root / 'plugin' / 'types' / 'tools' / 'index.d.ts').write_bytes(b'export {};\n')
        (root / 'plugin' / 'kept').mkdir()
        (root / 'plugin' / 'kept' / '.gitignore').write_bytes(b'*.log\n')
        (root / 'plugin' / 'kept' / 'hook.js').write_bytes(b'export {};\n')
        with patch.object(classification, 'data_folder_keys', return_value=()), \
                patch.object(scan, 'data_folder_keys', return_value=()):
            generated = classification.classify_file(root / 'plugin' / 'types' / 'tools' / 'index.d.ts', root)
            kept = classification.classify_file(root / 'plugin' / 'kept' / 'hook.js', root)
            found = scan.discover_code_files(root)
        self.assertEqual((generated.is_code, generated.role, generated.reason),
                         (False, 'generated-artifact', 'plugin/types/ ignores all of its content in its own .gitignore'))
        with catalogue.using_language('spanish'):
            self.assertIn('ignora todo su contenido', render_denial(self._denied(generated))['reason'])
        self.assertEqual(kept, classification.CodeClassification(True, 'authored-source', 'recognized authored source'))
        self.assertEqual(found, (root / 'plugin' / 'kept' / 'hook.js',))

    def test_copied_records_keep_explicit_ownership_but_dataclass_reconstruction_is_opaque(self):
        original = self._classification('README.md')
        for copied in (copy.copy(original), copy.deepcopy(original)):
            with catalogue.using_language('spanish'):
                self.assertIn('gobernanza', render_denial(self._denied(copied))['reason'])
        rebuilt = replace(original)
        with catalogue.using_language('spanish'):
            self.assertEqual(render_denial(self._denied(rebuilt))['reason'], original.reason)
        with self.assertRaises(FrozenInstanceError):
            original.reason = 'changed'

    def test_custom_or_changed_reasons_never_gain_translation_by_matching_text(self):
        selected = self._classification('README.md')
        custom = classification.CodeClassification(False, selected.role, selected.reason)
        with catalogue.using_language('spanish'):
            self.assertEqual(render_denial(self._denied(custom))['reason'], selected.reason)
        object.__setattr__(selected, 'reason', 'operator override {ñ}')
        with catalogue.using_language('spanish'):
            self.assertEqual(render_denial(self._denied(selected))['reason'], 'operator override {ñ}')

    def test_both_public_catches_preserve_canonical_composed_exception_and_path(self):
        selected = self._classification('README.md')
        for full in (False, True):
            denied = self._denied(selected, full=full)
            self.assertEqual(denied.code, 'DENIED_CODE_AUDIT_NON_CODE_TARGET')
            self.assertEqual(denied.exit_code, 2)
            expected = 'opaque {ñ}: ' + selected.reason
            self.assertEqual(denied.__cause__.args, (expected,))
            self.assertEqual(denied.fields['path'], 'opaque {ñ}')
            with catalogue.using_language('spanish'):
                self.assertIn('gobernanza', render_denial(denied)['reason'])

    def test_started_audit_keeps_incomplete_evidence_canonical(self):
        selected = self._classification('README.md')
        error = classification.NonCodeTargetError(self.root / 'README.md', selected)
        run = SimpleNamespace(run_id='opaque')
        with patch.object(command, '_workspace', return_value=self.root), patch.object(command, '_devroot', return_value=self.root), \
                patch.object(command, '_target_paths', return_value=()), patch.object(command, 'begin_run', return_value=run), \
                patch.object(command, 'load_audit_limits', side_effect=error), patch.object(command, 'mark_incomplete') as incomplete, \
                self.assertRaises(KaizenDenied) as caught:
            command._run_audit(SimpleNamespace())
        incomplete.assert_called_once_with(run, 'DENIED_CODE_AUDIT_NON_CODE_TARGET', str(error))
        with catalogue.using_language('spanish'):
            self.assertIn('gobernanza', render_denial(caught.exception)['reason'])
        self.assertEqual(caught.exception.fields['reason'], selected.reason)

    def test_discovery_summary_keys_remain_canonical_under_spanish(self):
        summary = {}
        with catalogue.using_language('spanish'), \
                patch.object(Path, 'resolve', autospec=True, side_effect=lambda path, strict=False: path), \
                patch.object(Path, 'is_dir', return_value=True), patch.object(Path, 'exists', return_value=True), \
                patch.object(Path, 'is_file', return_value=False), patch.object(scan, '_is_link', return_value=False), \
                patch.object(classification, '_is_link', return_value=False), patch.object(classification, 'data_folder_keys', return_value=()), \
                patch.object(scan, 'data_folder_keys', return_value=()), \
                patch.object(scan.os, 'walk', return_value=iter([(str(self.root), [], ['README.md'])])):
            found = scan.discover_code_files(self.root, classification_summary=summary)
        self.assertEqual(found, ())
        self.assertEqual(summary, {'governance and documentation files are excluded': 1})

    def test_positive_classification_keeps_original_fields_without_hidden_reason_recipe(self):
        selected = self._classification('module.py')
        self.assertEqual(selected, classification.CodeClassification(True, 'authored-source', 'recognized authored source'))
        self.assertFalse(hasattr(selected, '_kaizen_reason_message'))


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.code_classification', 'kaizen_components.verify.code_audit.command'],
}
