"""Union of the extracted revisions into the page payload: every node and edge with the revision intervals it is alive
in, text variants where a node's label, docstring, names or kind changed, evidence sites each holding the revisions its rule,
status and candidates were found in, unresolved sites with their reasons and each revision's lines, positions from the
layout, the per-revision accounting with each revision's language coverage and TypeScript configurations, and the
snapshot that identifies the build."""
from kaizen_components.message_display import capture as owned_capture, exception as display_exception

import hashlib
import sys
from pathlib import Path

from .inputs import LANGUAGE_METHODS, METHOD_COVERAGE, is_test
from .layout import place, plane_metrics
from .resolve import REASONS
from .relationship_contract import VERSION
from .typescript import unrun_configurations

COMPONENT = Path(__file__).resolve().parent
UNRESOLVED_LIMIT = 400
LINES_LIMIT = 40
STATUS_RANK = {"resolved": 0, "candidate": 1}
REVISION_KEYS = ("skipped", "failures", "calls", "unresolved_reasons", "sites", "nodes", "edges", "unresolved_sites", "languages", "typescript")
NOTES = ("Positions in the three-dimensional view come from containment and a hash of each node's id: proximity means placement, never call strength.",
         "External type declarations resolve against the node_modules installed now for every revision, including the commits.")


def runs(flags):
    """The 1-based half-open intervals over which consecutive flags hold; an open end is None."""
    intervals, start = [], None
    for index, flag in enumerate(flags, start=1):
        if flag and start is None:
            start = index
        if not flag and start is not None:
            intervals.append([start, index])
            start = None
    if start is not None:
        intervals.append([start, None])
    return intervals


