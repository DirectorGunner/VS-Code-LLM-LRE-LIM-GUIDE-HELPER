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

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_REPO_ROOT))

from tests.bench_kaizen_support import (
    BACKEND_ENV_VARS,
    BENCHMARKS_HEADING,
    BENCH_WORK_ROOT,
    Path,
    REPO_ROOT,
    SEED_PATTERN,
    TEASER_HEADING,
    WORDS,
    _ALIASES,
    _KAIZEN_MAIN,
    _TOOL_VERSION,
    annotations,
    argparse,
    datetime,
    default_transcript_dir,
    escape,
    gc,
    io,
    json,
    math,
    os,
    platform,
    redirect_stderr,
    redirect_stdout,
    shutil,
    statistics,
    sys,
    tempfile,
    time,
    timezone,
)
from tests.benchmark_runtime.engine import (
    _bind_engine,
    _fmt_num,
    _text_chars,
    alias_of,
    build_corpus,
    call_op,
    fmt_table,
    log,
    machine_info,
    machine_line,
    mermaid_xychart,
    must,
    phase_context_recovery,
    phase_digest_at_scale,
    phase_retrieval,
    phase_write_latency,
    reset_db,
    seed_op_argv,
    stats,
    svg_bar_chart,
    timed,
    write_op_argv,
    write_ops_chart,
)
from tests.benchmark_runtime.reporting import (
    _is_section_boundary,
    main,
    parse_args,
    render_benchmarks_md,
    render_readme_section,
    render_svg_charts,
    render_teaser,
    replace_heading_section,
)

__all__ = [
    "BACKEND_ENV_VARS",
    "BENCHMARKS_HEADING",
    "BENCH_WORK_ROOT",
    "Path",
    "REPO_ROOT",
    "SEED_PATTERN",
    "TEASER_HEADING",
    "WORDS",
    "alias_of",
    "annotations",
    "argparse",
    "build_corpus",
    "call_op",
    "datetime",
    "default_transcript_dir",
    "escape",
    "fmt_table",
    "gc",
    "io",
    "json",
    "log",
    "machine_info",
    "machine_line",
    "main",
    "math",
    "mermaid_xychart",
    "must",
    "os",
    "parse_args",
    "phase_context_recovery",
    "phase_digest_at_scale",
    "phase_retrieval",
    "phase_write_latency",
    "platform",
    "redirect_stderr",
    "redirect_stdout",
    "render_benchmarks_md",
    "render_readme_section",
    "render_svg_charts",
    "render_teaser",
    "replace_heading_section",
    "reset_db",
    "seed_op_argv",
    "shutil",
    "statistics",
    "stats",
    "svg_bar_chart",
    "sys",
    "tempfile",
    "time",
    "timed",
    "timezone",
    "write_op_argv",
    "write_ops_chart",
]


if __name__ == "__main__":
    raise SystemExit(main())
