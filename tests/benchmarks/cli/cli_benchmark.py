"""Time the phrase commands in process and rewrite the benchmark set under generation/benchmarks/cli.

The caller names a new work directory under work/. The run points KAIZEN at a scratch root inside it and works from
there, copies configuration.toml there, and creates the only database it touches through `manage database reconcile`.
Every command then runs through the entry kaizen.py itself calls, an audit hook refuses every socket connection,
and the scratch root is deleted when the measuring ends. The run record lands in the work directory as
benchmarks.json, and BENCHMARKS.md, benchmarks.json and the two charts are rewritten under generation/benchmarks/cli. Only
derived numbers and coarse machine facts are written.

Usage: python tests/benchmarks/cli/cli_benchmark.py <new work directory under work/>
"""

from __future__ import annotations

import gc
import io
import json
import math
import os
import platform
import shutil
import sqlite3
import statistics
import sys
import time
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

REPO_ROOT = Path(__file__).resolve().parents[3]
OUTPUT_DIR = REPO_ROOT / "generation" / "benchmarks" / "cli"
GENERATOR = "tests/benchmarks/cli/cli_benchmark.py"
WARMUP_CYCLES = 3
TIMED_CYCLES = 50
READ_WARMUP = 2
READ_CALLS = 20
PLAN_LEVELS = (100, 300, 1000)
WRITE_COMMANDS = ("scope plan create", "scope task create", "adapt task revise", "adapt task complete")
# Each read with the record it is anchored on: none, the newest plan, or the newest task.
READ_COMMANDS = (("manage harness status", None), ("adapt plan resume", "plan_id"),
                 ("scope plan return", "plan_id"), ("adapt task return", "task_id"))
START_READS = ("manage harness status", "adapt plan resume")


def log(message: str) -> None:
    print(f"cli_benchmark: {message}", file=sys.stderr, flush=True)


def refuse_network(event: str, _args: tuple[Any, ...]) -> None:
    """Audit hook: a socket connection or a name lookup stops the run."""

    if event in ("socket.connect", "socket.getaddrinfo"):
        raise RuntimeError(f"the benchmark refuses network access ({event})")


class Cli:
    """In-process calls to kaizen.py's entry. A payload is written to its file before the clock starts."""

    def __init__(self, tool_root: Path) -> None:
        from kaizen_components.savmi.entrypoint import main

        self._main = main
        self._payloads = tool_root / "payloads"
        self._payloads.mkdir()

    def call(self, command: str, payload: dict[str, Any] | None = None,
             anchor: str | None = None) -> tuple[float, dict[str, Any], int]:
        """Run one command and answer its milliseconds, its JSON answer, and the answer's characters."""

        argv = command.split()
        if anchor is not None:
            argv += ["--id", anchor]
        if payload is not None:
            path = self._payloads / f"{command.replace(' ', '_')}.json"
            path.write_bytes(json.dumps(payload).encode("utf-8"))
            argv += ["--input_json", str(path)]
        argv.append("--output_json")
        out, err = io.StringIO(), io.StringIO()
        started = time.perf_counter()
        with redirect_stdout(out), redirect_stderr(err):
            code = self._main(argv)
        elapsed = (time.perf_counter() - started) * 1000.0
        if code != 0:
            raise RuntimeError(f"`{command}` answered exit {code}: {err.getvalue().strip() or out.getvalue().strip()}")
        text = out.getvalue().rstrip("\n")
        return elapsed, json.loads(text), len(text)


