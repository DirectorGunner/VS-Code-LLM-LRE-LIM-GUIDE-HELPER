"""C11 local-model discovery, persistence, and repair tests."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from tests._harness import IsolatedDBTest
from kaizen_components.model_catalog import discover_target_descriptors


class ModelCatalogTest(IsolatedDBTest):
    def setUp(self) -> None:
        super().setUp()
        self.devroot = Path(tempfile.mkdtemp(prefix="kaizen-models-"))
        self.addCleanup(shutil.rmtree, self.devroot, ignore_errors=True)
        self.workspace = str(self.root / "workspace")

    def _gguf(self, root: Path | None = None, name: str = "tiny.gguf") -> Path:
        path = (root or (self.devroot / "models")) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"GGUF-test")
        return path

    def _hf(self, model_id: str, architecture: str) -> Path:
        owner, repository = model_id.split("/", 1)
        snapshot = self.devroot / "models" / "hub" / f"models--{owner}--{repository}" / "snapshots" / "fixture"
        snapshot.mkdir(parents=True)
        (snapshot / "config.json").write_text(json.dumps({"architectures": [architecture]}), encoding="utf-8")
        (snapshot / "model.safetensors").write_bytes(b"safetensors-test")
        (snapshot / "tokenizer.json").write_text("{}", encoding="utf-8")
        return snapshot

    def _ollama(self) -> tuple[str, Path, Path]:
        content = b"ollama-blob"
        digest = hashlib.sha256(content).hexdigest()
        model_id = "registry.ollama.ai/library/tiny:latest"
        root = self.devroot / "Ollama" / "models"
        manifest = root / "manifests" / "registry.ollama.ai" / "library" / "tiny" / "latest"
        blob = root / "blobs" / f"sha256-{digest}"
        manifest.parent.mkdir(parents=True)
        blob.parent.mkdir(parents=True)
        blob.write_bytes(content)
        manifest.write_text(json.dumps({
            "config": {"digest": f"sha256:{digest}", "size": len(content)},
            "layers": [],
        }), encoding="utf-8")
        return model_id, manifest, blob

    def _check(self) -> dict[str, object]:
        rc, payload = self.kz(
            "C11", "--action", "check", "--workspace-root", self.workspace,
            env={"DEVROOT": str(self.devroot)},
        )
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload["status"], "OK", payload)
        return payload

    def _targets(self) -> dict[str, dict[str, object]]:
        rc, payload = self.kz("C9", "--workspace-root", self.workspace)
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload["status"], "OK", payload)
        return {target["id"]: target for target in payload["provider_targets"]}

    def test_c11_persists_exact_ollama_gguf_and_hf_locations(self) -> None:
        ollama_id, manifest, blob = self._ollama()
        gguf = self._gguf()
        snapshot = self._hf("owner/chat", "FixtureForCausalLM")
        self._check()

        targets = self._targets()
        ollama = next(model for model in targets["ollama"]["models"] if model["id"] == ollama_id)
        self.assertEqual(ollama["locations"], [str(manifest), str(blob)])
        self.assertEqual(ollama["availability"]["state"], "available")
        llama = next(model for model in targets["llama_cpp"]["models"] if model["id"] == gguf.name)
        self.assertEqual(llama["locations"], [str(gguf)])
        transformers = next(model for model in targets["transformers"]["models"] if model["id"] == "owner/chat")
        self.assertEqual(transformers["locations"][0], str(snapshot))
        self.assertEqual(transformers["compatibility"], "chat")

    def test_explicit_external_relink_survives_the_next_check(self) -> None:
        original = self._gguf()
        self._check()
        original.unlink()
        self._check()
        missing = next(model for model in self._targets()["llama_cpp"]["models"] if model["id"] == original.name)
        self.assertEqual(missing["availability"]["code"], "DENIED_MODEL_ASSET_MISSING")

        external_root = Path(tempfile.mkdtemp(prefix="kaizen-external-model-"))
        self.addCleanup(shutil.rmtree, external_root, ignore_errors=True)
        external = self._gguf(external_root)
        rc, relinked = self.kz(
            "C11", "--action", "relink", "--workspace-root", self.workspace,
            "--target-id", "llama_cpp", "--model-id", original.name, "--path", str(external),
            env={"DEVROOT": str(self.devroot)},
        )
        self.assertEqual(rc, 0, relinked)
        self.assertEqual(relinked["status"], "OK", relinked)
        self._check()
        restored = next(model for model in self._targets()["llama_cpp"]["models"] if model["id"] == original.name)
        self.assertEqual(restored["locations"], [str(external)])
        self.assertEqual(restored["availability"]["state"], "available")

    def test_delete_removes_only_a_missing_persisted_record(self) -> None:
        model = self._gguf()
        self._check()
        model.unlink()
        self._check()
        rc, deleted = self.kz(
            "C11", "--action", "delete", "--workspace-root", self.workspace,
            "--target-id", "llama_cpp", "--model-id", model.name,
            env={"DEVROOT": str(self.devroot)},
        )
        self.assertEqual(rc, 0, deleted)
        self.assertEqual(deleted["status"], "OK", deleted)
        self.assertNotIn(model.name, [entry["id"] for entry in self._targets()["llama_cpp"]["models"]])

    def test_hf_compatibility_and_installed_runtime_are_independent_facts(self) -> None:
        self._hf("owner/chat", "FixtureForConditionalGeneration")
        self._hf("owner/embed", "FixtureModel")
        available_modules = {"torch", "transformers", "safetensors"}
        with mock.patch.dict(os.environ, {"DEVROOT": str(self.devroot)}), mock.patch(
            "kaizen_components.model_catalog.importlib.util.find_spec",
            side_effect=lambda name: object() if name in available_modules else None,
        ):
            models = {model["id"]: model for model in discover_target_descriptors()["transformers"]["models"]}
        self.assertEqual(models["owner/chat"]["availability"]["state"], "available")
        self.assertEqual(models["owner/chat"]["runtime_ids"], ["transformers"])
        self.assertEqual(models["owner/embed"]["compatibility"], "non_chat")
        self.assertEqual(models["owner/embed"]["availability"]["code"], "DENIED_MODEL_NOT_CHAT_COMPATIBLE")
