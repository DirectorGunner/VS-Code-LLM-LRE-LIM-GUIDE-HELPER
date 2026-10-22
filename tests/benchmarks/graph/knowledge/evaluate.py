"""Bounded source-semantic checks through the public graph service against an explicit owned store.

Expected values are supplied by independent source readers or fixed negative controls. No graph output supplies an
expectation. Results preserve actual observations, denials, freshness and omissions; they do not claim whole-graph quality.
"""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.graph.knowledge import configuration, store
from kaizen_components.hashing import file_sha256
from kaizen_components.manage import graph_service as service

SEARCH = SimpleNamespace(family="manage", area="graph", verb="search")
RETURN = SimpleNamespace(family="manage", area="graph", verb="return")


def options_of(case, rows_limit):
    if case["type"] == "selection":
        return {"--query": case["query"], "--limit": str(rows_limit)}
    if case["type"] == "callers":
        return {"--id": case["id"]}
    raise ValueError(f"unsupported source check: {case['type']}")


def found_of(case, answer):
    if case["type"] == "selection":
        seed = answer["seed"]
        return {"rule": seed["rule"], "node": seed["node"]["id"] if seed["node"] else None,
                "count": seed["candidate_count"], "candidates": sorted(row["id"] for row in seed["candidates"])}
    return {"sources": sorted({edge["s"] for edge in answer["edges"]
                               if edge["type"] == "calls" and edge["direction"] == "in" and edge["st"] == "resolved"})}


def located_at(store_path):
    """Bind an explicit store to its source folder without consulting live registration settings."""
    store_path = Path(store_path).resolve()
    conn = store.open_readonly(store_path)
    try:
        facts = store.build_facts(conn)
        revisions = len(store.revisions(conn))
    finally:
        conn.close()
    registered = {name: facts[name] for name in ("built", "head", "dirty", "input_sha256")}
    registered.update(revisions=revisions, store_sha256=file_sha256(store_path))
    location = {"path": store_path.as_posix(), "page": None, "registered": registered}

    def located(leaf, selected):
        if facts["project"]["checkout_id"] != selected.checkout_id:
            raise KaizenDenied("DENIED_GRAPH_PROJECT_MISMATCH", {
                "store": store_path.as_posix(), "required_action": "evaluate the store against the folder it was built from"}, exit_code=2)
        return store.open_readonly(store_path), dict(location)

    return located


def evaluate(cases, store_path, active):
    """Observe every case through current graph service calls; a miss or denial remains a failed case."""
    settings = configuration.settings()
    active = Path(active).resolve()
    selected = service.project.select(str(active), active)
    results, store_ids, snapshot, freshness = [], set(), None, None
    with patch.object(service, "located", located_at(store_path)), patch.object(service, "registered", return_value=None):
        conn, location = service.located(RETURN, selected)
        conn.close()
        for case in cases:
            leaf, verb = (SEARCH, "search") if case["type"] == "selection" else (RETURN, "return")
            options = {**options_of(case, settings["rows_limit"]), "--repository": str(active)}
            row = {"description": case["description"], "type": case["type"], "expected": case["expected"]}
            try:
                answer = service.execute(leaf, verb, options, active)
            except KaizenDenied as denial:
                row.update(hit=False, denied=denial.code, denial_fields=denial.fields, found=None)
                results.append(row)
                continue
            store_ids.add(answer["store"]["registered"]["store_sha256"])
            snapshot, freshness = snapshot or answer["snapshot"], freshness or answer["freshness"]
            found = found_of(case, answer)
            row.update(hit=found == case["expected"], found=found, limits=answer["limits"], omissions=answer["omissions"])
            if case["type"] == "selection":
                row["selected_kind"] = answer["seed"]["node"]["kind"] if answer["seed"]["node"] else None
            results.append(row)
    assert len(store_ids) <= 1, f"answers came from several stores: {sorted(store_ids)}"
    return {"cases": len(results), "hits": sum(int(row["hit"]) for row in results), "results": results,
            "store": location, "snapshot": snapshot, "freshness": freshness}


def exit_code(report):
    """An empty run or any miss cannot establish a successful verification."""
    return 0 if report["cases"] > 0 and report["hits"] == report["cases"] else 1
