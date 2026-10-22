"""Pure helpers and constants for the zero-process capability snapshot read."""

from __future__ import annotations

from collections.abc import Mapping
import shutil
from typing import Any

from .local_runtime_pointer import read_active_pointer, read_managed_ollama_models

# The canonical wire order the daemon emits (supervisor._hydrate_capabilities_from_snapshot). This read mirrors it so
# the extension renders engines in the same order whether it hydrated from the daemon or from this read.
_CAPABILITY_ENGINE_ORDER = ("local_llm", "codex", "claude")
_PROVIDER_TARGET_SPECS: tuple[tuple[str, str, str, str, str], ...] = (
    ("codex_extension", "Codex Extension", "codex", "codex", "codex-vscode"),
    ("claude_code_extension", "Claude Code Extension", "claude", "claude", "claude-vscode"),
    ("codex_cli", "Codex CLI", "codex", "codex", "codex-cli"),
    ("claude_cli", "Claude CLI", "claude", "claude", "claude-cli"),
    ("ollama", "Ollama (DEVROOT managed)", "local_llm", "ollama", "ollama"),
    ("llama_cpp", "llama.cpp (DEVROOT managed)", "local_llm", "llama.cpp", "llama-cpp"),
    ("transformers", "Transformers (DEVROOT models)", "local_llm", "transformers", "transformers"),
)

__all__ = [
    "Any",
    "Mapping",
    "_CAPABILITY_ENGINE_ORDER",
    "_PROVIDER_TARGET_SPECS",
    "__all__",
    "annotations",
    "read_active_pointer",
    "read_managed_ollama_models",
    "shutil",
]
