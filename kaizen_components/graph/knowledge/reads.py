"""Reads over the derived store: the seed rule that turns a query into one node or a candidate list among the nodes
alive at the revision read, by the label each held there, every node answered with the label and kind it held at that
revision, bounded neighbourhood walks with named hub skips, impact walks that never skip and carry the
weakest status of the path that reached each node, the return of one node with its evidence at a revision, the snapshot
with the extractor, language coverage, skipped subjects and TypeScript configurations of the build
and the revision read, the freshness of the store's source tree against the working tree, and the
fixed text rendering of every answer. Every bounded or pruned answer names its limits and its omissions; an impact
answer lists possible effects and never a completeness guarantee."""
import json
import re
import time
import unicodedata

from kaizen_components.language_text import word
from ...paths import shown_error
from . import store
from .assemble import status_at
from .inputs import GitUnavailable, worktree_identity
from kaizen_components.message_display import capture, exception

RELATIONS = {"calls": ("calls", "called by")}
EVIDENCE = {"static": "static analysis of the source"}
# A candidate call weakens the certainty of every caller reached through it.
STATUS_RANK = {"resolved": 0, "candidate": 1}
IMPACT = {"calls": "in"}
MODES = ("neighbourhood", "impact")
SEED_RULES = ("exact id", "unique label", "unique path suffix", "unique substring", "full-text match")
# A label a node carries in one of its text variants, at whichever revision; the seed keeps a match only where the label
# is the one the node held at the revision read.
HELD_LABEL = "EXISTS (SELECT 1 FROM json_each(text_json) WHERE json_extract(value, '$.label') = ?)"
HELD_LABEL_WITHIN = "EXISTS (SELECT 1 FROM json_each(text_json) WHERE instr(json_extract(value, '$.label'), ?) > 0)"
# Each query word matches the start of a token in a node's labels, names or docstrings, a label weighing most.
FULL_TEXT = "SELECT id FROM graph_text WHERE graph_text MATCH ? ORDER BY bm25(graph_text, 0, 10, 5, 1), id"
BOUNDARY = "/:#"
ERROR_TEXT = 300
FRESHNESS_FACTS = ("source_sha256", "input_sha256", "source_policy")
COVERAGE_GROUPS = (("semantic", "semantic"), ("pattern", "patterns"), ("file_only", "file node only"))
UNSUPPORTED_SHOWN = 6
SKIPPED_SHOWN = 20


class NodeAbsent(Exception):
    """No node carries the id."""


class RevisionAbsent(Exception):
    """The store holds no revision of that number."""


def alive(row, rev):
    return any(start <= rev and (end is None or rev < end) for start, end in row["intervals"])


def weakest(*statuses):
    return max(statuses, key=lambda status: STATUS_RANK.get(status, len(STATUS_RANK)))


def revision_rows(conn):
    return store.revisions(conn)


def resolve_revision(conn, revision):
    """The revision row a read works at: the newest by default, or the numbered one, which must exist."""
    rows = revision_rows(conn)
    if revision is None:
        return rows[-1], len(rows)
    for row in rows:
        if row["rev"] == revision:
            return row, len(rows)
    raise exception(RevisionAbsent, 'runtime.manage.graph.reads.revision', revision=capture(revision), count=capture(len(rows)))


def node(conn, node_id):
    row = conn.execute(f"SELECT {', '.join(store.NODE_COLUMNS)} FROM graph_node WHERE id = ?", (node_id,)).fetchone()
    return store.load_node(row) if row else None


def edges_of(conn, node_id, rev):
    """The node's out-edges and in-edges alive at the revision, each with its status there, in a fixed order."""
    columns = ", ".join(store.EDGE_COLUMNS)
    out_rows = conn.execute(f"SELECT {columns} FROM graph_edge WHERE source = ? AND type = 'calls' ORDER BY type, target", (node_id,)).fetchall()
    in_rows = conn.execute(f"SELECT {columns} FROM graph_edge WHERE target = ? AND source != ? AND type = 'calls' ORDER BY type, source", (node_id, node_id)).fetchall()
    out_edges = [at_revision(edge, rev) for edge in map(store.load_edge, out_rows) if alive(edge, rev)]
    in_edges = [at_revision(edge, rev) for edge in map(store.load_edge, in_rows) if alive(edge, rev)]
    return out_edges, in_edges


