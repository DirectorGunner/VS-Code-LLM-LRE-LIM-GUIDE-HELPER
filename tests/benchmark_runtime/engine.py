"""Execution and measurement helpers for the Kaizen benchmark."""

from __future__ import annotations

from tests.bench_kaizen_support import (
    REPO_ROOT,
    SEED_PATTERN,
    WORDS,
    _ALIASES,
    _KAIZEN_MAIN,
    _TOOL_VERSION,
    default_transcript_dir,
    escape,
    gc,
    io,
    json,
    math,
    platform,
    redirect_stderr,
    redirect_stdout,
    statistics,
    sys,
    time,
)
def _bind_engine() -> None:
    """Imports engine AFTER KAIZEN_REPO_ROOT set; mutates 3 globals; must run exactly once (no re-bind guard — F1)."""
    global _KAIZEN_MAIN, _ALIASES, _TOOL_VERSION
    if _KAIZEN_MAIN is not None:
        raise RuntimeError("benchmark engine is already bound")
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from kaizen_components import TOOL_VERSION
    from kaizen_components.args import ALIASES, main

    _KAIZEN_MAIN = main
    _ALIASES = ALIASES
    _TOOL_VERSION = TOOL_VERSION
def alias_of(code: str) -> str:
    """Human alias for op code, else the code."""
    names = _ALIASES.get(code, [code])
    return names[1] if len(names) > 1 else code
def call_op(*argv: str) -> tuple[int, dict]:
    """Run op in-process with --json; capture stdout/stderr; return (rc, payload); stderr-fallback + JSON-decode-fallback semantics (F2)."""
    out, err = io.StringIO(), io.StringIO()
    try:
        with redirect_stdout(out), redirect_stderr(err):
            rc = _KAIZEN_MAIN([*argv, "--json"])
    except SystemExit as exc:  # argparse parse failure; ops themselves return codes
        rc = int(exc.code or 0)
    stdout = out.getvalue().strip()
    stderr = err.getvalue().strip()
    raw = stdout or (stderr if rc != 0 else "{}")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        payload = {"unparsed": raw[:200]}
    return rc, payload
def must(*argv: str) -> dict:
    """Run-or-SystemExit(1); fail-closed on rc!=0."""
    rc, payload = call_op(*argv)
    if rc != 0:
        print(f"bench: required op failed rc={rc}: {' '.join(argv)} -> {payload}", file=sys.stderr)
        raise SystemExit(1)
    return payload
def timed(*argv: str) -> tuple[float, dict]:
    """As must + perf_counter ms; fail-closed on rc!=0."""
    start = time.perf_counter()
    rc, payload = call_op(*argv)
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    if rc != 0:
        print(f"bench: timed op failed rc={rc}: {' '.join(argv)} -> {payload}", file=sys.stderr)
        raise SystemExit(1)
    return elapsed_ms, payload
def stats(samples: list[float]) -> dict:
    """Nearest-rank p95 (≈max at small n, F3); assumes non-empty samples."""
    ordered = sorted(samples)
    p95 = ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]
    return {
        "n": len(ordered),
        "median_ms": round(statistics.median(ordered), 2),
        "p95_ms": round(p95, 2),
        "min_ms": round(ordered[0], 2),
        "max_ms": round(ordered[-1], 2),
    }
def log(message: str) -> None:
    print(f"bench: {message}", file=sys.stderr)
def write_op_argv(op: str, i: int) -> list[str]:
    """Build argv for op/index; ValueError on unknown op."""
    if op == "W1":
        return ["W1", "--title", f"Bench task {i}", "--summary", "Benchmark task record.",
                "--body", "Deterministic benchmark body."]
    if op == "G1":
        return ["G1", "--title", f"Bench gotcha {i}", "--summary", "Benchmark gotcha record.",
                "--body", "Deterministic benchmark body."]
    if op == "Q2":
        return ["Q2", "--conclusion", "VERIFIED_ACCEPTABLE", "--summary", "Benchmark verification event."]
    if op == "X1":
        return ["X1", "--title", f"Bench policy {i}", "--summary", "Benchmark policy record.",
                "--body", "Deterministic policy body.", "--priority", "normal"]
    if op == "T2":
        payload = {"name": "bench-score", "value": 0.5, "data_type": "numeric", "source": "deterministic"}
        return ["T2", "--payload-json", json.dumps(payload)]
    raise ValueError(op)
def seed_op_argv(i: int) -> list[str]:
    """SEED_PATTERN dispatch incl. Q2F failed-verification variant."""
    op = SEED_PATTERN[i % len(SEED_PATTERN)]
    if op == "Q2F":
        return ["Q2", "--conclusion", "VERIFICATION_FAILED", "--summary", "Benchmark verification event."]
    return write_op_argv(op, i)