def seed_doctrine(cli: Cli, tool_root: Path) -> None:
    """Import the repository's exact published critical rules into the isolated benchmark root."""

    from kaizen_components.doctrine.source_configuration import FRAMEWORK_DOCUMENT, SOURCE_ROOTS

    for relative in SOURCE_ROOTS:
        root = tool_root / relative
        if not root.resolve().is_relative_to(tool_root.resolve()):
            raise ValueError("benchmark source root escapes its scratch tool root")
        root.mkdir(parents=True, exist_ok=True)
    source, target = REPO_ROOT / FRAMEWORK_DOCUMENT, tool_root / FRAMEWORK_DOCUMENT
    if not source.resolve().is_relative_to(REPO_ROOT.resolve()) or not target.resolve().is_relative_to(tool_root.resolve()):
        raise ValueError("benchmark adapter escapes its declared repository root")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    destination = tool_root / "docs" / "RULES_critical.md"
    destination.parent.mkdir(parents=True, exist_ok=True)
    raw = (REPO_ROOT / "docs" / "RULES_critical.md").read_bytes()
    destination.write_bytes(raw)
    cli.call("manage rules sync", {"request_id": "benchmark-published-doctrine", "published_snapshot": True})


def cycle(cli: Cli, index: int) -> tuple[dict[str, float], dict[str, str]]:
    """One plan's lifecycle: create it with a task, append a task, then revise and complete that task."""

    tag = f"{index:05d}"
    timings: dict[str, float] = {}
    timings["scope plan create"], plan, _ = cli.call("scope plan create", {
        "title": f"Benchmark plan {tag}", "doctrine_ids": ["CRT-001"],
        "summary": "A benchmark plan.", "body": "A deterministic plan body.",
        "tasks": [{"title": f"Benchmark task {tag}", "summary": "A benchmark task."}]})
    timings["scope task create"], task, _ = cli.call("scope task create", {
        "plan_id": plan["id"], "expected_plan_revision_id": plan["revision_id"],
        "title": f"Benchmark appended task {tag}", "summary": "A benchmark task appended to its plan.",
        "body": "A deterministic task body."})
    task_id = task["id"]
    timings["adapt task revise"], revised, _ = cli.call("adapt task revise", {
        "expected_revision_id": task["revision_id"], "expected_plan_revision_id": task["plan_revision_id"],
        "body": "A deterministic task body, revised."}, task_id)
    timings["adapt task complete"], _, _ = cli.call("adapt task complete", {
        "expected_revision_id": revised["revision_id"], "expected_plan_revision_id": revised["plan_revision_id"]},
        task_id)
    return timings, {"plan_id": plan["id"], "task_id": task_id}


def stats(samples: list[float]) -> dict[str, float]:
    """The median, the nearest-rank 95th percentile and the extremes, in milliseconds."""

    ordered = sorted(samples)
    p95 = ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]
    return {"n": len(ordered), "median_ms": round(statistics.median(ordered), 2), "p95_ms": round(p95, 2),
            "min_ms": round(ordered[0], 2), "max_ms": round(ordered[-1], 2)}


def write_latency(cli: Cli) -> tuple[dict[str, dict[str, float]], dict[str, str]]:
    """Warmup cycles, then timed cycles, on one growing database."""

    samples: dict[str, list[float]] = {command: [] for command in WRITE_COMMANDS}
    newest: dict[str, str] = {}
    for index in range(WARMUP_CYCLES + TIMED_CYCLES):
        timings, newest = cycle(cli, index)
        if index >= WARMUP_CYCLES:
            for command, elapsed in timings.items():
                samples[command].append(elapsed)
    return {command: stats(values) for command, values in samples.items()}, newest


def reads_at_scale(cli: Cli, plans: int, newest: dict[str, str]) -> list[dict[str, Any]]:
    """Seed with the same cycle to each level, then time every read against the newest plan and task."""

    rows = []
    for level in PLAN_LEVELS:
        while plans < level:
            _timings, newest = cycle(cli, plans)
            plans += 1
        log(f"{plans} plans on record")
        for command, anchored_on in READ_COMMANDS:
            anchor = newest[anchored_on] if anchored_on else None
            for _ in range(READ_WARMUP):
                cli.call(command, anchor=anchor)
            calls = [cli.call(command, anchor=anchor) for _ in range(READ_CALLS)]
            characters = calls[-1][2]
            rows.append({"plans": level, "command": command, **stats([call[0] for call in calls]),
                         "answer_characters": characters, "approx_tokens": max(1, round(characters / 4))})
    return rows