def at_revision(edge, rev):
    """The edge with the status its sites alive at the revision give it, so a read never answers a later status."""
    edge["st"] = status_at(edge["sites"], rev)
    return edge


def method_at(row, rev):
    """regex when the node's TypeScript file was read by line patterns at the revision, else None: the language's own method."""
    return "regex" if row.get("m") and alive({"intervals": row["m"]}, rev) else None


def variant_at(row, rev):
    """The node's text variant alive at the revision, or None when its label, kind, doc and names never changed or it is
    not present then."""
    return next((variant for variant in row.get("text") or [] if alive({"intervals": variant["i"]}, rev)), None)


def folded(text):
    """The text in lower case without accents, as the full-text index compares it."""
    return "".join(char for char in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(char))


def words_of(text):
    """The words of a text as the full-text index splits them: runs of letters and digits, an underscore splitting."""
    return re.findall(r"[^\W_]+", text)


def holds_words(row, rev, words):
    """Whether every word starts a word of the label, names or docstring the node held at the revision."""
    held = variant_at(row, rev) or row
    tokens = words_of(folded(" ".join(held.get(key) or "" for key in ("label", "names", "doc"))))
    return all(any(token.startswith(word) for token in tokens) for word in words)


def label_at(row, rev):
    return (variant_at(row, rev) or row)["label"]


def node_brief(row, rev):
    """The node with the label and kind it held at the revision, or its newest ones when it is not present then."""
    held = variant_at(row, rev) or row
    return {"id": row["id"], "kind": held.get("kind", row["kind"]), "lang": row["lang"], "label": held["label"], "alive": alive(row, rev)}


def ranked(rows, query, rev):
    """Candidates in the order a chooser wants, by the label each held at the revision: an exact label first, then a
    label prefix, a label match, an id match, shorter labels before longer ones, then the id."""
    lowered = query.lower()

    def score(label):
        label = label.lower()
        if label == lowered:
            return 0
        if label.startswith(lowered):
            return 1
        if lowered in label:
            return 2
        return 3

    return sorted(rows, key=lambda row: (score(label_at(row, rev)), len(label_at(row, rev)), row["id"]))


def seed(conn, query, rev, rows):
    """The seed rule: an exact id wins whatever its intervals; else a unique label; else a unique path suffix at a
    boundary; else a unique substring of an id or label, each of the three among the nodes alive at the revision and by
    the label each held there, so a namesake dead there, or a node that carries the label only at another revision,
    never makes a live name ambiguous and is counted as not alive instead; else the query's words matched in the
    full-text index and ranked by relevance, among the nodes alive at the revision. Several live matches answer the
    ranked candidate list and no walk."""
    exact = node(conn, query)
    if exact is not None:
        return {"rule": SEED_RULES[0], "query": query, "node": exact, "candidates": [], "candidate_count": 0, "not_alive": 0}
    lookups = (
        (SEED_RULES[1], f"SELECT id FROM graph_node WHERE label = ? OR {HELD_LABEL} ORDER BY id", (query, query), None, lambda row: label_at(row, rev) == query),
        (SEED_RULES[2], "SELECT id FROM graph_node WHERE substr(id, -?) = ? ORDER BY id", (len(query), query),
         lambda node_id: len(node_id) > len(query) and node_id[-len(query) - 1] in BOUNDARY, None),
        (SEED_RULES[3], f"SELECT id FROM graph_node WHERE instr(id, ?) > 0 OR instr(label, ?) > 0 OR {HELD_LABEL_WITHIN} ORDER BY id", (query, query, query),
         None, lambda row: query in row["id"] or query in label_at(row, rev)),
    )
    words = words_of(query)
    if words:
        held = [folded(word) for word in words]
        lookups += ((SEED_RULES[4], FULL_TEXT, (" ".join(f'"{word}"*' for word in words),), None, lambda row: holds_words(row, rev, held)),)
    not_alive = 0
    for rule, sql, params, keep, named in lookups:
        ids = [row[0] for row in conn.execute(sql, params).fetchall()]
        if keep is not None:
            ids = [node_id for node_id in ids if keep(node_id)]
        matched = [node(conn, node_id) for node_id in ids]
        live = [row for row in matched if alive(row, rev) and (named is None or named(row))]
        if rule != SEED_RULES[4] or live:
            # Text that matches no live node leaves the count of the name rules, which match what the query names.
            not_alive = len(matched) - len(live)
        if len(live) == 1:
            return {"rule": rule, "query": query, "node": live[0], "candidates": [], "candidate_count": 1, "not_alive": not_alive}
        if len(live) > 1:
            order = live if rule == SEED_RULES[4] else ranked(live, query, rev)
            return {"rule": rule, "query": query, "node": None, "candidates": [node_brief(row, rev) for row in order[:rows]],
                    "candidate_count": len(live), "not_alive": not_alive}
    return {"rule": None, "query": query, "node": None, "candidates": [], "candidate_count": 0, "not_alive": not_alive}


