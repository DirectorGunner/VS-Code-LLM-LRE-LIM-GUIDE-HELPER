"""LIVE model integration against a run-owned isolated database and real configured providers.

The suite proves each model is actually used and asserts the reported model identity, so a default
that drifts from the approved model fails rather than passing silently.

GATED: runs only with KAIZEN_RUN_LIVE=1, because it loads real models (download / VRAM / heat):
    $env:KAIZEN_RUN_LIVE=1; <venv>\\Scripts\\python.exe -m unittest discover -s tests -p test_model_integration.py

Backends must be installed (requirements-pytorch.txt) and Ollama serving the Qwen judge (setup/OLLAMA.md).
All product-shaped records stay inside the runner-owned isolated repository and disappear only when
the outer runner removes that repository."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tests._harness import KAIZEN, REPO_ROOT  # noqa: E402
from kaizen_components.workspace_allocation import (  # noqa: E402
    allocate_test_component,
    cleanup_test_component,
    cleanup_test_context,
    resolve_test_context,
)

_LIVE = os.environ.get("KAIZEN_RUN_LIVE") == "1"

# Approved, validated plan pins (research-sources.md). The live backends must report THESE.
JUDGE_MODEL = "hf.co/unsloth/Qwen3.5-9B-GGUF:Q4_K_M"
JUDGE_MARK = "Qwen3.5-9B"           # must appear in the judge trace's model (the approved judge)
EMBED_MARK = "F2LLM-v2-1.7B"
PII_MODEL = "fastino/gliner2-privacy-filter-PII-multi"

_EMBED_ENV = {"KAIZEN_EMBED_BACKEND": "sentence-transformers"}
_RERANK_ENV = {"KAIZEN_EMBED_BACKEND": "sentence-transformers", "KAIZEN_RERANK_BACKEND": "sentence-transformers"}
_PII_ENV = {"KAIZEN_PII_BACKEND": "gliner2", "KAIZEN_PII_MODEL": PII_MODEL}
_JUDGE_ENV = {"KAIZEN_LLM_MODEL": JUDGE_MODEL, "KAIZEN_LLM_BASE_URL": "http://127.0.0.1:11434/v1"}
_DOCTOR_ENV = {**_EMBED_ENV, **_JUDGE_ENV}          # B1 probes both embedding + text lanes
_JUDGE_PII_ENV = {**_JUDGE_ENV, **_PII_ENV}         # B4 with the PII backend on -> advisory PII attach fires
_CONTRACT = "kz-live-contract"                      # O2/O4 improvement-lab contract for this suite
_LIVE_ROOT: Path | None = None


def _kz(*args: str, env: dict | None = None) -> tuple[int, dict]:
    """Run kaizen.py as the system under test against the allocated isolated database."""
    if _LIVE_ROOT is None:
        raise RuntimeError("live model test repository is not allocated")
    full = dict(os.environ)
    full["KAIZEN_REPO_ROOT"] = str(_LIVE_ROOT)
    if env:
        full.update(env)
    proc = subprocess.run(
        [sys.executable, str(KAIZEN), *args, "--json"],
        capture_output=True, text=True, cwd=str(REPO_ROOT), env=full,
        timeout=600,
    )
    raw = proc.stdout.strip() or proc.stderr.strip()
    try:
        payload = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        payload = {"_stdout": proc.stdout, "_stderr": proc.stderr}
    return proc.returncode, payload


@unittest.skipUnless(_LIVE, "live model integration -- set KAIZEN_RUN_LIVE=1 to run (loads real models)")
class LiveModelIntegrationTest(unittest.TestCase):
    """Ordered: setUpClass ingests+embeds a fixture corpus (embedder); tests query it (rerank), scan
    PII (gliner), and judge (Qwen) in one runner-owned isolated repository."""

    @classmethod
    def setUpClass(cls) -> None:
        global _LIVE_ROOT
        cls._context = resolve_test_context(REPO_ROOT)
        cls._root = allocate_test_component(cls._context, "databases", "live-model-")
        _LIVE_ROOT = cls._root
        cls.addClassCleanup(cls._cleanup_allocations)
        rc, _ = _kz("K1")
        assert rc == 0, "K1 init failed"
        cls._tmp = cls._root / "fixtures"
        cls._tmp.mkdir()
        cls._fixture = cls._tmp / "corpus.md"
        cls._fixture.write_text(
            "# Retrieval fixture\n\n"
            "The reranker reorders retrieved candidates with a cross-encoder.\n"
            "Vector search ranks evidence chunks by cosine distance.\n"
            "Advisory models never gate acceptance in the Kaizen harness.\n"
            "Semantic chunking was excluded per Qu et al.\n",
            encoding="utf-8",
        )
        rc, ing = _kz("E1", "--path", str(cls._fixture),
                      "--summary", "[live] embedder+reranker corpus", env=_EMBED_ENV)
        assert rc == 0, f"E1 failed: {ing}"
        cls._doc_id = ing["id"]
        rc, cls._chunked = _kz("E3", "--id", cls._doc_id, "--chunker", "semantic", env=_EMBED_ENV)
        assert rc == 0, f"E3 failed: {cls._chunked}"

    @classmethod
    def _cleanup_allocations(cls) -> None:
        global _LIVE_ROOT
        try:
            cleanup_test_component(cls._context, cls._root)
        finally:
            _LIVE_ROOT = None
            if cls._context.outer:
                cleanup_test_context(cls._context)

    def test_1_embedder_used_and_semantic_search(self):
        self.assertTrue(self._chunked.get("embedded"), self._chunked)          # chunks were embedded
        self.assertIn(EMBED_MARK, json.dumps(self._chunked), self._chunked)    # F2LLM-v2-1.7B actually used
        rc, se = _kz("E4", "--semantic", "--query", "how does the reranker reorder results", env=_EMBED_ENV)
        self.assertEqual(rc, 0, se)
        self.assertEqual(se.get("mode"), "semantic", se)
        self.assertTrue(se.get("records"), se)                                 # vector search returned hits

    def test_2_reranker_used(self):
        # --rerank draws candidates from the LIKE lexical baseline, so the query must lexically overlap
        # the corpus (a substring of a fixture sentence) for the cross-encoder to have rows to reorder.
        rc, rr = _kz("E4", "--rerank", "--query", "reranker reorders retrieved candidates", env=_RERANK_ENV)
        self.assertEqual(rc, 0, rr)
        self.assertIn("rerank", str(rr.get("mode")), rr)                       # ettin cross-encoder ran
        self.assertTrue(rr.get("records"), rr)                                 # candidates were retrieved + reranked
        self.assertIsNotNone(rr["records"][0].get("rerank_score"), rr)         # each row carries a cross-encoder score

    def test_3_pii_gliner_detects(self):
        rc, p = _kz("B5", "--prompt", "Contact John Doe at john.doe@example.com; SSN 123-45-6789.",
                    env=_PII_ENV)
        self.assertEqual(rc, 0, p)
        self.assertGreater(len(p.get("model_hits", [])), 0, p)                 # gliner2 actually detected PII

    def test_4_judge_uses_approved_qwen_model(self):
        rc, b = _kz("B4", "--prompt", "The Earth orbits the Sun.",
                    "--query", "Is the statement factually correct? Give a 0-1 score.", env=_JUDGE_ENV)
        self.assertEqual(rc, 0, b)
        self.assertTrue(b.get("advisory"), b)
        self.assertIn(JUDGE_MARK, str(b.get("model")), b)                      # the approved Qwen3.5-9B judge
        self.assertIsNotNone(b.get("verdict"), b)

    def test_5_hybrid_uses_embedder(self):
        # --hybrid fuses the lexical + vector rank lists with RRF; the vector leg needs the embedder.
        rc, h = _kz("E4", "--hybrid", "--query", "reranker reorders retrieved candidates", env=_EMBED_ENV)
        self.assertEqual(rc, 0, h)
        self.assertIn("hybrid", str(h.get("mode")), h)                         # RRF fusion ran
        self.assertTrue(h.get("records"), h)

    def test_6_advisory_text_run(self):
        # B2 advisory model-run through the Qwen text backend, recorded as a normal model_call trace.
        rc, b = _kz("B2", "--prompt", "In one sentence, state that model verdicts stay advisory.",
                    env=_JUDGE_ENV)
        self.assertEqual(rc, 0, b)
        self.assertTrue(b.get("advisory"), b)
        self.assertIn(JUDGE_MARK, str(b.get("model")), b)                      # the Qwen text backend ran

    def test_7_doctor_and_reembed_use_embedder(self):
        # B1 doctor probes both lanes; B3 backfills embeddings on a fresh recursive-chunked doc.
        rc, d = _kz("B1", env=_DOCTOR_ENV)
        self.assertEqual(rc, 0, d)
        self.assertTrue(d.get("embedding", {}).get("configured"), d)
        self.assertTrue(d.get("text", {}).get("configured"), d)

        doc = self._tmp / "reembed.md"
        doc.write_text("Fixed-size recursive chunking is the shipped baseline.\n", encoding="utf-8")
        rc, ing = _kz("E1", "--path", str(doc), "--summary", "[live] reembed fixture")
        self.assertEqual(rc, 0, ing)
        rc, _ = _kz("E3", "--id", ing["id"], "--chunker", "recursive")  # no embeddings yet
        self.assertEqual(rc, 0)
        rc, re = _kz("B3", "--id", ing["id"], env=_EMBED_ENV)  # embedder backfills them
        self.assertEqual(rc, 0, re)
        self.assertGreaterEqual(re.get("reembedded", 0), 1, re)

    def test_8_judge_with_pii_attaches(self):
        # B4 with the PII backend on: the advisory PII scan runs on the candidate and attaches to the result.
        rc, b = _kz("B4", "--prompt", "The quarterly report was prepared by Jane Smith in Toronto for Acme Corp.",
                    "--query", "Is the statement coherent? Give a 0-1 score.", env=_JUDGE_PII_ENV)
        self.assertEqual(rc, 0, b)
        self.assertTrue(b.get("advisory"), b)
        self.assertTrue(b.get("pii_advisory"), b)                              # gliner2 attached label+span_hash hits
        self.assertTrue(all("span_hash" in h and "label" in h for h in b["pii_advisory"]), b)

    def test_9_lab_evaluate_judges_proposals(self):
        # O4: seed one eval case + one proposal, then the judge scores the proposal against the case.
        rc, _ = _kz("Q3", "--title", "advisory verdict case", "--summary", "The candidate should be advisory-only.",
                    "--expected-json", '{"pass": true}')
        self.assertEqual(rc, 0)
        rc, _ = _kz("O2", "--contract", _CONTRACT, "--title", "advisory phrasing",
                    "--summary", "State plainly that the verdict is advisory.")
        self.assertEqual(rc, 0)
        rc, o = _kz("O4", "--contract", _CONTRACT, "--metric", "advisory", "--limit", "1", env=_JUDGE_ENV)
        self.assertEqual(rc, 0, o)
        self.assertTrue(o.get("advisory"), o)
        self.assertGreaterEqual(o.get("evaluated", 0), 1, o)                   # the judge scored the proposal

    def test_a_dedup_gotcha_uses_embedder(self):
        # O5 --kind gotcha clusters lifecycle records by cosine over the REAL embedder (not stored vectors).
        _kz("G1", "--title", "Windows quote stripping",
            "--summary", "PowerShell strips quotes inside JSON arguments on Windows.")
        _kz("G1", "--title", "PowerShell JSON quoting",
            "--summary", "On Windows, PowerShell removes quotes within JSON-valued arguments.")
        rc, d = _kz("O5", "--kind", "gotcha", "--threshold", "0.5", env=_EMBED_ENV)
        self.assertEqual(rc, 0, d)
        self.assertEqual(d.get("source"), "embedded", d)                       # embedded from title+summary text
        self.assertGreaterEqual(d.get("records", 0), 2, d)
        self.assertTrue(d.get("path"), d)

    def test_b_monitor_feed_shows_all_lanes(self):
        # The B6 monitor feed must reflect ALL model usage, not just judge/text-gen: run one op per
        # non-judge lane, then assert the embedder / reranker / PII lanes surface in recent_activity
        # (the exact feed the GUI reads). The isolated database owns all observability rows.
        _kz("E4", "--semantic", "--query", "vector search ranks evidence chunks", env=_EMBED_ENV)
        _kz("E4", "--rerank", "--query", "reranker reorders retrieved candidates", env=_RERANK_ENV)
        _kz("B5", "--prompt", "Reach Jane Smith at jane@example.com.", env=_PII_ENV)
        rc, snap = _kz("B6", "--limit", "25")
        self.assertEqual(rc, 0, snap)
        lanes = {r.get("lane") for r in snap.get("recent", [])}
        for lane in ("embedding", "rerank", "pii"):
            self.assertIn(lane, lanes, snap)

    def test_zz_isolated_records_remain_visible_until_runner_cleanup(self):
        rc, snapshot = _kz("B6", "--limit", "100")
        self.assertEqual(rc, 0, snapshot)
        self.assertTrue(snapshot.get("recent"), snapshot)


if __name__ == "__main__":
    unittest.main()