def machine_facts() -> dict[str, str]:
    """Coarse facts that name no person, host or path."""

    return {"system": f"{platform.system()} {platform.release()}", "machine": platform.machine(),
            "processor": platform.processor() or "unknown", "logical_cpus": str(os.cpu_count() or "unknown"),
            "python": platform.python_version(), "sqlite": sqlite3.sqlite_version}


def remove_tree(path: Path) -> bool:
    """Delete the scratch root, retrying while Windows releases handles that just closed."""

    for attempt in range(5):
        gc.collect()
        shutil.rmtree(path, ignore_errors=True)
        if not path.exists():
            return True
        time.sleep(0.2 * (attempt + 1))
    log(f"the scratch root {path} is still present")
    return False


def measure(work: Path) -> dict[str, Any]:
    """Every phase against a scratch tool root inside the work directory, which is the working directory while the
    commands run, so their import selects it, and is deleted afterwards."""

    tool_root = work / "tool_root"
    tool_root.mkdir()
    shutil.copyfile(REPO_ROOT / "configuration.toml", tool_root / "configuration.toml")
    os.environ["KAIZEN"] = str(tool_root)
    previous = Path.cwd()
    os.chdir(tool_root)
    sys.path.insert(0, str(REPO_ROOT))
    sys.addaudithook(refuse_network)
    started = time.perf_counter()
    try:
        cli = Cli(tool_root)
        cli.call("manage database reconcile")
        seed_doctrine(cli, tool_root)
        log("write latency")
        write_ops, newest = write_latency(cli)
        log("reads at scale")
        reads = reads_at_scale(cli, WARMUP_CYCLES + TIMED_CYCLES, newest)
        elapsed = round(time.perf_counter() - started, 1)
    finally:
        os.chdir(previous)
        removed = remove_tree(tool_root)
    log(f"scratch root removed: {removed}")
    return {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "generator": GENERATOR,
            "total_seconds": elapsed, "machine": machine_facts(),
            "config": {"warmup_cycles": WARMUP_CYCLES, "timed_cycles": TIMED_CYCLES, "read_warmup": READ_WARMUP,
                       "read_calls": READ_CALLS, "plan_levels": list(PLAN_LEVELS)},
            "write_latency": write_ops, "reads_at_scale": reads, "scratch_root_removed": removed}


def table(headers: list[str], rows: list[list[str]]) -> str:
    """A Markdown table with every column padded to its widest cell."""

    widths = [max(len(headers[column]), 3, *(len(row[column]) for row in rows)) for column in range(len(headers))]

    def line(cells: list[str]) -> str:
        return "| " + " | ".join(cell.ljust(widths[column]) for column, cell in enumerate(cells)) + " |"

    return "\n".join([line(headers), "| " + " | ".join("-" * width for width in widths) + " |",
                      *(line(row) for row in rows)])


def machine_line(machine: dict[str, str]) -> str:
    return (f"{machine['system']}, {machine['machine']}, {machine['processor']}, {machine['logical_cpus']} "
            f"logical CPUs, Python {machine['python']}, SQLite {machine['sqlite']}")