class Walk:
    """A bounded traversal from one seed: the listed nodes with their depth, degree and the edge that reached them,
    the edges among the listed nodes, and every limit and omission met on the way."""

    def __init__(self, conn, seed_row, rev, depth, rows, hub_degree, skip_hubs):
        self.conn, self.rev, self.depth, self.rows, self.hub_degree, self.skip_hubs = conn, rev, depth, rows, hub_degree, skip_hubs
        self.listed = {seed_row["id"]: {"row": seed_row, "depth": 0, "via": None, "status": "resolved"}}
        self.adjacent, self.beyond_rows, self.hubs, self.not_expanded = {}, set(), [], []

    def edges(self, node_id):
        if node_id not in self.adjacent:
            self.adjacent[node_id] = edges_of(self.conn, node_id, self.rev)
        return self.adjacent[node_id]

    def degree(self, node_id):
        out_edges, in_edges = self.edges(node_id)
        return len(out_edges) + len(in_edges)

    def reach(self, other_id, edge, depth, status):
        """List a node reached by an edge, or count it beyond the rows; a node reached again at the same depth by a
        stronger path takes that path's status."""
        entry = self.listed.get(other_id)
        if entry is not None:
            if entry["depth"] == depth and STATUS_RANK[status] < STATUS_RANK[entry["status"]]:
                entry["status"], entry["via"] = status, (edge["s"], edge["t"], edge["type"])
            return False
        if len(self.listed) >= self.rows:
            self.beyond_rows.add(other_id)
            return False
        row = node(self.conn, other_id)
        self.listed[other_id] = {"row": row, "depth": depth, "via": (edge["s"], edge["t"], edge["type"]), "status": status}
        return True

    def run(self, mode):
        frontier = list(self.listed)
        for depth in range(1, self.depth + 1):
            next_frontier = []
            for node_id in frontier:
                if self.skip_hubs and mode == MODES[0] and depth > 1 and self.degree(node_id) > self.hub_degree:
                    self.hubs.append({"id": node_id, "degree": self.degree(node_id)})
                    continue
                for other_id, edge in self.steps(node_id, mode):
                    status = weakest(self.listed[node_id]["status"], edge["st"]) if mode == MODES[1] else "resolved"
                    if self.reach(other_id, edge, depth, status):
                        next_frontier.append(other_id)
            frontier = next_frontier
        if frontier:
            self.not_expanded = [node_id for node_id in frontier if not (self.skip_hubs and mode == MODES[0] and self.degree(node_id) > self.hub_degree)]

    def steps(self, node_id, mode):
        """The (neighbour, edge) pairs a walk follows from a node: every alive edge in a neighbourhood walk, and in an
        impact walk the edges along which a change of this node travels."""
        out_edges, in_edges = self.edges(node_id)
        pairs = []
        for edge in in_edges:
            if mode == MODES[0] or IMPACT[edge["type"]] in ("in", "both"):
                pairs.append((edge["s"], edge))
        for edge in out_edges:
            if mode == MODES[0] or IMPACT[edge["type"]] in ("out", "both"):
                pairs.append((edge["t"], edge))
        return pairs

    def node_rows(self, mode):
        rows = []
        for node_id, entry in sorted(self.listed.items(), key=lambda item: (item[1]["depth"], item[0])):
            degree = self.degree(node_id)
            row = {**node_brief(entry["row"], self.rev), "depth": entry["depth"], "degree": degree, "hub": degree > self.hub_degree, "via": entry["via"]}
            if mode == MODES[1]:
                row["path_status"] = entry["status"]
            rows.append(row)
        return rows

    def edge_rows(self):
        """The alive edges whose both ends are listed, each once, and the count of edges leaving the listed set."""
        seen, rows, leaving = set(), [], 0
        for node_id in self.listed:
            out_edges, in_edges = self.edges(node_id)
            for edge in out_edges + in_edges:
                key = (edge["s"], edge["t"], edge["type"])
                if key in seen:
                    continue
                seen.add(key)
                if edge["s"] in self.listed and edge["t"] in self.listed:
                    rows.append(edge_brief(edge, self.rev))
                else:
                    leaving += 1
        rows.sort(key=lambda row: (row["s"], row["t"], row["type"]))
        return rows, leaving

    def unresolved_sites(self):
        """Unresolved sites on the listed nodes at the revision: what no walk follows."""
        sites, more = 0, 0
        for entry in self.listed.values():
            for row in entry["row"].get("un") or []:
                if row[0] == "calls" and alive({"intervals": row[4]}, self.rev):
                    sites += row[6]
            more += entry["row"].get("un_more") or 0
        return sites, more


