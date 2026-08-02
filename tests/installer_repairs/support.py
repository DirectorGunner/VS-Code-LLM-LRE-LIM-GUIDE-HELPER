"""Windows installer regression contracts derived from the July 2026 failure evidence.

The behavioral cases execute only the embedded PowerShell functions or the action-free plan path.
They never download, install, elevate, persist environment values, or use paths outside AI/work.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from tests.installer_windows_bundle import assembled_payload, combined_source_text, launcher_text
from tests._fixture_isolation import inherited_test_root

REPO_ROOT = Path(__file__).resolve().parents[2]
INSTALLER_COMMON = REPO_ROOT / "setup" / "installer-common.ps1"
REQUIREMENTS = REPO_ROOT / "requirements-kaizen.txt"
README = REPO_ROOT / "README.md"
POWERSHELL = shutil.which("powershell")
TEST_TEMP_ROOT = inherited_test_root() / "installer-repair-tests"

def _installer_text() -> str:
    return combined_source_text()

def _payload(text: str | None = None) -> str:
    del text
    return assembled_payload()

def _function_body(payload: str, name: str) -> str:
    start = payload.find(f"function {name}")
    if start < 0:
        raise AssertionError(f"PowerShell function not found: {name}")
    end = payload.find("\nfunction ", start + len(name) + len("function "))
    return payload[start:] if end < 0 else payload[start:end]

def _payload_without_main() -> str:
    payload = _payload()
    main_index = payload.find("\n$akExitCode = 0")
    if main_index < 0:
        raise AssertionError("installer main marker not found")
    return payload[:main_index]

def _is_under(path: str, parent: Path) -> bool:
    candidate = os.path.normcase(os.path.abspath(path))
    expected_parent = os.path.normcase(os.path.abspath(parent))
    try:
        return os.path.commonpath((candidate, expected_parent)) == expected_parent
    except ValueError:
        return False

def _write_wheel_fixture(path: Path, tag: str) -> None:
    """Write the smallest structurally valid wheel needed for compatibility tests."""
    dist_info = "pyturso-0.6.1.dist-info"
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as wheel:
        wheel.writestr(
            f"{dist_info}/WHEEL",
            "Wheel-Version: 1.0\nGenerator: agent-kaizen-test\nRoot-Is-Purelib: true\n"
            f"Tag: {tag}\n",
        )
        wheel.writestr(
            f"{dist_info}/METADATA",
            "Metadata-Version: 2.1\nName: pyturso\nVersion: 0.6.1\n",
        )
        wheel.writestr(f"{dist_info}/RECORD", "")

__all__ = tuple(name for name in globals() if not name.startswith('__'))
