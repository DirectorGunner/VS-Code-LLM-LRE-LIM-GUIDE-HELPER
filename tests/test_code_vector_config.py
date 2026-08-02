"""Q12 runtime and model configuration tests."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tests._harness import REPO_ROOT
from tests._fixture_isolation import inherited_test_root
from kaizen_components.code_vectors.configuration import load_code_vector_configuration
from kaizen_components.denials import KaizenDenied


WORK_ROOT = inherited_test_root()
VALID_CONFIGURATION = """schema_version = 1

[code_vectors]
embedding_runtime = "PyTorch"
embedding_model = "models/hub/models--Qwen--Qwen3-Embedding-8B"
reranker_runtime = "PyTorch"
reranker_model = "models/hub/models--Qwen--Qwen3-Reranker-8B"
"""


class CodeVectorConfigurationTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(dir=WORK_ROOT)
        self.addCleanup(temporary.cleanup)
        self.workspace = Path(temporary.name)
        self.devroot = self.workspace / "devroot"
        self.devroot.mkdir()

    def _write(self, text: str) -> None:
        (self.workspace / "configuration.toml").write_text(text, encoding="utf-8")

    def test_exact_q12_selection_loads(self) -> None:
        self._write(VALID_CONFIGURATION)

        selected = load_code_vector_configuration(self.workspace, self.devroot)

        self.assertEqual(
            selected.payload(),
            {
                "embedding_runtime": "PyTorch",
                "embedding_model": "models/hub/models--Qwen--Qwen3-Embedding-8B",
                "reranker_runtime": "PyTorch",
                "reranker_model": "models/hub/models--Qwen--Qwen3-Reranker-8B",
            },
        )

    def test_missing_or_unknown_key_is_denied(self) -> None:
        for text in (
            VALID_CONFIGURATION.replace(
                'reranker_model = "models/hub/models--Qwen--Qwen3-Reranker-8B"\n',
                "",
            ),
            VALID_CONFIGURATION + 'extra_runtime = "unsupported"\n',
        ):
            with self.subTest(text=text):
                self._write(text)
                with self.assertRaises(KaizenDenied) as raised:
                    load_code_vector_configuration(self.workspace, self.devroot)
                self.assertEqual(raised.exception.code, "DENIED_Q12_CONFIGURATION")

    def test_unsupported_runtime_or_model_is_denied(self) -> None:
        for old, new, field in (
            ('embedding_runtime = "PyTorch"', 'embedding_runtime = "llama.cpp"', "embedding_runtime"),
            ("models--Qwen--Qwen3-Embedding-8B", "models--Qwen--Other", "embedding_model"),
            ('reranker_runtime = "PyTorch"', 'reranker_runtime = "Transformers"', "reranker_runtime"),
            ("models--Qwen--Qwen3-Reranker-8B", "models--Qwen--Other", "reranker_model"),
        ):
            with self.subTest(field=field):
                self._write(VALID_CONFIGURATION.replace(old, new, 1))
                with self.assertRaises(KaizenDenied) as raised:
                    load_code_vector_configuration(self.workspace, self.devroot)
                self.assertEqual(raised.exception.code, "DENIED_Q12_CONFIGURATION")
                self.assertEqual(raised.exception.fields["field"], field)

    def test_missing_or_invalid_configuration_is_denied(self) -> None:
        with self.assertRaises(KaizenDenied):
            load_code_vector_configuration(self.workspace, self.devroot)
        self._write("schema_version = 1\n[code_vectors\n")
        with self.assertRaises(KaizenDenied):
            load_code_vector_configuration(self.workspace, self.devroot)


if __name__ == "__main__":
    unittest.main()