def edge_brief(edge, rev):
    """The edge's identity, evidence and status at the revision with the count of its sites alive there."""
    return {"s": edge["s"], "t": edge["t"], "type": edge["type"], "ev": edge["ev"], "st": edge["st"], "ft": bool(edge.get("ft")), "sites": len(site_rows(edge, rev))}


def snapshot(conn, revision_row, held):
    """The build's identity and extraction facts with the revision read and that revision's coverage and TypeScript
    accounting."""
    facts = store.build_facts(conn)
    return {**facts, "revision": revision_row, "revisions": held, **store.revision_extraction(conn, revision_row["rev"])}


def freshness(root, facts, source_policy=None):
    """The store's build identity against the working tree now, computed by the build's definition with its exclusions:
    fresh, stale with the differing source facts named, or undetermined when collection moves or the fingerprint needs
    migration. Source bytes use the saved policy; a different active policy independently makes the build stale.
    Git availability is reported separately. Freshness compares the source tree only."""
    from . import configuration

    started = time.perf_counter()
    if facts.get("input_version", 1) != 2:
        return {"state": "undetermined", "reason": word('runtime.graph.knowledge.answer.stored_source_fingerprint_needs'),
                "migration_required": True, "stored_input_version": facts.get("input_version", 1), "input_version": 2,
                "seconds": round(time.perf_counter() - started, 3)}
    source_policy = configuration.source_policy() if source_policy is None else source_policy
    try:
        identity = worktree_identity(root, facts.get("excluded") or (), facts.get("source_policy"))
    except (GitUnavailable, OSError) as error:
        return {"state": "undetermined", "reason": shown_error(error)[:ERROR_TEXT], "seconds": round(time.perf_counter() - started, 3)}
    if not identity["collection"]["consistent"]:
        changed = "; ".join(f"{row['path']} ({row['reason']})" for row in identity["collection"]["changed"])
        return {"state": "undetermined", "reason": f"the working tree changed while it was read: {changed}"[:ERROR_TEXT], 
                "seconds": round(time.perf_counter() - started, 3)}
    compared = {**identity, "source_policy": source_policy}
    differences = [name for name in FRESHNESS_FACTS if facts.get(name) != compared[name]]
    policy_changed = "source_policy" in differences
    return {"state": "stale" if differences else "fresh", "compared": list(FRESHNESS_FACTS), "checked": identity["time"],
            "head": identity["head"], "dirty": identity["dirty"],
            "status_rows": identity["status_rows"], "input_sha256": identity["input_sha256"], "subjects": identity["subjects"],
            "source_sha256": identity["source_sha256"], "history": identity["history"], "policy_changed": policy_changed,
            "stored_source_policy": facts.get("source_policy"), "configured_source_policy": source_policy,
            "required_action": word('runtime.graph.knowledge.required_action.run_manage_graph_reconcile') if policy_changed else None,
            "differences": differences, "seconds": round(time.perf_counter() - started, 3)}


