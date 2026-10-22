"""Advisory backend human denials preserve canonical wire and opaque provider evidence."""
from contextlib import nullcontext
import copy
import io
import json
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

from kaizen_components import backends, output, quiet
from kaizen_components.backends import transformers_backend as transformers
from kaizen_components.backends.ollama import OllamaTextBackend
from kaizen_components.backends.openai_compat import OpenAICompatClient
from kaizen_components.backends.openai_compatibility import embeddings
from kaizen_components.denial_display import render_denial
from kaizen_components.denials import KaizenDenied
from kaizen_components.improve import lab
from kaizen_components.savmi import catalogue


class BackendMessageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))
        self.enterContext(patch.object(quiet, 'quiet_stderr', side_effect=lambda *_args: nullcontext()))

    def denied(self, operation):
        with self.assertRaises(KaizenDenied) as caught:
            operation()
        return caught.exception

    def bilingual(self, denied, field, english, spanish):
        before = copy.deepcopy(denied.payload())
        self.assertEqual(before[field], english)
        self.assertEqual(denied.args, (denied.code,))
        self.assertEqual(denied.exit_code, 2)
        with catalogue.using_language('english'):
            self.assertEqual(render_denial(denied), before)
        with catalogue.using_language('spanish'):
            human = render_denial(denied)
        self.assertIn(spanish, human[field])
        self.assertEqual(denied.payload(), before)
        stream = io.StringIO()
        with patch('sys.stderr', stream):
            output.emit_error(denied.payload(), as_json=True)
        self.assertEqual(json.loads(stream.getvalue()), before)
        return human

    def fake_libraries(self, error):
        torch = ModuleType('torch')
        torch.float32 = 'opaque-dtype'
        library = ModuleType('transformers')
        library.AutoTokenizer = Mock()
        library.AutoTokenizer.from_pretrained.side_effect = error
        library.AutoModelForCausalLM = Mock()
        return {'torch': torch, 'transformers': library}

    def test_missing_transformer_extra_preserves_import_error(self):
        backend = transformers.TransformersTextBackend(model='opaque/model')
        with patch.dict(sys.modules, {'torch': None, 'transformers': None}):
            denied = self.denied(backend._load)
        self.bilingual(denied, 'required_action',
                       'install the opt-in extra: pip install -r requirements-pytorch.txt (see setup/PYTORCH.md)',
                       'complemento opcional')
        self.assertEqual(denied.fields['reason'], str(denied.__cause__))
        self.assertEqual(denied.fields['backend'], 'transformers')

    def test_model_load_failure_preserves_provider_reason_and_model(self):
        error = RuntimeError('tokenizer output omitted input_ids')
        backend = transformers.TransformersTextBackend(model='owner/ñ')
        with patch.dict(sys.modules, self.fake_libraries(error)), patch.object(transformers, '_resolve_device', return_value='cpu'):
            denied = self.denied(backend._load)
        human = self.bilingual(denied, 'required_action',
            'check the model name and VRAM budget; first use downloads weights (set DEVMODELS1, see setup/PYTORCH.md)',
            'memoria VRAM disponible')
        self.assertIs(denied.__cause__, error)
        self.assertEqual(human['reason'], str(error))
        self.assertEqual(human['model'], 'owner/ñ')

    def test_private_persisted_local_remedy_stays_canonical(self):
        error = RuntimeError('opaque local model failure')
        backend = transformers.TransformersTextBackend(model='owner/model', model_path='owner/path')
        with patch.dict(sys.modules, self.fake_libraries(error)), patch.object(transformers, '_resolve_device', return_value='cpu'):
            denied = self.denied(backend._load)
        with catalogue.using_language('spanish'):
            self.assertEqual(render_denial(denied), denied.payload())
        self.assertEqual(denied.fields['required_action'], 'restore the exact persisted local snapshot and check the VRAM budget')

    def test_tokenizer_missing_input_ids_refuses_before_generation(self):
        backend = transformers.TransformersTextBackend(model='owner/model')
        backend._model_obj = SimpleNamespace(device='cpu', generate=Mock())
        backend._tokenizer = Mock()
        backend._tokenizer.apply_chat_template.return_value = {}
        denied = self.denied(lambda: backend.chat('opaque prompt', max_tokens=512))
        self.bilingual(denied, 'reason', 'tokenizer output omitted input_ids', 'tokenizador omitió input_ids')
        backend._model_obj.generate.assert_not_called()

    def public_lab_denial(self, raw, *, client_changes=None):
        backend = OllamaTextBackend(base_url='http://127.0.0.1:11434/v1', model='owner/model')
        for name, value in (client_changes or {}).items():
            setattr(backend.client, name, value)
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = raw
        with patch.object(backends, 'get_text_backend', return_value=backend), \
                patch.object(lab, '_require_contract', return_value='rule'), \
                patch.object(lab, 'search_lab_cases', return_value={'records': [
                    {'id': 'case', 'summary': 'opaque summary', 'expected_json': 'opaque rubric', 'body': ''}]}), \
                patch.object(lab, 'fetch_all', return_value=[('proposal', 'title', 'opaque candidate')]), \
                patch.object(lab, 'write_tx') as transaction, patch.object(embeddings, 'http_open', return_value=response) as opener:
            denied = self.denied(lambda: lab.lab_evaluate({'contract': 'rule'}))
        opener.assert_called_once()
        transaction.assert_not_called()
        sent = json.loads(opener.call_args.args[0].data)
        self.assertEqual((sent['model'], sent['max_tokens'], sent['temperature'], sent['stream']), ('owner/model', 512, 0, False))
        self.assertNotIn('tools', sent)
        self.assertIn('opaque candidate', sent['messages'][0]['content'])
        return denied, response

    def test_actual_lab_rejects_unreadable_nonobject_and_oversized_response_before_write(self):
        cases = [(b'\xff', {}, 'response was not UTF-8 JSON', 'JSON en UTF-8'),
                 (b'[]', {}, 'non-object response', 'no es un objeto'),
                 (b'123456789', {'_BODY_MAX_BYTES': 8}, 'response body exceeds 32 MiB', 'supera 32 MiB')]
        for raw, changes, english, spanish in cases:
            with self.subTest(english=english):
                denied, response = self.public_lab_denial(raw, client_changes=changes)
                human = self.bilingual(denied, 'reason', english, spanish)
                self.assertIn('revise la URL y el modelo', human['required_action'])
                self.assertEqual(denied.fields['path'], '/chat/completions')
                self.assertEqual(response.read.call_count, 1)

    def test_actual_lab_multiple_choices_has_owned_human_reason(self):
        denied, _response = self.public_lab_denial(json.dumps({'choices': [{}, {}]}).encode())
        self.bilingual(denied, 'reason', 'multiple choices are unsupported', 'varias alternativas')

    def test_actual_lab_model_identity_remedy_preserves_exact_wire_identity(self):
        denied, _response = self.public_lab_denial(json.dumps({'model': 'different/model'}).encode())
        self.assertEqual(denied.code, 'DENIED_MODEL_MISMATCH')
        self.bilingual(denied, 'required_action', "start a new conversation after selecting the provider's exact model id",
                       'identificador exacto del modelo del proveedor')

    def test_actual_lab_reasoning_type_and_limit_refuse_before_write(self):
        for reasoning, changes, english, spanish in (
            (3, {}, 'reasoning must be one text field', 'único campo de texto'),
            ('ñ' * 5, {'_THINKING_MAX_BYTES': 8}, 'reasoning exceeds 1 MiB', 'supera 1 MiB'),
        ):
            raw = json.dumps({'choices': [{'message': {'content': 'opaque completion', 'reasoning': reasoning}}]}).encode()
            denied, _response = self.public_lab_denial(raw, client_changes=changes)
            self.bilingual(denied, 'reason', english, spanish)

    def test_unknown_matching_malformed_detail_stays_opaque(self):
        client = OpenAICompatClient('http://127.0.0.1/opaque')
        denied = client._malformed('/opaque', 'non-object response')
        with catalogue.using_language('spanish'):
            human = render_denial(denied)
        self.assertEqual(human['reason'], 'non-object response')
        self.assertIn('revise la URL y el modelo', human['required_action'])
        self.assertEqual(denied.fields['required_action'],
                         'the endpoint responded but not with the OpenAI-compatible shape; check the URL and model')

    def test_wire_observer_keeps_exact_malformed_bytes(self):
        raw = b'["opaque provider bytes \\u00f1"]'
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = raw
        observer = Mock()
        client = OpenAICompatClient('http://127.0.0.1/opaque')
        with patch.object(embeddings, 'http_open', return_value=response):
            denied = self.denied(lambda: client._post('/chat/completions', {'model': 'owner/model'}, wire_observer=observer))
        observer.assert_called_once_with('response', raw)
        self.bilingual(denied, 'reason', 'non-object response', 'no es un objeto')


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.backends.transformers_backend',
                 'kaizen_components.backends.openai_compatibility.embeddings',
                 'kaizen_components.backends.openai_compatibility.chat'],
}