def reset_db(bench_root: Path) -> None:
    """Delete kaizen.db* with Windows-handle retries, fail on leftovers, then run K1."""
    db_dir = bench_root / "AI" / "db"
    for _attempt in range(3):
        leftovers = list(db_dir.glob("kaizen.db*")) if db_dir.exists() else []
        if not leftovers:
            break
        try:
            for path in leftovers:
                path.unlink()
        except PermissionError:  # Windows: a just-closed handle can linger briefly
            gc.collect()
            time.sleep(0.2)
    leftovers = list(db_dir.glob("kaizen.db*")) if db_dir.exists() else []
    if leftovers:
        raise RuntimeError(f"benchmark database cleanup failed: {', '.join(str(path) for path in leftovers)}")
    must("K1")
def phase_write_latency(warmup: int, iterations: int) -> dict:
    """Measure each write operation sequentially on one growing DB and return per-op statistics."""
    results: dict[str, dict] = {}
    for op in ("W1", "G1", "Q2", "X1", "T2"):
        for i in range(warmup):
            must(*write_op_argv(op, i))
        samples = [timed(*write_op_argv(op, warmup + i))[0] for i in range(iterations)]
        results[op] = {"alias": alias_of(op), **stats(samples)}
        log(f"write latency {op} median {results[op]['median_ms']} ms")
    return results
def phase_digest_at_scale(levels: list[int], warmup: int, iterations: int) -> list[dict]:
    """One-line intent + return shape (per-scale rows incl. counts/r0_payload_bytes)."""
    rows = []
    seeded = 0
    for level in levels:
        while seeded < level:
            must(*seed_op_argv(seeded))
            seeded += 1
        log(f"seeded {seeded} records")
        entry: dict = {"scale": level}
        for op in ("R0", "X5"):
            for _ in range(warmup):
                must(op)
            samples = []
            payload: dict = {}
            for _ in range(iterations):
                elapsed_ms, payload = timed(op)
                samples.append(elapsed_ms)
            entry[op] = stats(samples)
            if op == "R0":
                entry["counts"] = payload.get("counts", {})
                entry["r0_payload_bytes"] = len(json.dumps(payload).encode("utf-8"))
        rows.append(entry)
        log(f"digest at {level}: R0 median {entry['R0']['median_ms']} ms, X5 median {entry['X5']['median_ms']} ms")
    return rows
