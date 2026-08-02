"""Unit tests for extension/build_vsix.py packaging — failure gates, reproducibility, provider-neutral allowlist."""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from kaizen_components.workspace_allocation import (
    allocate_test_component,
    cleanup_test_component,
    cleanup_test_context,
    resolve_test_context,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
EXTENSION_ROOT = REPO_ROOT / "extension"
_SPEC = importlib.util.spec_from_file_location("kaizen_extension_build_vsix", EXTENSION_ROOT / "build_vsix.py")
if _SPEC is None or _SPEC.loader is None:
    raise RuntimeError("extension build_vsix.py could not be loaded")
build_vsix = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(build_vsix)


class BuildVsixEntrypointTest(unittest.TestCase):
    def make_root(self) -> tempfile.TemporaryDirectory[str]:
        """Allocate one strict component beneath the inherited run root."""
        context = resolve_test_context(REPO_ROOT)
        if context.outer:
            self.addCleanup(cleanup_test_context, context)
        out = allocate_test_component(context, "fixtures", "vsix-")
        self.addCleanup(cleanup_test_component, context, out)
        temporary = tempfile.TemporaryDirectory(prefix="vsix-test-", dir=out)
        return temporary

    def test_missing_extension_entry_fails_before_packaging(self) -> None:
        with self.make_root() as raw:
            root = Path(raw)
            (root / "package.json").write_text(json.dumps({}), encoding="utf-8")
            (root / "out" / "src").mkdir(parents=True)
            (root / "out" / "src" / "other.js").write_text("", encoding="utf-8")
            error = io.StringIO()
            with mock.patch.object(build_vsix, "HERE", root), contextlib.redirect_stderr(error):
                self.assertEqual(build_vsix.main(), 1)
            self.assertIn("out/src/extension.js is missing", error.getvalue())
            self.assertEqual(list(root.glob("*.vsix")), [])

    def test_missing_webview_entry_fails_before_packaging(self) -> None:
        with self.make_root() as raw:
            root = Path(raw)
            (root / "package.json").write_text(json.dumps({}), encoding="utf-8")
            (root / "out" / "src").mkdir(parents=True)
            (root / "out" / "src" / "extension.js").write_text("", encoding="utf-8")
            (root / "out" / "webview").mkdir(parents=True)
            error = io.StringIO()
            with mock.patch.object(build_vsix, "HERE", root), contextlib.redirect_stderr(error):
                self.assertEqual(build_vsix.main(), 1)
            self.assertIn("out/webview/main.js is missing", error.getvalue())
            self.assertEqual(list(root.glob("*.vsix")), [])

    def test_relative_compiled_dependency_must_be_in_declared_inventory(self) -> None:
        files = [
            ("extension/out/src/extension.js", b'const missing = require("./missingRuntimeDependency");'),
            ("extension/out/webview/main.js", b'import "./missingWebviewDependency.js";'),
        ]
        self.assertEqual(
            build_vsix._missing_relative_js_dependencies(files),
            [
                ("extension/out/src/extension.js", "extension/out/src/missingRuntimeDependency.js"),
                ("extension/out/webview/main.js", "extension/out/webview/missingWebviewDependency.js"),
            ],
        )

    def test_reproducible_provider_neutral_module_inventory(self) -> None:
        with self.make_root() as raw:
            root = Path(raw)
            package = {
                "name": "kaizen-test",
                "version": "0.1.0",
                "publisher": "agent-kaizen",
                "displayName": "Kaizen Test",
                "description": "test",
                "categories": ["Other"],
                "engines": {"vscode": "^1.85.0"},
            }
            (root / "package.json").write_text(json.dumps(package), encoding="utf-8")
            (root / "README.md").write_text("readme", encoding="utf-8")
            (root / "LICENSE").write_text("license", encoding="utf-8")
            (root / "media" / "webview").mkdir(parents=True)
            (root / "media" / "vendor").mkdir(parents=True)
            (root / "media" / "kaizen.svg").write_text("<svg/>", encoding="utf-8")
            (root / "media" / "webview" / "chat.html").write_text("<div/>", encoding="utf-8")
            for name in build_vsix.CHAT_CSS_FILES:
                (root / "media" / "webview" / name).write_text("", encoding="utf-8")
            (root / "media" / "vendor" / "markdown-it.min.js").write_text("/* markdown-it */", encoding="utf-8")
            (root / "media" / "vendor" / "mermaid.min.js").write_text("/* mermaid */", encoding="utf-8")
            (root / "out" / "src").mkdir(parents=True)
            for name in build_vsix.OUT_JS_FILES:
                (root / "out" / "src" / name).write_text("", encoding="utf-8")
            (root / "out" / "src" / "staleUnapprovedName.js").write_text("must not ship", encoding="utf-8")
            forbidden = {
                "node_modules/@anthropic-ai/claude-agent-sdk/index.js": "SHOULD_NOT_SHIP_SDK",
                "vendor_workers/claude_agent/worker.ts": "SHOULD_NOT_SHIP_WORKER_SOURCE",
                "provider-runtime/claude-agent/current.json": "SHOULD_NOT_SHIP_RUNTIME_POINTER",
                "provider-runtime/claude-agent/runtime-integrity.json": "SHOULD_NOT_SHIP_INTEGRITY",
                "cache/credential.json": "SHOULD_NOT_SHIP_PROVIDER_SECRET",
                "out/src/extension.js.map": "SHOULD_NOT_SHIP_SOURCE_MAP",
                "test/providerRuntime.test.js": "SHOULD_NOT_SHIP_TEST",
                "bin/claude.exe": "SHOULD_NOT_SHIP_NATIVE_BINARY",
            }
            for relative, marker in forbidden.items():
                target = root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(marker, encoding="utf-8")
            (root / "out" / "webview").mkdir(parents=True)
            for name in build_vsix.WEBVIEW_JS_FILES:
                (root / "out" / "webview" / name).write_text("", encoding="utf-8")

            with mock.patch.object(build_vsix, "HERE", root):
                self.assertEqual(build_vsix.main(), 0)
            target = root / "kaizen-test-0.1.0.vsix"
            first = target.read_bytes()
            first_sha256 = hashlib.sha256(first).hexdigest()
            with mock.patch.object(build_vsix, "HERE", root):
                self.assertEqual(build_vsix.main(), 0)
            second = target.read_bytes()
            self.assertEqual(second, first, "identical inputs must produce byte-identical VSIX archives")
            self.assertEqual(hashlib.sha256(second).hexdigest(), first_sha256)
            with zipfile.ZipFile(target) as archive:
                names = set(archive.namelist())
                payloads = [archive.read(name) for name in names]
            for name in (
                "extension/out/src/composerControlChart.js",
                "extension/out/src/composerProfileStoreClient.js",
                "extension/out/src/composerProfileTransfer.js",
                "extension/out/src/chatPanelManager.js",
                "extension/out/src/panelState.js",
                "extension/out/src/sessionIndex.js",
                "extension/out/src/historyModel.js",
                "extension/out/src/mentionIndex.js",
                "extension/out/src/contextStager.js",
                "extension/out/src/artifactStore.js",
                "extension/out/src/imageStager.js",
                "extension/out/src/localRuntimeProfiles.js",
                "extension/out/src/localRuntimeTerminal.js",
                "extension/out/src/conversationControllerSupport.js",
                "extension/out/src/conversationModelIo.js",
                "extension/out/src/conversationProfileState.js",
                "extension/out/src/conversationWorkflowCommands.js",
                "extension/out/src/streamReducer.js",
                "extension/out/src/diffModel.js",
                "extension/out/src/diffProvider.js",
                "extension/out/webview/main.js",
                "extension/out/webview/profileRenderer.js",
                "extension/out/webview/safeMarkdown.js",
                "extension/out/webview/shellRenderer.js",
            ):
                self.assertIn(name, names)
            self.assertNotIn("extension/out/src/staleUnapprovedName.js", names)
            lowered = {name.casefold() for name in names}
            for lowered_name in lowered:
                parts = Path(lowered_name).parts
                self.assertNotIn("node_modules", parts)
                self.assertNotIn("vendor_workers", parts)
                self.assertNotIn("provider-runtime", parts)
                self.assertNotIn("cache", parts)
                self.assertNotIn("test", parts)
                self.assertNotIn("tests", parts)
                self.assertFalse(lowered_name.startswith("extension/src/"))
                self.assertFalse(lowered_name.endswith((".map", ".ts")))
                self.assertNotIn("runtime-integrity.json", lowered_name)
                self.assertFalse(lowered_name.endswith("/current.json"))
                self.assertFalse(lowered_name.endswith(("/claude", "/claude.exe")))
                self.assertNotIn("credential", lowered_name)
            joined = b"\n".join(payloads)
            self.assertNotIn(b"@anthropic-ai/claude-agent-sdk", joined)
            for marker in forbidden.values():
                self.assertNotIn(marker.encode("utf-8"), joined)

    def test_actual_production_inputs_build_twice_reproducibly_and_remain_provider_neutral(self) -> None:
        production = EXTENSION_ROOT
        compiled = Path(os.environ.get("KAIZEN_EXTENSION_COMPILED_ROOT", ""))
        self.assertTrue(compiled.is_absolute(), "outer extension runner must provide compiled output")
        production_files = [
            "package.json", "README.md", "LICENSE", "media/kaizen.svg",
            "media/webview/chat.html", *(f"media/webview/{name}" for name in build_vsix.CHAT_CSS_FILES),
            "media/vendor/markdown-it.min.js",
            "media/vendor/mermaid.min.js",
            *(f"out/src/{name}" for name in build_vsix.OUT_JS_FILES),
            *(f"out/webview/{name}" for name in build_vsix.WEBVIEW_JS_FILES),
        ]
        with self.make_root() as raw:
            root = Path(raw)
            for relative in production_files:
                source = (compiled if relative.startswith("out/") else production) / relative
                self.assertTrue(source.is_file(), f"compiled production input is missing: {relative}")
                target = root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)

            package = json.loads((root / "package.json").read_text(encoding="utf-8"))
            self.assertFalse(package.get("dependencies"), "the production VSIX must not declare runtime dependencies")
            with mock.patch.object(build_vsix, "HERE", root):
                self.assertEqual(build_vsix.main(), 0)
            target = root / f"{package['name']}-{package['version']}.vsix"
            first = target.read_bytes()
            first_sha256 = hashlib.sha256(first).hexdigest()
            with mock.patch.object(build_vsix, "HERE", root):
                self.assertEqual(build_vsix.main(), 0)
            second = target.read_bytes()
            self.assertEqual(second, first, "actual production inputs must produce byte-identical VSIX archives")
            self.assertEqual(hashlib.sha256(second).hexdigest(), first_sha256)

            expected_names = {
                "[Content_Types].xml", "extension.vsixmanifest", "extension/package.json",
                "extension/README.md", "extension/LICENSE.txt", "extension/media/kaizen.svg",
                "extension/media/webview/chat.html",
                *(f"extension/media/webview/{name}" for name in build_vsix.CHAT_CSS_FILES),
                "extension/media/vendor/markdown-it.min.js",
                "extension/media/vendor/mermaid.min.js",
                *(f"extension/out/src/{name}" for name in build_vsix.OUT_JS_FILES),
                *(f"extension/out/webview/{name}" for name in build_vsix.WEBVIEW_JS_FILES),
            }
            with zipfile.ZipFile(target) as archive:
                names = set(archive.namelist())
                payload = b"\n".join(archive.read(name) for name in sorted(names))
            self.assertEqual(names, expected_names, "the production package inventory must equal the allowlist")
            for name in {item.casefold() for item in names}:
                parts = Path(name).parts
                self.assertFalse({"node_modules", "vendor_workers", "provider-runtime", "cache", "test", "tests"} & set(parts))
                self.assertFalse(name.startswith("extension/src/"))
                self.assertFalse(name.endswith((".map", ".ts", ".exe", ".dll", ".node")))
                self.assertFalse(name.endswith("/current.json"))
            for needle in (
                b"@anthropic-ai/claude-agent-sdk",
                b"vendor_workers/claude_agent",
                b"provider-runtime/claude-agent",
                b"runtime-integrity.json",
                b"credential.json",
                b"-----BEGIN PRIVATE KEY-----",
            ):
                self.assertNotIn(needle, payload)


