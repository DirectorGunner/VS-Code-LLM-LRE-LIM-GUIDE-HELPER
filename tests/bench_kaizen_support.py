#!/usr/bin/env python3
"""Repeatable local benchmarks for the Agent Kaizen harness.

Times the real CLI code path in-process (``kaizen_components.args.main``), so results
exclude Python interpreter startup but include argparse, schema checks, fresh DB
connections, and commits — the cost an agent actually pays per operation.

Four phases, all against an isolated ``KAIZEN_REPO_ROOT`` temp root (the real
``AI/db/`` is never read or written; no network):

1. Write latency: W1, G1, Q2, X1, T2 — median/p95 over N iterations on a fresh DB.
2. Read-back at scale: R0 (session digest) and X5 (policy context) timed against
   seeded databases of increasing record counts.
3. Evidence retrieval: E1 ingest -> E3 chunk -> E4 lexical query over a deterministic
   synthetic corpus, with a top-k hit-rate correctness gate and a negative control.
4. Context recovery: the R0 digest payload versus the text content of this project's
   median local agent session transcript (aggregate sizes only — content never leaves
   the machine, and the phase skips gracefully when no transcripts exist).

Outputs: ``docs/benchmarks.json`` + ``docs/BENCHMARKS.md`` (fully regenerated), SVG
charts under ``docs/images/`` (render everywhere, including previews that cannot draw
Mermaid), and the ``## Benchmarks`` + ``## Benchmarks Preview`` sections in ``README.md``
(plus ``readme-section.md`` and ``teaser-section.md`` when ``--out`` is used)
(located by heading and replaced up to the next heading). Only derived numbers and coarse
machine info are written —
never op payloads, hostnames, or personal paths.

Usage:
    python tests/bench_kaizen.py                 # full run, updates docs/ + README
    python tests/bench_kaizen.py --quick         # tiny run, writes to a temp dir
    python tests/bench_kaizen.py --out DIR       # redirect all artifacts (dry run)
    python tests/bench_kaizen.py --from-json P   # re-render artifacts, no measuring
    python tests/bench_kaizen.py --allow-semantic  # keep embed env vars; time E4 --semantic
"""

from __future__ import annotations

import argparse
import gc
import io
import json
import math
import os
import platform
import shutil
import statistics
import sys
import tempfile
import time
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from support_scripts.mine_transcripts import default_transcript_dir  # noqa: E402

BENCH_WORK_ROOT = REPO_ROOT / "AI" / "work" / "test-bench"

TEASER_HEADING = "## Benchmarks Preview"
BENCHMARKS_HEADING = "## Benchmarks"

BACKEND_ENV_VARS = ("KAIZEN_EMBED_MODEL", "KAIZEN_EMBED_BACKEND", "KAIZEN_LLM_MODEL", "KAIZEN_TURSO_FTS")

# Deliberately bland corpus vocabulary: nothing email-, path-, or secret-shaped, so the
# redaction gate never has anything to find in synthetic text.
WORDS = (
    "harness ledger record verify scope adapt improve manage digest chunk corpus signal "
    "budget retry deterministic evidence artifact schema policy lesson gotcha promote "
    "review packet trace score report source lock backup manifest export cycle window "
    "buffer index query filter branch merge draft final stable robust simple clear direct "
    "local durable bounded gate lineage"
).split()

# Filled in by _bind_engine() after KAIZEN_REPO_ROOT is set; the engine binds its data
# plane at import time, so importing any earlier would target the real repo.
_KAIZEN_MAIN = None
_ALIASES: dict[str, list[str]] = {}
_TOOL_VERSION = "unknown"

# ---------------------------------------------------------------------------
# Op builders

# Seed mix per 10 ops: every session_digest() cost center grows linearly — active
# tasks + gotchas (each also auto-writes a ledger event, so the drift NOT-IN subquery
# does real work), blocking verifications, priority-ordered policies, eval scores.
SEED_PATTERN = ("W1", "W1", "W1", "G1", "G1", "G1", "Q2F", "Q2F", "X1", "T2")

# ---------------------------------------------------------------------------
# Phases

# ---------------------------------------------------------------------------
# Rendering

# ---------------------------------------------------------------------------
# Main