def render_document(results: dict[str, Any]) -> str:
    """BENCHMARKS.md, every number taken from the run's results."""

    config = results["config"]
    levels = config["plan_levels"]
    write_rows = [[f"`{command}`", str(entry["n"]), str(entry["median_ms"]), str(entry["p95_ms"]),
                   str(entry["min_ms"]), str(entry["max_ms"])] for command, entry in results["write_latency"].items()]
    read_rows = [[f"{row['plans']:,}", f"`{row['command']}`", str(row["n"]), str(row["median_ms"]),
                  str(row["p95_ms"]), f"{row['answer_characters']:,}", f"{row['approx_tokens']:,}"]
                 for row in results["reads_at_scale"]]
    start_tokens = sum(row["approx_tokens"] for row in results["reads_at_scale"]
                       if row["plans"] == levels[-1] and row["command"] in START_READS)
    lines = [
        f"<!-- Generated by {GENERATOR} from its own run. Change the generator, not this file. -->",
        "",
        "# Benchmarks",
        "",
        f"Local timings of the `kaizen.py` phrase commands, measured by `{GENERATOR}` against a scratch database it "
        "creates and deletes.",
        "",
        f"Reference machine: {machine_line(results['machine'])}. Generated {results['generated_at']} in "
        f"{results['total_seconds']} s.",
        "",
        "## Method",
        "",
        "- Every command runs in process through the entry `kaizen.py` itself calls, so a timing leaves out "
        "interpreter startup and includes argument parsing, payload checks, the schema admission every write "
        "performs, and every database connection and commit the command makes.",
        "- `KAIZEN` points at a scratch root inside the run's work directory under `work/`, and the run works from "
        "there. It holds a copy of `configuration.toml` and the only database the run touches, created by `manage "
        "database reconcile`. The repository's `db/` is never read or written, an audit hook refuses every socket "
        "connection, and the scratch root is deleted when the measuring ends.",
        "- The engine opens its write connections in WAL mode with `synchronous=FULL`, so every write waits for its "
        "commit to reach the disk.",
        "- One cycle creates a plan with one task (`scope plan create`), appends a task (`scope task create`), "
        "revises it (`adapt task revise`), and completes it (`adapt task complete`).",
        f"- Write latency runs {config['warmup_cycles']} warmup cycles, then {config['timed_cycles']} timed cycles, "
        "on one growing database.",
        f"- Reads at scale: the same cycle seeds the database to {', '.join(f'{level:,}' for level in levels)} "
        f"plans, and at each level every read runs {config['read_warmup']} warmup calls, then "
        f"{config['read_calls']} timed calls, against the newest plan and task.",
        "- Percentiles are nearest-rank, and the clock is `time.perf_counter`. Answer characters count a read's JSON "
        "answer, and approximate tokens are those characters divided by 4.",
        "",
        "## Limits",
        "",
        "- Timings depend on the machine and its load, so the reference run shows a shape, not a guarantee.",
        "- Token counts approximate a tokenizer as characters divided by 4.",
        "- The records are synthetic, with one-line titles and bodies, so real records answer larger.",
        "",
        "## Write latency",
        "",
        table(["Command", "n", "median ms", "p95 ms", "min ms", "max ms"], write_rows),
        "",
        "![Write latency by command, median milliseconds](bench-write-latency.svg)",
        "",
        "## Reads at scale",
        "",
        table(["Plans on record", "Command", "n", "median ms", "p95 ms", "Answer characters", "Approx tokens"],
              read_rows),
        "",
        "## Session start context",
        "",
        "A returning session reads `manage harness status` first, which names what needs "
        "attention (doctrine drift, an unrecorded configuration, the ready programs, the active GOTCHAs, and the "
        "policies in force) and nothing else, then `adapt plan resume` for the plan it continues.",
        "",
        f"At {levels[-1]:,} plans on record, the two answers come to about {start_tokens:,} tokens together.",
        "",
        "![Harness status by plans on record, approximate tokens](bench-context-recovery.svg)",
        "",
        "## Reproduce",
        "",
        "Name a new work directory under `work/`. The run keeps its record there as `benchmarks.json` and rewrites "
        "this document, `benchmarks.json`, and both charts beside it.",
        "",
        "```powershell",
        r'& "$env:DEVROOT\Python\venvs\kaizen\Scripts\python.exe" tests\benchmarks\cli\cli_benchmark.py '
        r"work\<yyyyMMddHHmm>_<subject>",
        "```",
        "",
        "```sh",
        f'"$DEVROOT/Python/venvs/kaizen/bin/python" {GENERATOR} work/<yyyyMMddHHmm>_<subject>',
        "```",
        "",
    ]
    return "\n".join(lines)


def number(value: float) -> str:
    """A chart label: whole numbers from 10 up, one decimal below."""

    if value == 0:
        return "0"
    if value >= 100:
        return f"{value:,.0f}"
    if value >= 10:
        return f"{value:.0f}"
    return f"{value:.1f}"


