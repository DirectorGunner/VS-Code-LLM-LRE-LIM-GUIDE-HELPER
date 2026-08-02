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

Outputs stay beneath the inherited test run: ``benchmarks.json``, ``BENCHMARKS.md``, SVG
charts, and standalone README sections are emitted without rewriting tracked docs. Only derived
numbers and coarse
machine info are written —
never op payloads, hostnames, or personal paths.

Usage:
    python tests/bench_kaizen.py                 # full run, allocated test output only
    python tests/bench_kaizen.py --quick         # tiny run, same isolation contract
    python tests/bench_kaizen.py --out DIR       # DIR must be inside KAIZEN_TEST_TEMP_ROOT
    python tests/bench_kaizen.py --from-json P   # re-render artifacts, no measuring
    python tests/bench_kaizen.py --allow-semantic  # keep embed env vars; time E4 --semantic
"""

from __future__ import annotations

import sys as _sys
import os as _os
import subprocess as _subprocess
from pathlib import Path as _Path

_REPO_ROOT = _Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_REPO_ROOT))

if __name__ == "__main__" and _os.environ.get("KAIZEN_BENCHMARK_CHILD") != "1":
    from kaizen_components.workspace_allocation import (
        allocate_test_component as _allocate_test_component,
        cleanup_test_component as _cleanup_test_component,
        cleanup_test_context as _cleanup_test_context,
        resolve_test_context as _resolve_test_context,
        test_child_environment as _test_child_environment,
    )

    _context = _resolve_test_context(_REPO_ROOT)
    try:
        _benchmark_repository = _allocate_test_component(
            _context,
            "benchmarks",
            "benchmark-repository-",
        )
        try:
            _environment = _test_child_environment(_context, base=_os.environ)
            _environment["KAIZEN_BENCHMARK_CHILD"] = "1"
            _environment["KAIZEN_REPO_ROOT"] = _os.fspath(_benchmark_repository)
            if "--allow-semantic" not in _sys.argv[1:]:
                for _name in (
                    "KAIZEN_EMBED_MODEL",
                    "KAIZEN_EMBED_BACKEND",
                    "KAIZEN_LLM_MODEL",
                    "KAIZEN_TURSO_FTS",
                ):
                    _environment.pop(_name, None)
            _child = _subprocess.run(
                [_sys.executable, _os.fspath(_Path(__file__).resolve()), *_sys.argv[1:]],
                cwd=_REPO_ROOT,
                env=_environment,
                check=False,
            )
        finally:
            _cleanup_test_component(_context, _benchmark_repository)
    finally:
        if _context.outer:
            _cleanup_test_context(_context)
    raise SystemExit(_child.returncode)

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