def search(conn, root, settings, query=None, anchor=None, mode=MODES[0], limit=None, revision=None):
    """A search answer: the seed the query or anchor names, the walk from it in the mode, its limits and omissions, the
    snapshot read and its freshness, and the fixed text."""
    store.require_contract(conn)
    revision_row, held = resolve_revision(conn, revision)
    rev = revision_row["rev"]
    rows = limit if limit is not None else settings["rows"]
    if anchor is not None:
        seed_row = node(conn, anchor)
        if seed_row is None:
            raise NodeAbsent(anchor)
        found = {"rule": "anchor", "query": anchor, "node": seed_row, "candidates": [], "candidate_count": 1, "not_alive": 0}
    else:
        found = seed(conn, query, rev, rows)
    answer = {"kind": "search", "mode": mode, "seed": {"rule": found["rule"], "query": found["query"], "candidate_count": found["candidate_count"],
                                                        "candidates": found["candidates"], "node": node_brief(found["node"], rev) if found["node"] else None,
                                                        "not_alive": found["not_alive"]},
              "limits": {"depth": settings["walk_depth"], "depth_limit": settings["walk_depth_limit"], "rows": rows, "rows_limit": settings["rows_limit"],
                         "hub_degree": settings["hub_degree"], "skip_hubs": bool(settings["skip_hubs"]) and mode == MODES[0]},
              "nodes": [], "edges": [], "omissions": {"walked": False, "hubs_skipped": [], "not_expanded": [], "nodes_beyond_rows": 0, "edges_leaving": 0,
                                                       "unresolved_sites": 0, "unresolved_rows_beyond_store_limit": 0}}
    if found["node"] is not None:
        walk = Walk(conn, found["node"], rev, settings["walk_depth"], rows, settings["hub_degree"], answer["limits"]["skip_hubs"])
        walk.run(mode)
        answer["nodes"] = walk.node_rows(mode)
        answer["edges"], leaving = walk.edge_rows()
        sites, more = walk.unresolved_sites()
        answer["omissions"] = {"walked": True, "hubs_skipped": walk.hubs, "not_expanded": walk.not_expanded, "nodes_beyond_rows": len(walk.beyond_rows),
                               "edges_leaving": leaving, "unresolved_sites": sites, "unresolved_rows_beyond_store_limit": more}
    if mode == MODES[1]:
        answer["possible_effects"] = True
        answer["complete"] = False
    answer["snapshot"] = snapshot(conn, revision_row, held)
    answer["freshness"] = freshness(root, answer["snapshot"], settings.get("source_policy"))
    answer["text"] = render(answer)
    return answer


def text_at(row, rev):
    """The label, doc and names of a node as of the revision: its variant alive then, or its single text."""
    variant = variant_at(row, rev)
    if variant is not None:
        return {"label": variant["label"], "doc": variant["doc"], "names": variant["names"], "variants": len(row["text"])}
    return {"label": row["label"], "doc": row.get("doc") or "", "names": row.get("names") or "", "variants": len(row.get("text") or [])}


def site_rows(edge, rev):
    return [site for site in edge["sites"] if alive({"intervals": site["i"]}, rev)]