class RemovedSurfaceAbsenceTest(unittest.TestCase):
    """Fail closed when the retired secondary product reappears in any live or shippable surface."""

    def test_live_tree_and_packages_contain_no_retired_surface(self) -> None:
        tokens = tuple(part.casefold() for part in (
            "test" + "Extension",
            "test_" + "extension",
            "Test " + "Extension",
            "DENIED_" + "TEST_" + "EXTENSION",
        ))
        text_suffixes = {".cjs", ".cmd", ".css", ".d.ts", ".html", ".js", ".json", ".md", ".mjs", ".ps1", ".py", ".sh", ".ts", ".txt", ".xml", ".yaml", ".yml"}
        ignored_dirs = {".git", "AI", "node_modules", "__pycache__", ".pytest_cache", ".venv"}
        findings: list[str] = []

        owned_roots = (REPO_ROOT / "extension", REPO_ROOT / "tests" / "extension")
        for path in (path for root in owned_roots for path in root.rglob("*")):
            relative = path.relative_to(REPO_ROOT)
            if any(part in ignored_dirs for part in relative.parts) or not path.is_file():
                continue
            lowered_name = relative.as_posix().casefold()
            if any(token in lowered_name for token in tokens):
                findings.append(relative.as_posix())
                continue
            if path.suffix.casefold() == ".vsix":
                with zipfile.ZipFile(path) as archive:
                    for name in archive.namelist():
                        lowered = name.casefold()
                        if any(token in lowered for token in tokens):
                            findings.append(f"{relative.as_posix()}!{name}")
                            continue
                        payload = archive.read(name).decode("utf-8", errors="ignore").casefold()
                        if any(token in payload for token in tokens):
                            findings.append(f"{relative.as_posix()}!{name}")
                continue
            if path.suffix.casefold() not in text_suffixes:
                continue
            content = path.read_text(encoding="utf-8", errors="ignore").casefold()
            if any(token in content for token in tokens):
                findings.append(relative.as_posix())

        self.assertEqual(findings, [], "retired product surface remains live or shippable")


if __name__ == "__main__":
    unittest.main()