def build_corpus(bench_root: Path, docs: int, paragraphs: int) -> list[Path]:
    """Seeded-RNG deterministic md docs, one unique kzbench-marker per doc; returns paths."""
    import random

    corpus_dir = bench_root / "corpus"
    corpus_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for i in range(docs):
        rng = random.Random(20260703 + i)
        paras = []
        for _p in range(paragraphs):
            words = [rng.choice(WORDS) for _ in range(rng.randint(40, 70))]
            paras.append(" ".join(words) + ".")
        paras[paragraphs // 2] = f"The keystone identifier for this document is kzbench-marker-{i:04d}."
        path = corpus_dir / f"doc_{i:04d}.md"
        path.write_text(f"# Benchmark corpus document {i}\n\n" + "\n\n".join(paras) + "\n", encoding="utf-8")
        paths.append(path)
    return paths
def phase_retrieval(bench_root: Path, docs: int, paragraphs: int, repeats: int,
                    allow_semantic: bool) -> dict:
    """One-line intent + return shape (E1/E3/E4 stats, hit_rate, semantic)."""
    if docs <= 0:
        raise ValueError("retrieval benchmark requires corpus_docs > 0")
    build_corpus(bench_root, docs, paragraphs)
    e1_samples, e3_samples, e4_samples = [], [], []
    doc_ids: dict[int, str] = {}
    chunks_total = 0
    for i in range(docs):
        elapsed_ms, payload = timed("E1", "--path", f"corpus/doc_{i:04d}.md",
                                    "--summary", f"Benchmark corpus document {i}.")
        e1_samples.append(elapsed_ms)
        doc_ids[i] = payload["id"]
        elapsed_ms, payload = timed("E3", "--id", doc_ids[i])
        e3_samples.append(elapsed_ms)
        if isinstance(payload.get("chunk_count"), int):
            chunks_total += payload["chunk_count"]
    hits_top1 = hits_top5 = 0
    mode = "like"
    for i in range(docs):
        payload = {}
        for _ in range(repeats):
            elapsed_ms, payload = timed("E4", "--query", f"kzbench-marker-{i:04d}", "--limit", "5")
            e4_samples.append(elapsed_ms)
        mode = payload.get("mode", mode)
        found = [record.get("document_id") for record in payload.get("records", [])]
        if any(document_id is None for document_id in found):
            raise RuntimeError("retrieval response omitted document_id")
        hits_top1 += 1 if found[:1] == [doc_ids[i]] else 0
        hits_top5 += 1 if doc_ids[i] in found else 0
    negative = must("E4", "--query", "kzbench-marker-none", "--limit", "5")
    negative_clean = not negative.get("records")

    semantic: dict
    if not allow_semantic:
        semantic = {"skipped": True, "reason": "disabled"}
    else:
        rc, payload = call_op("E4", "--query", "kzbench-marker-0000", "--semantic", "--limit", "5")
    if allow_semantic and rc == 0 and payload.get("mode") == "semantic":
        sem_samples = []
        for i in range(docs):
            for _ in range(repeats):
                elapsed_ms, _payload = timed("E4", "--query", f"kzbench-marker-{i:04d}", "--semantic",
                                             "--limit", "5")
                sem_samples.append(elapsed_ms)
        semantic = {"skipped": False, "embedding_model": payload.get("embedding_model"), **stats(sem_samples)}
    elif allow_semantic:
        semantic = {"skipped": True, "reason": payload.get("code", "unavailable")}
    log(f"retrieval: hit@1 {hits_top1}/{docs}, hit@5 {hits_top5}/{docs}, mode {mode}")
    return {
        "mode": mode,
        "E1": {"alias": alias_of("E1"), **stats(e1_samples)},
        "E3": {"alias": alias_of("E3"), **stats(e3_samples), "chunks_total": chunks_total},
        "E4": {"alias": alias_of("E4"), **stats(e4_samples)},
        "hit_rate": {
            "top_1": round(hits_top1 / docs, 2),
            "top_5": round(hits_top5 / docs, 2),
            "queries": docs,
            "negative_control_clean": negative_clean,
        },
        "semantic": semantic,
    }
def _text_chars(node) -> int:
    """Total characters under any "text" key — the content an agent would re-read."""
    total = 0
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "text" and isinstance(value, str):
                total += len(value)
            else:
                total += _text_chars(value)
    elif isinstance(node, list):
        for item in node:
            total += _text_chars(item)
    return total
def phase_context_recovery(digest_entries: list[dict]) -> dict:
    """Compare restoring context via R0 against replaying a raw session transcript.

    The baseline is measured from this project's own local agent session transcripts
    (same directory convention as mine_transcripts.py). Only aggregate sizes are
    recorded — no transcript content, names, or paths leave the machine.
    """
    entry = digest_entries[-1]
    r0_bytes = entry.get("r0_payload_bytes", 0)
    result: dict = {
        "r0_scale": entry["scale"],
        "r0_payload_bytes": r0_bytes,
        "r0_tokens_approx": max(1, round(r0_bytes / 4)),
        "transcripts": {"found": False},
    }
    transcript_dir = default_transcript_dir()
    if transcript_dir is None:
        log("context recovery: no local session transcripts found; baseline skipped")
        return result
    files = sorted(transcript_dir.glob("*.jsonl")) if transcript_dir.is_dir() else []
    if not files:
        log("context recovery: no local session transcripts found; baseline skipped")
        return result
    raw_sizes = sorted((path.stat().st_size, path) for path in files)
    median_size, median_path = raw_sizes[len(raw_sizes) // 2]  # Upper median when the count is even.
    chars = 0
    with open(median_path, encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            try:
                chars += _text_chars(json.loads(line))
            except json.JSONDecodeError:
                continue
    tokens = max(1, round(chars / 4))
    result["transcripts"] = {
        "found": True,
        "count": len(files),
        "median_raw_bytes": median_size,
        "median_session_text_chars": chars,
        "median_session_text_tokens_approx": tokens,
    }
    result["ratio_vs_transcript_text"] = max(1, round(tokens / result["r0_tokens_approx"]))
    log(f"context recovery: R0 ~{result['r0_tokens_approx']} tokens vs median transcript "
        f"~{tokens} tokens ({result['ratio_vs_transcript_text']}x)")
    return result
def machine_info() -> dict:
    """Return coarse, non-identifying runtime metadata recorded with benchmark results."""
    try:
        from importlib.metadata import version

        pyturso = version("pyturso")
    except Exception:
        pyturso = "unknown"
    return {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor() or "unknown",
        "python": platform.python_version(),
        "pyturso": pyturso,
        "kaizen_tool_version": _TOOL_VERSION,
    }
def machine_line(machine: dict) -> str:
    """Format benchmark machine metadata as one human-readable line."""
    return (f"{machine['platform']}, {machine['machine']}, Python {machine['python']}, "
            f"pyturso {machine['pyturso']}")
def fmt_table(headers: list[str], rows: list[list[str]]) -> str:
    """Render a column-aligned Markdown table."""
    # Prettier-compatible: cells padded to column width, separator dashes fill the column.
    widths = [max(len(headers[c]), 3, *(len(row[c]) for row in rows)) for c in range(len(headers))]
    def line(cells: list[str]) -> str:
        return "| " + " | ".join(cell.ljust(widths[c]) for c, cell in enumerate(cells)) + " |"
    out = [line(headers), "| " + " | ".join("-" * w for w in widths) + " |"]
    out.extend(line(row) for row in rows)
    return "\n".join(out)
def mermaid_xychart(title: str, x_labels: list[str], series: list[tuple[str, list[float]]],
                    y_label: str = "ms") -> str:
    """Render a Mermaid xychart for one or more numeric series."""
    y_max = max((value for _kind, values in series for value in values), default=0.0)
    y_top = max(1, math.ceil(y_max * 1.15))
    labels = ", ".join(f'"{label}"' for label in x_labels)
    lines = ["```mermaid", "xychart-beta", f'    title "{title}"', f"    x-axis [{labels}]",
             f'    y-axis "{y_label}" 0 --> {y_top}']
    for kind, values in series:
        lines.append(f"    {kind} [{', '.join(str(round(v, 1)) for v in values)}]")
    lines.append("```")
    return "\n".join(lines)
def write_ops_chart(results: dict, iterations: int) -> str:
    """Render the write-operation median-latency Mermaid chart."""
    ops = list(results["write_ops"])
    medians = [results["write_ops"][op]["median_ms"] for op in ops]
    return mermaid_xychart(f"Write-op latency, median ms (N={iterations}, local libSQL)", ops,
                           [("bar", medians)])
def _fmt_num(value: float) -> str:
    if value == 0:
        return "0"
    if value >= 100:
        return f"{value:,.0f}"
    if value >= 10:
        return f"{value:.0f}"
    return f"{value:.1f}"
def svg_bar_chart(title: str, labels: list[str], values: list[float], y_label: str) -> str:
    """A self-contained SVG bar chart (white background so it reads in dark mode too)."""
    if not values or len(labels) != len(values):
        raise ValueError("SVG bar chart requires one label per non-empty value")
    width, height = 760, 380
    ml, mr, mt, mb = 76, 24, 64, 56
    plot_w, plot_h = width - ml - mr, height - mt - mb
    y_top = max(values) * 1.15 or 1.0
    slot = plot_w / len(values)
    bar_w = slot * 0.6
    font = 'font-family="-apple-system, Segoe UI, Helvetica, Arial, sans-serif"'
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}">',
        f'<rect width="{width}" height="{height}" rx="8" fill="#ffffff" stroke="#d0d7de"/>',
        f'<text x="{width / 2}" y="30" text-anchor="middle" {font} font-size="16" '
        f'font-weight="600" fill="#1f2328">{escape(title)}</text>',
        f'<text x="{ml}" y="{mt - 12}" {font} font-size="11" fill="#57606a">{escape(y_label)}</text>',
    ]
    for i in range(5):
        value = y_top * i / 4
        y = mt + plot_h - plot_h * i / 4
        parts.append(f'<line x1="{ml}" y1="{y:.1f}" x2="{width - mr}" y2="{y:.1f}" '
                     f'stroke="#d0d7de" stroke-width="{1.2 if i == 0 else 0.6}"/>')
        parts.append(f'<text x="{ml - 8}" y="{y + 4:.1f}" text-anchor="end" {font} '
                     f'font-size="11" fill="#57606a">{_fmt_num(value)}</text>')
    for i, (label, value) in enumerate(zip(labels, values)):
        x = ml + i * slot + (slot - bar_w) / 2
        bar_h = plot_h * value / y_top
        y = mt + plot_h - bar_h
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" '
                     f'rx="3" fill="#2f81f7"/>')
        parts.append(f'<text x="{x + bar_w / 2:.1f}" y="{max(y - 7, mt - 2):.1f}" '
                     f'text-anchor="middle" {font} font-size="12" font-weight="600" '
                     f'fill="#1f2328">{_fmt_num(value)}</text>')
        parts.append(f'<text x="{x + bar_w / 2:.1f}" y="{mt + plot_h + 22}" text-anchor="middle" '
                     f'{font} font-size="12" fill="#1f2328">{escape(label)}</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"