def retrieve(conn, root, settings, anchor, limit=None, revision=None):
    """A return answer: one node with its text as of the revision, its alive edges with their sites, its unresolved
    rows, its children, the snapshot and freshness, and the fixed text."""
    store.require_contract(conn)
    revision_row, held = resolve_revision(conn, revision)
    rev = revision_row["rev"]
    rows = limit if limit is not None else settings["rows"]
    row = node(conn, anchor)
    if row is None:
        raise NodeAbsent(anchor)
    out_edges, in_edges = edges_of(conn, anchor, rev)
    edges = [{**edge_brief(edge, rev), "direction": "out", "site_rows": site_rows(edge, rev)} for edge in out_edges]
    edges += [{**edge_brief(edge, rev), "direction": "in", "site_rows": site_rows(edge, rev)} for edge in in_edges]
    children = [child for child in conn.execute("SELECT intervals_json FROM graph_node WHERE parent = ?", (anchor,)).fetchall()]
    alive_children = sum(1 for (intervals,) in children if alive({"intervals": json.loads(intervals)}, rev))
    unresolved = [{"kind": u[0], "callee": u[1], "reason": u[2], "lines": u[3], "candidates": u[5], "sites": u[6]}
                  for u in row.get("un") or [] if u[0] == "calls" and alive({"intervals": u[4]}, rev)]
    answer = {"kind": "return", "node": {**node_brief(row, rev), "parent": row["parent"], "intervals": row["intervals"], "descendants": row["desc"],
                                          "method": method_at(row, rev), "children_alive": alive_children, "text": text_at(row, rev)},
              "edges": edges[:rows], "unresolved": unresolved,
              "limits": {"rows": rows, "rows_limit": settings["rows_limit"]},
              "omissions": {"edges_beyond_rows": max(0, len(edges) - rows), "unresolved_rows_beyond_store_limit": row.get("un_more") or 0},
              "snapshot": snapshot(conn, revision_row, held)}
    answer["freshness"] = freshness(root, answer["snapshot"], settings.get("source_policy"))
    answer["text"] = render(answer)
    return answer


def node_text(row):
    return f"{row['id']} [{row['kind']}" + (f", {row['lang']}" if row["lang"] else "") + "]" + ("" if row["alive"] else " (not present at this revision)")


def edge_text(edge):
    return (f"{edge['s']} → {edge['t']} · {RELATIONS[edge['type']][0]} · {edge['st']} · {EVIDENCE[edge['ev']]} · {edge['sites']} site"
            + ("" if edge["sites"] == 1 else "s") + (" · from test-associated code" if edge["ft"] else ""))


def site_text(site):
    """One evidence site: its line, rule, status and callee, the unresolved bases that may supply its member first and
    the bounds that cut its search, then its statement."""
    parts = [f"line {site['l']}", site.get("k") or "", site["st"], site.get("f") or ""]
    parts.append("unresolved bases " + ", ".join(f"{text} of {owner}" for owner, text in site["u"]) if site.get("u") else "")
    parts.append("truncated " + ", ".join(site["tr"]) if site.get("tr") else "")
    text = " · ".join(part for part in parts if part)
    return text + (f" · {site['x']}" if site.get("x") else "")


def coverage_text(coverage):
    """A revision's coverage as one part per method group, then the files of no known language, the most frequent
    extensions first, and the skipped subjects by their reason."""
    parts = [f"{name} " + ", ".join(f"{lang} {count}" for lang, count in coverage[group].items()) for group, name in COVERAGE_GROUPS if coverage[group]]
    ranked = sorted(coverage["unsupported"].items(), key=lambda item: (-item[1], item[0]))
    shown = ", ".join(f"{extension} {count}" for extension, count in ranked[:UNSUPPORTED_SHOWN])
    more = f", {len(ranked) - UNSUPPORTED_SHOWN} more extensions" if len(ranked) > UNSUPPORTED_SHOWN else ""
    parts.append(f"no support {sum(coverage['unsupported'].values())} files" + (f" ({shown}{more})" if ranked else ""))
    reasons = ", ".join(f"{reason} {count}" for reason, count in coverage["skipped"].items())
    parts.append(f"{sum(coverage['skipped'].values())} skipped" + (f" ({reasons})" if reasons else ""))
    return " · ".join(parts)


