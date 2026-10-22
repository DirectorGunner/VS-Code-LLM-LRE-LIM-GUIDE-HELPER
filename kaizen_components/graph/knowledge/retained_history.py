"""Retain stored commit frames when optional Git history cannot be refreshed.

Only the current-folder frame is replaced. Source text, call sites, unresolved calls, call accounting
and historical identities remain represented at their original commit revisions. Positions are recomputed over the
new union so the independent two-dimensional containment layout remains valid.
"""
import copy
import json
from pathlib import Path

from . import store
from .assemble import status_at
from .layout import place, plane_metrics
from .relationship_contract import NODE_KINDS

OMISSION_NOTE = "Retained history's omitted unresolved rows are upper bounds; their call membership was not stored."


def load(path):
    """Return retained payload and exact full accounting, or None when no graph exists."""
    if not Path(path).is_file():
        return None
    conn = store.open_readonly(path)
    try:
        return store.load_payload(conn), [json.loads(row[0]) for row in conn.execute("SELECT accounting_json FROM graph_revision ORDER BY rev")]
    finally:
        conn.close()


def intervals(rows, mapping):
    alive = sorted(new for old, new in mapping.items() if any(start <= old and (end is None or old < end) for start, end in rows))
    result = []
    for value in alive:
        if result and result[-1][1] == value:
            result[-1][1] = value + 1
        else:
            result.append([value, value + 1])
    return result


def text_rows(row, mapping):
    held = intervals(row["intervals"], mapping)
    if not held:
        return []
    if row.get("text"):
        return [dict(variant, i=found) for variant in row["text"] if (found := intervals(variant["i"], mapping))]
    return [{"i": held, "label": row["label"], "kind": row["kind"], "doc": row.get("doc", ""), "names": row.get("names", "")}]


def distinct_text(rows):
    variants = {}
    for row in rows:
        key = tuple(row[name] for name in ("label", "kind", "doc", "names"))
        variants.setdefault(key, {**row, "i": []})["i"].extend(row["i"])
    return list(variants.values())


def node_rows(old, new, old_map, new_map):
    sources = ({row["id"]: row for row in data["nodes"]} for data in (old, new))
    previous, current = sources
    result = []
    for identity in sorted(previous.keys() | current.keys()):
        rows = [(source[identity], mapping) for source, mapping in ((previous, old_map), (current, new_map)) if identity in source]
        held = [(row, mapping) for row, mapping in rows if intervals(row["intervals"], mapping)]
        if not held:
            continue
        row = copy.deepcopy(held[-1][0])
        row["intervals"] = [item for source, mapping in held for item in intervals(source["intervals"], mapping)]
        row["text"] = distinct_text([item for source, mapping in held for item in text_rows(source, mapping)])
        latest = max(row["text"], key=lambda value: max(start for start, _ in value["i"]))
        row.update({key: latest[key] for key in ("label", "kind", "doc", "names")})
        if len(row["text"]) == 1:
            row.pop("text")
        for key in ("m", "un", "un_more"):
            row.pop(key, None)
        methods = [item for source, mapping in held for item in intervals(source.get("m", []), mapping)]
        if methods:
            row["m"] = methods
        unresolved = []
        for source, mapping in held:
            for original in source.get("un", []):
                if active := intervals(original[4], mapping):
                    changed = copy.deepcopy(original)
                    changed[4] = active
                    unresolved.append(changed)
        if unresolved:
            row["un"] = unresolved
        omitted = max(source.get("un_more", 0) for source, _ in held)
        if omitted:
            row["un_more"] = omitted
        result.append(row)
    return result


def edge_rows(old, new, old_map, new_map):
    result = {}
    for data, mapping in ((old, old_map), (new, new_map)):
        for source in data["edges"]:
            active = intervals(source["intervals"], mapping)
            if not active:
                continue
            key = source["s"], source["t"], source["type"]
            row = result.setdefault(key, {**copy.deepcopy(source), "intervals": [], "sites": []})
            row["intervals"].extend(active)
            row["st"] = source["st"]
            row["ev"] = source["ev"]
            for site in source["sites"]:
                if held := intervals(site["i"], mapping):
                    row["sites"].append({**copy.deepcopy(site), "i": held})
    for row in result.values():
        latest = max(end - 1 for _, end in row["intervals"])
        row["st"] = status_at(row["sites"], latest)
    return [result[key] for key in sorted(result)]


