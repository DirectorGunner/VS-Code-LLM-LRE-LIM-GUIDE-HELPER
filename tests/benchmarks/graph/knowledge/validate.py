"""Expected source selections and callers derived independently from source text."""
import re

from tests.benchmarks.graph.knowledge import sources


def selection(evidence, query):
    """Apply the public selection order to independently enumerated source identities."""
    if not isinstance(query, str) or not query:
        raise sources.InadmissibleCase("selection requires a nonempty query")
    index = sources.labels(evidence)
    identities = set().union(*index.values()) if index else set()
    if query in identities:
        return {"rule": "exact id", "node": query, "count": 0, "candidates": []}
    unsupported = evidence.code_files_with_word(query)
    if unsupported:
        raise sources.InadmissibleCase(f"matching symbols are not independently enumerated in {unsupported}")
    matches = (
        ("unique label", index.get(query, set())),
        ("unique path suffix", {value for value in identities if value.endswith(query) and len(value) > len(query) and value[-len(query) - 1] in "/:#"}),
        ("unique substring", {value for label, values in index.items() for value in values if query in value or query in label}),
    )
    for rule, found in matches:
        if found:
            return {"rule": rule, "node": next(iter(found)) if len(found) == 1 else None, "count": len(found),
                    "candidates": sorted(found) if len(found) > 1 else []}
    words = re.findall(r"[^\W_]+", query)
    holding = evidence.files_holding_words(words) if words else []
    if holding:
        raise sources.InadmissibleCase(f"full-text matches are not independently enumerated in {holding}")
    return {"rule": None, "node": None, "count": 0, "candidates": []}


def expected_of(case, evidence):
    """Return a supported expectation and its source evidence; refuse unknown or unprovable targets."""
    if case["type"] == "selection":
        return selection(evidence, case["query"]), {"query": case["query"]}
    if case["type"] == "callers":
        found, unclassified = sources.callers(evidence, case["id"])
        return {"sources": sorted(found)}, {"lines": dict(sorted(found.items())), "unclassified_references": unclassified}
    raise sources.InadmissibleCase(f"unsupported source check: {case['type']}")