def configuration_text(row, gap):
    """One TypeScript configuration with its status, file count and failures, and its reason unless it is the gap the
    Extraction line already names."""
    files = "" if row["files"] is None else f" {row['files']} files"
    failures = f", {row['failures']} failures" if row["failures"] else ""
    reason = f" ({row['reason']})" if row["reason"] and row["reason"] != gap else ""
    return f"{row['config']} {row['status']}{files}{failures}{reason}"


def extraction_lines(s):
    """Source coverage, skipped subjects and TypeScript configuration accounting."""
    e, c, t = s["extractor"], s["coverage"], s["typescript"]
    gap = e.get("typescript_gap")
    if e.get("typescript"):
        compiler = f"typescript {e['typescript']}, node {e['node']}"
    else:
        compiler = f"typescript not run: {gap}" if gap else "typescript compiler run over no file"
    lines = ["Extraction: " + (coverage_text(c) + " · " if c else "") + f"extractor {e['component_sha256'][:12]}, python {e['python']}, {compiler}"]
    if s["skipped"]:
        more = f"; {len(s['skipped']) - SKIPPED_SHOWN} more" if len(s["skipped"]) > SKIPPED_SHOWN else ""
        lines.append("Skipped: " + "; ".join(f"{row['path']} ({row['reason']})" for row in s["skipped"][:SKIPPED_SHOWN]) + more)
    if t and (t["compiled"] or t["regex"] or t.get("configurations")):
        rows = "; ".join(configuration_text(row, gap) for row in t.get("configurations") or []) or "no tsconfig.json"
        lines.append(f"TypeScript: {t['compiled']} compiled, {t['regex']} by line patterns · configurations: {rows}")
    return lines


def header_lines(answer):
    s, f, r = answer["snapshot"], answer["freshness"], answer["snapshot"]["revision"]
    tree = ("Git change status unavailable" if s["dirty"] is None else
            f"working tree modified ({s['status_rows']} status rows)" if s["dirty"] else "clean working tree")
    excluded = f" · {len(s['excluded'])} paths excluded from every revision" if s.get("excluded") else ""
    p = s["project"]
    lines = [f"Project: {p['name']} · {p['root']} · {p['worktree']} worktree · checkout {p['checkout_id']} · project {p['project_id']}",
             f"Snapshot: head {(s['head'] or '')[:12]} · built {s['built']} · {tree} · revision {r['rev']}/{s['revisions']} {r['label']}{excluded}"]
    lines.extend(extraction_lines(s))
    if f["state"] == "undetermined":
        lines.append(f"Freshness: undetermined · {f['reason']} · checked in {f['seconds']} s · covers the source tree only")
    else:
        differences = ", ".join(f["differences"]) + " differ" if f["differences"] else "folder manifest and source input hashes match"
        lines.append(f"Freshness: {f['state']} · {differences} · checked {f['checked']} over {f['subjects']} subjects in {f['seconds']} s"
                     " · covers the source tree only")
        if f.get("policy_changed"):
            lines.append(f"Source policy changed: {f['required_action']}; source hashes above use the stored policy.")
    return lines


def excluded_text(seed_found, rev):
    """The matches the seed rule left out because they are not alive at the revision, when there were any."""
    count = seed_found["not_alive"]
    return f" · {count} match{'' if count == 1 else 'es'} not alive at revision {rev} excluded" if count else ""


