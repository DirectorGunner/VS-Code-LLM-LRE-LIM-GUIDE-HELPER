"""Structural guard that the stdlib OTLP receiver stays retired (plan Stage 9.2, CLAUDE F-25 / CODEX Q-04).

``kaizen_components/orchestration/otel_rx.py`` shipped a 127.0.0.1 OTLP/HTTP-JSON listener for the Claude
Code telemetry bus. It was removed because it had **no production caller and no defining MUST**: nothing in
the package imported or constructed ``OtelReceiver``, no ARC/UIX/MOO rule named a receiver, and two shipped
documents already stated the capability is not built (``setup/deploy/README.md`` "OTEL export is deliberately
not built (owner-gated future work)"; ``kaizen_components/fleet/metrics.py`` "OTEL-for-Kaizen stays deferred
owner-gated"). ``docs/CLAIMS.md`` publishes "Local-first; no built-in telemetry", which the listener
contradicted. The module's own docstring also claimed "The daemon constructs :class:`OtelReceiver`, injects a
recorder, and calls ``start()``/``stop()``" -- false at every commit that shipped it.

This module keeps its name and its ``platform`` lane ownership so the deletion never has to pass through
``lane_manifest.py``; what it now proves is the absence, in the shape of ``test_assembly_retirement`` and
``test_retired_product_absence``.

Contract -> proving test:
- the module file is gone ................. ReceiverRetiredTest.test_module_file_absent
- the module is unimportable .............. ReceiverRetiredTest.test_module_not_importable
- no shipped source names it .............. ReceiverRetiredTest.test_no_shipped_reference

Re-introducing OTLP ingest is owner-gated work: it needs a consent decision, a lifecycle owner, a recorder
sink, a redaction contract, and a status surface before a listener may bind again. Deleting this guard is
part of that decision, not a step around it.
"""

from __future__ import annotations

import importlib
import unittest
from pathlib import Path

from tests._harness import REPO_ROOT


PKG_ROOT = Path(REPO_ROOT) / "kaizen_components"
RETIRED_MODULE = PKG_ROOT / "orchestration" / "otel_rx.py"
RETIRED_DOTTED = "kaizen_components.orchestration.otel_rx"

# Scanned shipped surfaces. ``tests/`` is deliberately excluded: this guard names the tokens, and
# ``lane_manifest.py`` still owns the module name ``test_otel_rx`` for the file you are reading.
SCAN_ROOTS = (PKG_ROOT, Path(REPO_ROOT) / "setup")
TEXT_SUFFIXES = frozenset({".cjs", ".js", ".json", ".md", ".mjs", ".ps1", ".py", ".sh", ".ts"})
SKIP_PARTS = frozenset({".git", "__pycache__", "node_modules"})


def _retired_tokens() -> tuple[str, ...]:
    """Build the retired identifiers by concatenation so this guard cannot match itself."""
    return ("otel" + "_rx", "Otel" + "Receiver")


def _shipped_files() -> list[Path]:
    """Return deterministic shipped-source candidates under the scanned roots."""
    found: list[Path] = []
    for root in SCAN_ROOTS:
        if not root.is_dir():
            continue
        found.extend(
            path for path in sorted(root.rglob("*"))
            if path.is_file()
            and path.suffix.lower() in TEXT_SUFFIXES
            and not (set(path.parts) & SKIP_PARTS)
        )
    return found


class ReceiverRetiredTest(unittest.TestCase):
    def test_module_file_absent(self) -> None:
        self.assertFalse(
            RETIRED_MODULE.exists(),
            f"the retired OTLP receiver is back on disk at {RETIRED_MODULE}",
        )

    def test_module_not_importable(self) -> None:
        # Guards the sourceless/stale-artifact case the file check alone would miss.
        with self.assertRaises(ModuleNotFoundError):
            importlib.import_module(RETIRED_DOTTED)

    def test_no_shipped_reference(self) -> None:
        # A dangling reference in shipped source is the failure mode that made the receiver look wired
        # in the first place, so prose counts, not just imports.
        tokens = _retired_tokens()
        offenders = [
            f"{path.relative_to(REPO_ROOT)}: {token}"
            for path in _shipped_files()
            for token in tokens
            if token in path.read_text(encoding="utf-8", errors="replace")
        ]
        self.assertEqual(offenders, [], f"retired OTLP receiver still named in shipped source: {offenders}")


if __name__ == "__main__":  # pragma: no cover - manual invocation
    unittest.main()
