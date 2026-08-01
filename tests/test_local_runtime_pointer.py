"""ARC-021 engine-side runtime-pointer reads: validation, precedence, and fail-closed fallback."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from tests._harness import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT))

from kaizen_components.orchestration.local_runtime_pointer import (  # noqa: E402
    MAX_ACTIVE_BYTES,
    read_active_pointer,
)


def write_pointer(devroot: Path, subdir: str, value: dict) -> Path:
    """Write one pointer JSON beneath a temp DEVROOT platform root."""
    root = devroot / subdir
    root.mkdir(parents=True, exist_ok=True)
    path = root / "active.json"
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def valid_pointer(platform: str = "ollama", base_url: str = "http://127.0.0.1:11434/v1") -> dict:
    """Return a minimal valid extension-written pointer body."""
    return {"schema_version": 1, "platform": platform, "runtime": platform,
            "selection_id": "official@v1.0+cuda", "base_url": base_url}


class PointerValidationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.devroot = Path(tempfile.mkdtemp(prefix="kaizen-devroot-"))
        self.addCleanup(self._cleanup)
        self.issues: list[str] = []

    def _cleanup(self) -> None:
        import shutil
        shutil.rmtree(self.devroot, ignore_errors=True)

    def read(self, platform_id: str = "ollama"):
        return read_active_pointer(platform_id, devroot=self.devroot, on_issue=self.issues.append)

    def test_valid_ollama_pointer_resolves(self):
        write_pointer(self.devroot, "Ollama", valid_pointer())
        pointer = self.read()
        self.assertIsNotNone(pointer)
        self.assertEqual(pointer.base_url, "http://127.0.0.1:11434/v1")
        self.assertEqual(pointer.selection_id, "official@v1.0+cuda")
        self.assertEqual(self.issues, [])

    def test_valid_llamacpp_pointer_resolves_for_openai_compatible(self):
        write_pointer(self.devroot, "llama.cpp", valid_pointer("llama.cpp", "http://127.0.0.1:8080/v1"))
        pointer = self.read("openai_compatible")
        self.assertIsNotNone(pointer)
        self.assertEqual(pointer.base_url, "http://127.0.0.1:8080/v1")

    def test_missing_pointer_is_silently_absent(self):
        self.assertIsNone(self.read())
        self.assertEqual(self.issues, [])

    def test_wrong_platform_is_reported_and_absent(self):
        write_pointer(self.devroot, "Ollama", valid_pointer("llama.cpp"))
        self.assertIsNone(self.read())
        self.assertEqual(len(self.issues), 1)

    def test_wrong_schema_version_is_reported(self):
        body = valid_pointer()
        body["schema_version"] = 2
        write_pointer(self.devroot, "Ollama", body)
        self.assertIsNone(self.read())
        self.assertTrue(self.issues)

    def test_non_loopback_base_url_is_reported(self):
        for bad in ("http://0.0.0.0:11434/v1", "https://127.0.0.1:11434/v1",
                    "http://127.0.0.1:11434/api", "http://user:pw@127.0.0.1:11434/v1",
                    "http://127.0.0.1/v1"):
            self.issues.clear()
            write_pointer(self.devroot, "Ollama", valid_pointer(base_url=bad))
            self.assertIsNone(self.read(), bad)
            self.assertTrue(self.issues, bad)

    def test_oversized_pointer_is_reported(self):
        body = valid_pointer()
        body["padding"] = "x" * MAX_ACTIVE_BYTES
        write_pointer(self.devroot, "Ollama", body)
        self.assertIsNone(self.read())
        self.assertTrue(self.issues)

    def test_malformed_json_is_reported(self):
        root = self.devroot / "Ollama"
        root.mkdir(parents=True, exist_ok=True)
        (root / "active.json").write_text("{not json", encoding="utf-8")
        self.assertIsNone(self.read())
        self.assertTrue(self.issues)

    def test_unknown_platform_returns_none(self):
        self.assertIsNone(read_active_pointer("vllm", devroot=self.devroot))


class BindingPrecedenceTest(unittest.TestCase):
    """Env override -> pointer -> default, proven through the supervisor binding resolver."""

    def setUp(self) -> None:
        self.devroot = Path(tempfile.mkdtemp(prefix="kaizen-devroot-"))
        self.addCleanup(self._cleanup)

    def _cleanup(self) -> None:
        import shutil
        shutil.rmtree(self.devroot, ignore_errors=True)

    def test_env_override_outranks_pointer_and_pointer_outranks_default(self):
        from unittest import mock

        from kaizen_components.orchestration import local_runtime_pointer as P
        from kaizen_components.orchestration.supervisor import Supervisor

        write_pointer(self.devroot, "Ollama", valid_pointer(base_url="http://127.0.0.1:23456/v1"))
        sup = Supervisor.__new__(Supervisor)  # binding resolver only; no boot
        sup.log = lambda _msg: None  # type: ignore[method-assign]
        with mock.patch.object(P, "resolve_devroot", return_value=self.devroot):
            with mock.patch.dict("os.environ", {"KAIZEN_LLM_BASE_URL": "http://127.0.0.1:34567/v1"}):
                bound = sup._local_platform_binding("ollama")
                self.assertEqual(bound.base_url, "http://127.0.0.1:34567/v1")
            with mock.patch.dict("os.environ", {"KAIZEN_LLM_BASE_URL": ""}):
                bound = sup._local_platform_binding("ollama")
                self.assertEqual(bound.base_url, "http://127.0.0.1:23456/v1")

    def test_openai_compatible_requires_env_or_pointer(self):
        from unittest import mock

        from kaizen_components.orchestration import local_runtime_pointer as P
        from kaizen_components.orchestration.supervisor import Supervisor

        sup = Supervisor.__new__(Supervisor)
        sup.log = lambda _msg: None  # type: ignore[method-assign]
        with mock.patch.object(P, "resolve_devroot", return_value=self.devroot):
            with mock.patch.dict("os.environ", {"KAIZEN_OPENAI_COMPAT_BASE_URL": ""}):
                self.assertIsNone(sup._local_platform_binding("openai_compatible"))
                write_pointer(self.devroot, "llama.cpp",
                              valid_pointer("llama.cpp", "http://127.0.0.1:8080/v1"))
                bound = sup._local_platform_binding("openai_compatible")
                self.assertEqual(bound.base_url, "http://127.0.0.1:8080/v1")


if __name__ == "__main__":
    unittest.main()
