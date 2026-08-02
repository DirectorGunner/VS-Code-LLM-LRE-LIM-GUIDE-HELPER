"""Private model-candidate research seeder ingest and idempotency."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tests._harness import REPO_ROOT, IsolatedDBTest  # noqa: E402

_SEEDER = REPO_ROOT / "support_scripts" / "seed_model_candidates.py"


class SeederTest(IsolatedDBTest):
    def test_seeder_ingests_and_is_idempotent(self):
        manifest = self.root / "model-candidates.json"
        manifest.write_text(
            json.dumps(
                {
                    "dispositions": ["evaluate"],
                    "candidates": [
                        {
                            "source_id": "model-test-candidate",
                            "url": "https://example.invalid/model",
                            "license": "test-only",
                            "version_or_commit": "fixture-v1",
                            "authority_tier": "implementation",
                            "role": "Synthetic test candidate",
                            "disposition": "evaluate",
                            "notes": "Non-production fixture.",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        env = dict(os.environ)
        env["KAIZEN_REPO_ROOT"] = str(self.root)
        for attempt in range(2):  # second run must be a no-op (idempotent)
            proc = subprocess.run(
                [sys.executable, str(_SEEDER), "--manifest", str(manifest)],
                capture_output=True,
                text=True,
                cwd=str(REPO_ROOT),
                env=env,
                timeout=120,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            if attempt == 1:
                self.assertIn("skip (exists)", proc.stdout)
        rc, p = self.kz("S2", "--query", "model-test-candidate")
        self.assertEqual(rc, 0, p)
        matches = [r for r in p["records"] if r["source_id"] == "model-test-candidate"]
        self.assertEqual(len(matches), 1, matches)


if __name__ == "__main__":
    unittest.main()