def layout_and_stats(data):
    nodes, edges = data["nodes"], data["edges"]
    positions, plane, descendants = place({row["id"]: {"parent": row["parent"]} for row in nodes}, [(row["s"], row["t"]) for row in edges])
    kinds, languages, types, evidence = {}, {}, {}, {}
    for row in nodes:
        identity = row["id"]
        row.update(zip(("x", "y", "z"), (round(value, 1) for value in positions[identity])))
        row.update(zip(("x2", "y2", "w2", "h2"), (round(value, 1) for value in plane[identity])))
        row["desc"] = descendants[identity]
        kinds[row["kind"]] = kinds.get(row["kind"], 0) + 1
        if row["kind"] == "file":
            languages[row["lang"]] = languages.get(row["lang"], 0) + 1
    for row in edges:
        types[row["type"]] = types.get(row["type"], 0) + 1
        evidence[row["ev"]] = evidence.get(row["ev"], 0) + 1
    data["stats"] = {"nodes": len(nodes), "edges": len(edges), "kinds": kinds, "langs": languages, "types": types, "evidence": evidence}
    data["plane"] = plane_metrics()


def open_current_intervals(data):
    """Represent presence through the newest frame with an open interval, as the view's label rendering requires."""
    end = len(data["revisions"]) + 1
    groups = []
    for node in data["nodes"]:
        groups.extend([node["intervals"], node.get("m", [])])
        groups.extend(row["i"] for row in node.get("text", []))
        groups.extend(row[4] for row in node.get("un", []))
    for edge in data["edges"]:
        groups.append(edge["intervals"])
        groups.extend(site["i"] for site in edge["sites"])
    for group in groups:
        for interval in group:
            if interval[1] == end:
                interval[1] = None


def source_history(previous, accounting):
    """Project stored history without inventing call evidence or rereading unavailable source."""
    data, full = copy.deepcopy(previous), copy.deepcopy(accounting)
    nodes = {row["id"]: row for row in data["nodes"] if row["kind"] in NODE_KINDS}
    while True:
        parents = {row["parent"] for row in nodes.values()}
        empty = {identity for identity, row in nodes.items() if row["kind"] == "package" and identity not in parents}
        if not empty:
            break
        for identity in empty:
            del nodes[identity]
    for row in nodes.values():
        if "un" in row:
            row["un"] = [site for site in row["un"] if site[0] == "calls"]
            if not row["un"]:
                row.pop("un")
    data["nodes"] = list(nodes.values())
    data["edges"] = [row for row in data["edges"] if row["type"] == "calls" and row["s"] in nodes and row["t"] in nodes]
    for row in [*data["revisions"], *full]:
        rev = row["rev"]
        def alive(spans):
            return any(start <= rev and (end is None or rev < end) for start, end in spans)
        edges = [edge for edge in data["edges"] if alive(edge["intervals"])]
        row["edges"] = {"calls": len(edges)} if edges else {}
        row["unresolved_sites"] = {key: value for key, value in row.get("unresolved_sites", {}).items() if key == "calls"}
        if "sites" in row:
            sites = sum(alive(site["i"]) for edge in edges for site in edge["sites"])
            row["sites"] = {"calls": sites} if sites else {}
        if "nodes" in row:
            kinds = {}
            for node in nodes.values():
                if alive(node["intervals"]):
                    text = next((value for value in node.get("text", []) if alive(value["i"])), node)
                    kinds[text["kind"]] = kinds.get(text["kind"], 0) + 1
            row["nodes"] = kinds
        if "unresolved_reasons" in row:
            reasons = {}
            for language in row["calls"].values():
                for reason, count in language.get("by_reason", {}).items():
                    reasons[reason] = reasons.get(reason, 0) + count
            row["unresolved_reasons"] = dict(sorted(reasons.items()))
    return data, full


def merge(retained, current, accounting):
    """Combine stored source/call commit frames with the newly extracted folder frame and their accounting."""
    if retained is None:
        return current, accounting
    previous, full = source_history(*retained)
    commits = [row for row in previous["revisions"] if row["kind"] == "commit"]
    if not commits:
        return current, accounting
    old_map = {row["rev"]: index for index, row in enumerate(commits, 1)}
    new_map = {row["rev"]: len(commits) + index for index, row in enumerate(current["revisions"], 1)}
    current["nodes"] = node_rows(previous, current, old_map, new_map)
    current["edges"] = edge_rows(previous, current, old_map, new_map)
    current["revisions"] = [{**row, "rev": old_map[row["rev"]]} for row in commits] + [{**row, "rev": new_map[row["rev"]]} for row in current["revisions"]]
    combined = [{**row, "rev": old_map[row["rev"]]} for row in full if row["rev"] in old_map]
    combined.extend({**row, "rev": new_map[row["rev"]]} for row in accounting)
    current["snapshot"]["history"].update(retained=len(commits), oldest=commits[0]["short"], newest=commits[-1]["short"],
                                             stored_built=previous["built"], refreshed=False)
    if any(row.get("un_more", 0) for row in current["nodes"]):
        current["snapshot"]["history"]["unresolved_omission_bound"] = True
        current["snapshot"]["notes"].append(OMISSION_NOTE)
    open_current_intervals(current)
    layout_and_stats(current)
    return current, combined