def search_lines(answer):
    seed_found, limits, omissions, rev = answer["seed"], answer["limits"], answer["omissions"], answer["snapshot"]["revision"]["rev"]
    excluded = excluded_text(seed_found, rev)
    lines = []
    if seed_found["node"] is None:
        count = seed_found["candidate_count"]
        if count:
            lines.append(f"Seed: {count} candidates by {seed_found['rule']}, {len(seed_found['candidates'])} listed{excluded} · no walk")
        else:
            lines.append(f"Seed: no node alive at revision {rev} matches {seed_found['query']!r}{excluded} · no walk")
        lines.extend("  " + node_text(candidate) for candidate in seed_found["candidates"])
        return lines
    lines.append(f"Seed: {seed_found['rule']} · {node_text(seed_found['node'])}{excluded}")
    hubs = "on" if limits["skip_hubs"] else "off"
    lines.append(f"Walk: {answer['mode']} · depth {limits['depth']} of at most {limits['depth_limit']} · rows {limits['rows']} of at most {limits['rows_limit']}"
                 f" · hub skipping {hubs} (degree over {limits['hub_degree']})")
    lines.append(f"Nodes ({len(answer['nodes'])} listed, {omissions['nodes_beyond_rows']} beyond rows):")
    for row in answer["nodes"]:
        via = ""
        if row["via"]:
            source, target, kind = row["via"]
            via = f" · {RELATIONS[kind][1]} {source}" if target == row["id"] else f" · {RELATIONS[kind][0]} {target}"
        status = f" · path {row['path_status']}" if "path_status" in row else ""
        lines.append(f"  {row['depth']} {node_text(row)} · degree {row['degree']}" + (" · hub" if row["hub"] else "") + status + via)
    lines.append(f"Edges ({len(answer['edges'])} among listed nodes, {omissions['edges_leaving']} leaving them):")
    lines.extend("  " + edge_text(edge) for edge in answer["edges"])
    skipped = ", ".join(f"{hub['id']} (degree {hub['degree']})" for hub in omissions["hubs_skipped"]) or "none"
    lines.append(f"Omissions: {len(omissions['not_expanded'])} nodes at the depth bound not expanded · hubs skipped: {skipped}"
                 f" · {omissions['unresolved_sites']} unresolved sites on the listed nodes not followed"
                 + (f" · up to {omissions['unresolved_rows_beyond_store_limit']} unresolved rows beyond the store limit" if omissions["unresolved_rows_beyond_store_limit"] else ""))
    if answer["mode"] == MODES[1]:
        lines.append("Impact: possible effects along resolved and candidate caller paths, not a completeness guarantee")
    return lines


def return_lines(answer):
    row, text, omissions = answer["node"], answer["node"]["text"], answer["omissions"]
    lines = [f"Node: {node_text(row)} · parent {row['parent']} · descendants {row['descendants']} across all revisions · {row['children_alive']} children alive"
             + f" · text as of revision {answer['snapshot']['revision']['rev']}" + (f" ({text['variants']} variants across revisions)" if text["variants"] else "")
             + (f" · extracted by {row['method']}" if row["method"] else "")]
    if text["doc"]:
        lines.append(f"Doc: {text['doc']}")
    if text["names"]:
        lines.append(f"Names: {text['names']}")
    lines.append(f"Edges ({len(answer['edges'])} listed, {omissions['edges_beyond_rows']} beyond rows):")
    for edge in answer["edges"]:
        lines.append("  " + edge_text(edge))
        lines.extend("    " + site_text(site) for site in edge["site_rows"])
    lines.append(f"Unresolved ({len(answer['unresolved'])} rows" + (f", up to {omissions['unresolved_rows_beyond_store_limit']} more beyond the store limit" if omissions["unresolved_rows_beyond_store_limit"] else "") + "):")
    for u in answer["unresolved"]:
        lines.append(f"  {u['kind']} {u['callee']} · {u['reason']} · lines {', '.join(str(line) for line in u['lines'])} · {u['sites']} site"
                     + ("" if u["sites"] == 1 else "s") + (f" · candidates {', '.join(u['candidates'])}" if u["candidates"] else ""))
    return lines


def render(answer):
    lines = header_lines(answer)
    lines.extend(search_lines(answer) if answer["kind"] == "search" else return_lines(answer))
    return "\n".join(lines)