def bar_chart(title: str, labels: list[str], values: list[float], unit: str) -> str:
    """A self-contained SVG bar chart on a white ground, so it reads on light and dark pages alike."""

    width, height, left, right, top, bottom = 760, 380, 76, 24, 64, 56
    plot_width, plot_height = width - left - right, height - top - bottom
    ceiling = max(values) * 1.15 or 1.0
    slot = plot_width / len(values)
    bar_width = slot * 0.6
    font = 'font-family="-apple-system, Segoe UI, Helvetica, Arial, sans-serif"'
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        f'role="img" aria-label="{escape(title)}">',
        f'<rect width="{width}" height="{height}" rx="8" fill="#ffffff" stroke="#d0d7de"/>',
        f'<text x="{width / 2}" y="30" text-anchor="middle" {font} font-size="16" font-weight="600" '
        f'fill="#1f2328">{escape(title)}</text>',
        f'<text x="{left}" y="{top - 12}" {font} font-size="11" fill="#57606a">{escape(unit)}</text>',
    ]
    for step in range(5):
        y = top + plot_height - plot_height * step / 4
        parts.append(f'<line x1="{left}" y1="{y:.1f}" x2="{width - right}" y2="{y:.1f}" stroke="#d0d7de" '
                     f'stroke-width="{1.2 if step == 0 else 0.6}"/>')
        parts.append(f'<text x="{left - 8}" y="{y + 4:.1f}" text-anchor="end" {font} font-size="11" '
                     f'fill="#57606a">{number(ceiling * step / 4)}</text>')
    for index, (label, value) in enumerate(zip(labels, values)):
        x = left + index * slot + (slot - bar_width) / 2
        bar_height = plot_height * value / ceiling
        y = top + plot_height - bar_height
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_width:.1f}" height="{bar_height:.1f}" rx="3" '
                     f'fill="#2f81f7"/>')
        parts.append(f'<text x="{x + bar_width / 2:.1f}" y="{max(y - 7, top - 2):.1f}" text-anchor="middle" '
                     f'{font} font-size="12" font-weight="600" fill="#1f2328">{number(value)}</text>')
        parts.append(f'<text x="{x + bar_width / 2:.1f}" y="{top + plot_height + 22}" text-anchor="middle" '
                     f'{font} font-size="12" fill="#1f2328">{escape(label)}</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def write_chart(results: dict[str, Any]) -> str:
    commands = list(results["write_latency"])
    return bar_chart(f"Write latency by command, median ms (n={results['config']['timed_cycles']})", commands,
                     [results["write_latency"][command]["median_ms"] for command in commands], "milliseconds")


def context_chart(results: dict[str, Any]) -> str:
    rows = [row for row in results["reads_at_scale"] if row["command"] == "manage harness status"]
    return bar_chart("Harness status by plans on record, approx tokens (chars / 4)",
                     [f"{row['plans']:,} plans" for row in rows], [row["approx_tokens"] for row in rows],
                     "approx tokens")


def work_directory(raw: str) -> Path:
    """The caller's new work directory, which must sit under work/ and must not exist yet."""

    path = Path(raw)
    path = (path if path.is_absolute() else REPO_ROOT / path).resolve()
    work_root = (REPO_ROOT / "work").resolve()
    if work_root not in path.parents:
        raise SystemExit(f"the work directory must sit under {work_root}")
    if path.exists():
        raise SystemExit(f"{path} exists, and each run takes a new work directory")
    return path


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        raise SystemExit(f"usage: python {GENERATOR} <new work directory under work/>")
    work = work_directory(argv[0])
    work.mkdir()
    try:
        results = measure(work)
    except RuntimeError as error:
        log(str(error))
        return 1
    data = json.dumps(results, indent=2) + "\n"
    (work / "benchmarks.json").write_text(data, encoding="utf-8", newline="\n")
    outputs = {"BENCHMARKS.md": render_document(results), "benchmarks.json": data,
               "bench-write-latency.svg": write_chart(results), "bench-context-recovery.svg": context_chart(results)}
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, content in outputs.items():
        (OUTPUT_DIR / name).write_text(content, encoding="utf-8", newline="\n")
        log(f"wrote generation/benchmarks/cli/{name}")
    return 0 if results["scratch_root_removed"] else 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