def component_identity():
    """One hash over the component's own source, so a store says which extractor and view produced it."""
    digest = hashlib.sha256()
    files = sorted(list(COMPONENT.glob("*.py")) + list(COMPONENT.glob("*.js")) + list(COMPONENT.glob("*.html")) + list((COMPONENT / "view").glob("*.js")))
    for path in files:
        digest.update(path.relative_to(COMPONENT).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\n")
    return digest.hexdigest()


def node_source(identity):
    """The file a node's code lives in: the path before :: or #, for the test-associated flag."""
    return identity.split("::", 1)[0].split("#", 1)[0]


def text_variants(graphs, identity):
    """A node's label, docstring, names and kind in each revision that holds it, one variant per distinct combination
    with the intervals it holds over, or None when all four stay the same; the language and parent follow from the
    node's id, so no revision can change them."""
    per_revision = [text_of(g.nodes[identity]) if identity in g.nodes else None for g in graphs]
    distinct = []
    for value in per_revision:
        if value is not None and value not in distinct:
            distinct.append(value)
    if len(distinct) <= 1:
        return None
    return [{"i": runs([v == d for v in per_revision]), "label": d[0], "doc": d[1], "names": d[2], "kind": d[3]} for d in distinct]


def text_of(node):
    return node.get("label"), node.get("doc", ""), node.get("names", ""), node["kind"]


def status_at(sites, rev):
    """The status of an edge at a revision: the strongest status among its sites alive there, else among every site."""
    alive = [site for site in sites if any(start <= rev and (end is None or rev < end) for start, end in site["i"])]
    return min((site["st"] for site in (alive or sites)), key=STATUS_RANK.__getitem__)


def unresolved_rows(graphs, identity):
    """One row per distinct kind, reason, callee, candidate set and line set with the revision intervals it holds over,
    so a site that moves or multiplies answers each revision with that revision's lines and count."""
    groups = {}
    for index, graph in enumerate(graphs):
        lines = {}
        for kind, line, callee, reason, cands in graph.unresolved.get(identity, []):
            lines.setdefault((kind, reason, callee, cands), set()).add(line)
        for key, found in lines.items():
            groups.setdefault((*key, tuple(sorted(found))), [False] * len(graphs))[index] = True
    rows = []
    for (kind, reason, callee, cands, lines), flags in sorted(groups.items()):
        if __debug__ and not (reason in REASONS):
            raise display_exception(AssertionError, 'graph.invariant.unknown_reason', reason=owned_capture(reason))
        rows.append([kind, callee, reason, list(lines[:LINES_LIMIT]), runs(flags), list(cands), len(lines)])
    return rows


def edge_rows(graphs):
    """One row per edge with one site entry per distinct line, statement, callee, rule, status, candidate set, named
    unresolved bases and truncation, each holding its own revision intervals, so every revision keeps the evidence its
    extraction found; the row's status is
    the status at the newest revision the edge is alive in, and a read at another revision recomputes it from the sites
    alive there."""
    keys = set()
    for graph in graphs:
        keys.update(graph.edges)
    rows = []
    for key in sorted(keys):
        source, target, kind = key
        sites, evidence, latest = {}, None, None
        for index, graph in enumerate(graphs):
            edge = graph.edges.get(key)
            if edge is None:
                continue
            evidence, latest = edge["ev"], index
            for site_key, site in edge["sites"].items():
                identity = (*site_key, site["k"], site["st"], tuple(site.get("c") or ()), tuple(map(tuple, site.get("u") or ())), tuple(site.get("tr") or ()))
                sites.setdefault(identity, {"site": site, "flags": [False] * len(graphs)})["flags"][index] = True
        ordered = sorted(sites.items(), key=lambda item: (item[0][0], item[0][1], item[0][2], item[1]["flags"].index(True)))
        site_rows = [dict(i=runs(entry["flags"]), **entry["site"]) for _, entry in ordered]
        assert latest is not None
        row = {"s": source, "t": target, "type": kind, "intervals": runs([key in g.edges for g in graphs]), "ev": evidence, "st": status_at(site_rows, latest + 1),
               "sites": site_rows}
        if is_test(node_source(source)):
            row["ft"] = True
        rows.append(row)
    return rows


def coverage(graph, typescript, unsupported):
    """A revision's files by how the extractor read them, each group counted by language: semantic extraction from
    Python's syntax tree and the TypeScript compiler, pattern extraction by line patterns and the markdown scan, and the
    file node only; then the listed files of no known language by extension, which are no subjects and carry no node,
    and the skipped subjects no method read, counted by their reason."""
    groups = {"semantic": {}, "pattern": {}, "file_only": {}}
    for lang, count in sorted(graph.languages.items()):
        if lang == "typescript":
            groups["semantic"][lang], groups["pattern"][lang] = typescript["compiled"], typescript["regex"]
        else:
            groups[METHOD_COVERAGE[LANGUAGE_METHODS[lang]["method"]]][lang] = count
    skipped = {}
    for row in graph.skipped:
        skipped[row["reason"]] = skipped.get(row["reason"], 0) + 1
    return {**groups, "unsupported": unsupported, "skipped": dict(sorted(skipped.items()))}


def revision_accounting(graph, identity, rev, label, bridge, typescript_gap=None):
    unresolved_kinds, unresolved_reasons = {}, {}
    for rows in graph.unresolved.values():
        for kind, _, _, reason, _ in rows:
            unresolved_kinds[kind] = unresolved_kinds.get(kind, 0) + 1
            unresolved_reasons[reason] = unresolved_reasons.get(reason, 0) + 1
    edges, sites, kinds = {}, {}, {}
    for (_, _, kind), edge in graph.edges.items():
        edges[kind] = edges.get(kind, 0) + 1
        sites[kind] = sites.get(kind, 0) + len(edge["sites"])
    for node in graph.nodes.values():
        kinds[node["kind"]] = kinds.get(node["kind"], 0) + 1
    configurations = graph.typescript_configurations if bridge is not None else unrun_configurations(graph, typescript_gap)
    typescript = {"compiled": graph.languages.get("typescript", 0) - len(graph.methods), "regex": len(graph.methods), "version": bridge.version if bridge else None,
                  "configurations": configurations}
    facts = {key: value for key, value in identity.items() if key != "unsupported"}
    return {"rev": rev, "label": label, **facts, "files": sum(graph.languages.values()), "parsed": len(graph.parsed), "languages": dict(sorted(graph.languages.items())),
            "skipped": graph.skipped, "failures": graph.failures, "typescript": typescript, "coverage": coverage(graph, typescript, identity["unsupported"]),
            "calls": graph.calls, "unresolved_sites": unresolved_kinds,
            "unresolved_reasons": dict(sorted(unresolved_reasons.items())), "edges": dict(sorted(edges.items())), "sites": dict(sorted(sites.items())), "nodes": dict(sorted(kinds.items()))}


def page_revision(full):
    row = {k: v for k, v in full.items() if k not in REVISION_KEYS}
    row.update({"files": full["files"], "parsed": full["parsed"], "skipped": len(full["skipped"]), "failures": len(full["failures"]), "skipped_rows": full["skipped"],
                "failure_rows": full["failures"], "languages": full["languages"], "typescript": full["typescript"],
                "calls": {lang: {k: v for k, v in c.items() if k in ("sites", "resolved", "candidate", "unresolved")} for lang, c in full["calls"].items()},
                "edges": full["edges"], "unresolved_sites": full["unresolved_sites"]})
    return row


def assemble(graphs, accounting, project, identity, versions, history, head_time, excluded=()):
    """The payload from the extracted revisions in order, the last being the working tree whose identity is given, with
    the project identity of the checkout, the extractor versions, the history facts,
    the newest commit time and the paths the build excluded from every revision."""
    total = len(graphs)
    union = {}
    for graph in graphs:
        union.update(graph.nodes)
    edges = edge_rows(graphs)
    positions, radial, descendants = place({node_id: {"parent": node["parent"]} for node_id, node in union.items()}, [(row["s"], row["t"]) for row in edges])
    node_rows = []
    for node_id in sorted(union):
        node = union[node_id]
        x, y, z = positions[node_id]
        x2, y2, w2, h2 = radial[node_id]
        row = {"id": node_id, "kind": node["kind"], "lang": node["lang"], "label": node["label"], "parent": node["parent"],
               "x": round(x, 1), "y": round(y, 1), "z": round(z, 1), "x2": round(x2, 1), "y2": round(y2, 1), "w2": round(w2, 1), "h2": round(h2, 1),
               "desc": descendants[node_id], "intervals": runs([node_id in graph.nodes for graph in graphs])}
        for key in ("doc", "names"):
            if node.get(key):
                row[key] = node[key]
        variants = text_variants(graphs, node_id)
        if variants:
            row["text"] = variants
        unresolved = unresolved_rows(graphs, node_id)
        if unresolved:
            row["un"] = unresolved[:UNRESOLVED_LIMIT]
            if len(unresolved) > UNRESOLVED_LIMIT:
                row["un_more"] = len(unresolved) - UNRESOLVED_LIMIT
        patterned = runs([node_id in graph.methods for graph in graphs])
        if patterned:
            row["m"] = patterned
        node_rows.append(row)
    for row in edges:
        for start, end in row["intervals"]:
            for rev in range(start, end or total + 1):
                if __debug__ and not (row["s"] in graphs[rev - 1].nodes and row["t"] in graphs[rev - 1].nodes):
                    raise display_exception(AssertionError, 'graph.invariant.edge_endpoints')
    kinds, types, langs, evidence = {}, {}, {}, {}
    for row in node_rows:
        kinds[row["kind"]] = kinds.get(row["kind"], 0) + 1
        if row["kind"] == "file":
            langs[row["lang"]] = langs.get(row["lang"], 0) + 1
    for row in edges:
        types[row["type"]] = types.get(row["type"], 0) + 1
        evidence[row["ev"]] = evidence.get(row["ev"], 0) + 1
    snapshot = {"head": identity["head"], "head_time": head_time, "built": identity["time"], "dirty": identity["dirty"], "status_rows": identity["status_rows"],
                "status_sha256": identity["status_sha256"], "input_sha256": identity["input_sha256"], "subjects": identity["subjects"],
                "collection": identity["collection"], "excluded": sorted(excluded),
                "input_version": identity.get("input_version", 1), "source_sha256": identity.get("source_sha256"),
                "source_policy": identity.get("source_policy"),
                "history_status": identity.get("history"),
                "extractor": {"component_sha256": component_identity(), "python": sys.version.split()[0], **versions},
                "languages": LANGUAGE_METHODS, "history": history, "notes": list(NOTES), "relationship_version": VERSION}
    return {"built": identity["time"], "project": project, "snapshot": snapshot, "revisions": [page_revision(full) for full in accounting], "reasons": REASONS,
            "nodes": node_rows, "edges": edges, "stats": {"nodes": len(node_rows), "edges": len(edges), "kinds": kinds, "langs": langs, "types": types, "evidence": evidence},
            "plane": plane_metrics()}
