"""Database-free code-vector reranker activation benchmark and exact-context proof."""

from __future__ import annotations

from kaizen_components import message_display as display

import math
import time
from typing import Any

from .model_runtime import MODEL_CONTEXT_LIMIT, reranker_batches


BENCHMARK_ID = "quality-64-128-256-exact-32k-v1"
_QUALITY_CASES = (
    (
        "Where is a SHA-256 content digest calculated?",
        "digest = hashlib.sha256(payload).hexdigest()",
        "window.showInformationMessage('Saved successfully')",
    ),
    (
        "Find retry handling for a transient database lock.",
        "for attempt in range(limit):\n    try: return write_tx(operation)\n    except BusyError: backoff(attempt)",
        ".composer-row { display: flex; align-items: center; }",
    ),
    (
        "Find code that parses a JSON response.",
        "payload = json.loads(response_text)\nreturn payload['status']",
        "audio_buffer.normalize(); mixer.render(output_path)",
    ),
    (
        "Find portable path normalization.",
        "relative = resolved.relative_to(devroot).as_posix()",
        "values.sort(key=lambda item: item.score, reverse=True)",
    ),
)
_CANDIDATE_TEMPLATES = (
    "digest = hashlib.sha256(payload).hexdigest()",
    "with write_tx() as transaction:\n    transaction.execute(statement, parameters)",
    "const message = await client.send(request);",
    "fn normalize_path(root: &Path, input: &Path) -> Result<PathBuf> { input.strip_prefix(root) }",
    "public string Serialize<T>(T value) => JsonSerializer.Serialize(value);",
    "std::sort(values.begin(), values.end(), compare_score);",
    ".composer-row { display: flex; gap: 0.5rem; }",
    "if attempt < maximum_attempts:\n    time.sleep(backoff_seconds(attempt))",
)


def _mib(value: int) -> float:
    return round(value / (1024 * 1024), 3)


def _measure(
    runtime: Any,
    query: str,
    documents: list[str],
    *,
    maximum_batch_size: int = 16,
    include_scores: bool = False,
) -> dict[str, Any]:
    lengths = [runtime.token_count(query, document) for document in documents]
    batches = reranker_batches(lengths, maximum_batch_size=maximum_batch_size)
    padded_tokens = sum(max(lengths[index] for index in batch) * len(batch) for batch in batches)
    torch = runtime.torch
    torch.cuda.synchronize()
    baseline_allocated = int(torch.cuda.memory_allocated())
    baseline_reserved = int(torch.cuda.memory_reserved())
    torch.cuda.reset_peak_memory_stats()
    started = time.perf_counter()
    scores = runtime.score(query, documents, maximum_batch_size=maximum_batch_size)
    torch.cuda.synchronize()
    seconds = time.perf_counter() - started
    peak_allocated = int(torch.cuda.max_memory_allocated())
    peak_reserved = int(torch.cuda.max_memory_reserved())
    if len(scores) != len(documents) or not all(math.isfinite(score) for score in scores):
        raise display.exception(RuntimeError, 'runtime.manage.vector_runtime.benchmark.scores')
    result: dict[str, object] = {
        "candidate_count": len(documents),
        "batch_count": len(batches),
        "input_tokens": sum(lengths),
        "padded_tokens": padded_tokens,
        "minimum_pair_tokens": min(lengths),
        "maximum_pair_tokens": max(lengths),
        "seconds": round(seconds, 6),
        "candidates_per_second": round(len(documents) / seconds, 6),
        "input_tokens_per_second": round(sum(lengths) / seconds, 3),
        "baseline_allocated_mib": _mib(baseline_allocated),
        "baseline_reserved_mib": _mib(baseline_reserved),
        "peak_allocated_mib": _mib(peak_allocated),
        "peak_reserved_mib": _mib(peak_reserved),
        "incremental_peak_allocated_mib": _mib(peak_allocated - baseline_allocated),
        "incremental_peak_reserved_mib": _mib(peak_reserved - baseline_reserved),
        "score_minimum": min(scores),
        "score_maximum": max(scores),
    }
    if include_scores:
        result["scores"] = scores
    return result


def _candidate_documents(count: int = 256) -> list[str]:
    documents = []
    for index in range(count):
        body = _CANDIDATE_TEMPLATES[index % len(_CANDIDATE_TEMPLATES)]
        repetitions = 1 + (index % 8)
        documents.append(
            f"# candidate {index}\n" + "\n".join(body for _ in range(repetitions))
        )
    return documents


def _exact_context_document(runtime: Any, query: str) -> tuple[str, int]:
    base = runtime.token_count(query, "")
    if base >= MODEL_CONTEXT_LIMIT:
        raise display.exception(RuntimeError, 'runtime.manage.vector_runtime.benchmark.capacity')
    document = " x" * (MODEL_CONTEXT_LIMIT - base)
    count = runtime.token_count(query, document)
    if count != MODEL_CONTEXT_LIMIT:
        raise display.exception(RuntimeError, 'runtime.manage.vector_runtime.benchmark.exact_context', count=display.capture(count), limit=display.capture(MODEL_CONTEXT_LIMIT))
    return document, count


def run_reranker_hardware_benchmark(runtime: Any) -> dict[str, object]:
    """Prove controlled relevance, candidate scaling, and the exact selected context ceiling."""

    controls = []
    for query, relevant, irrelevant in _QUALITY_CASES:
        measured = _measure(
            runtime,
            query,
            [relevant, irrelevant],
            maximum_batch_size=2,
            include_scores=True,
        )
        scores = list(measured.pop("scores"))
        passed = scores[0] > scores[1]
        controls.append({
            "query": query,
            "relevant_score": scores[0],
            "irrelevant_score": scores[1],
            "seconds": measured["seconds"],
            "passed": passed,
        })
    if not all(bool(control["passed"]) for control in controls):
        raise display.exception(RuntimeError, 'runtime.manage.vector_runtime.benchmark.quality')

    documents = _candidate_documents()
    throughput = []
    query = "Find code that calculates or validates a SHA-256 content digest."
    for candidate_count in (64, 128, 256):
        for run in ("first", "repeat"):
            measured = _measure(runtime, query, documents[:candidate_count])
            measured["run"] = run
            throughput.append(measured)

    exact_query = "Measure the exact full-context reranker profile."
    exact_document, exact_count = _exact_context_document(runtime, exact_query)
    exact_context = []
    for run in ("first", "repeat"):
        measured = _measure(
            runtime,
            exact_query,
            [exact_document],
            maximum_batch_size=1,
            include_scores=True,
        )
        measured["run"] = run
        measured["token_count"] = exact_count
        exact_context.append(measured)

    return {
        "benchmark_id": BENCHMARK_ID,
        "quality_controls": controls,
        "candidate_throughput": throughput,
        "exact_context": exact_context,
    }
