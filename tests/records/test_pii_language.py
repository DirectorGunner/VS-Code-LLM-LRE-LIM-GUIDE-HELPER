"""Optional PII failures localize owned recovery and preserve provider evidence."""
import io
from contextlib import nullcontext, redirect_stderr
from types import ModuleType, SimpleNamespace
import sys
import unittest
from unittest.mock import Mock, patch

from kaizen_components.backends import gliner_pii_backend as gliner
from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi import catalogue, runner
from kaizen_components.verify import pii_scan as pii


class PiiLanguageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))
        self.enterContext(patch.object(gliner, '_quiet', side_effect=nullcontext))

    def test_missing_optional_dependency_keeps_reason_and_exit_code(self):
        for language in ('english', 'spanish', 'english'):
            with self.subTest(language=language), catalogue.using_language(language), patch.dict(sys.modules, {'gliner2': None}):
                backend = gliner.Gliner2PiiBackend(model='opaque/{owner}')
                with self.assertRaises(KaizenDenied) as caught:
                    backend._load_locked()
            error = caught.exception
            self.assertEqual((error.code, error.exit_code), ('DENIED_BACKEND_UNAVAILABLE', 2))
            self.assertEqual(error.fields['backend'], 'gliner2')
            self.assertEqual(error.fields['reason'], str(error.__cause__))
            self.assertIsNone(backend._model_obj)
            self.assertIn('pip install -r requirements-pytorch.txt', error.fields['required_action'])
            self.assertIn('setup/PYTORCH.md', error.fields['required_action'])
            self.assertEqual(error.fields['required_action'].startswith('instala'), language == 'spanish')
            if language == 'english':
                self.assertEqual(error.fields['required_action'], 'install the opt-in extra: pip install -r requirements-pytorch.txt (see setup/PYTORCH.md)')

    def test_model_load_failure_preserves_exact_upstream_text_and_model(self):
        upstream = RuntimeError('provider {ñ}: raw --output_json')
        module = ModuleType('gliner2')
        module.GLiNER2 = SimpleNamespace(from_pretrained=Mock(side_effect=upstream))
        for language in ('english', 'spanish'):
            with catalogue.using_language(language), patch.dict(sys.modules, {'gliner2': module}):
                backend = gliner.Gliner2PiiBackend(model='opaque/{owner}')
                with self.assertRaises(KaizenDenied) as caught:
                    backend._load_locked()
            error = caught.exception
            self.assertEqual((error.code, error.exit_code), ('DENIED_BACKEND_MODEL', 2))
            self.assertEqual(error.fields['reason'], str(upstream))
            self.assertEqual(error.fields['model'], 'opaque/{owner}')
            self.assertIs(error.__cause__, upstream)
            self.assertIsNone(backend._model_obj)
            self.assertIn('DEVMODELS1', error.fields['required_action'])
            if language == 'english':
                self.assertEqual(error.fields['required_action'], 'check the model name; first use downloads weights (set DEVMODELS1, see setup/PYTORCH.md)')
            else:
                self.assertIn('nombre del modelo', error.fields['required_action'])

    def test_actual_public_scan_refuses_before_record_write(self):
        from kaizen_components import backends
        from kaizen_components.verify import service
        backend = gliner.Gliner2PiiBackend()
        payload = {'prompt': 'synthetic text with no personal data'}
        output = io.StringIO()
        with catalogue.using_language('spanish'), patch.dict(sys.modules, {'gliner2': None}), \
                patch.object(backends, 'get_pii_backend', return_value=backend), patch.object(service, '_payload', return_value=payload), \
                patch.object(pii, 'write_tx') as writes, redirect_stderr(output):
            self.assertEqual(runner.savmi_main(['verify', 'audit', 'pii_scan']), 2)
        writes.assert_not_called()
        self.assertIn('DENIED_BACKEND_UNAVAILABLE', output.getvalue())
        self.assertIn('instala', output.getvalue())

    def test_advisory_spans_labels_and_hashes_do_not_depend_on_language(self):
        backend = Mock()
        backend.scan.return_value = [{'label': 'opaque {provider}', 'start': 0, 'end': 3}]
        answers = []
        for language in ('english', 'spanish'):
            with catalogue.using_language(language):
                answers.append(pii.advisory_pii_scan('abc xyz', backend=backend))
        self.assertEqual(answers[0], answers[1])
        self.assertEqual(answers[0][0]['label'], 'opaque {provider}')
        self.assertEqual(set(answers[0][0]), {'source', 'label', 'span_hash'})
        self.assertEqual(len(answers[0][0]['span_hash']), 64)


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.backends.gliner_pii_backend', 'kaizen_components.verify.pii_scan'],
}
