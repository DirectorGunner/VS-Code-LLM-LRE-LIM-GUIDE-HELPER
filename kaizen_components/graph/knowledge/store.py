"""The derived store of the knowledge graph: one SQLite file holding exactly the page payload, one row per node and per
edge with their evidence as JSON columns, a full-text index of each node's labels, names and docstrings, one row per
revision, one build row carrying the snapshot identity, the extraction frame of each commit with the key of the
extractor that made it (frames.py), and the retained ``tests`` table every repository-owned durable database carries.
A build writes a candidate file, proves the candidate reloads to the payload it was written from and passes an
integrity check, and carries the retained test rows over from the store it replaces; publication then installs it by
one rename, so the last successful store survives every failure before that rename. Reads open the store read-only."""
import json
import sqlite3
from pathlib import Path
from typing import Any

from kaizen_components.json_text import json_text
from ...db_schema_test_data import TESTS_IMMUTABLE_DDL, TESTS_TABLE_DDL
from ...retained_test_rows import preserve_test_rows
from .relationship_contract import ContractMismatch, VERSION, validate_payload
from kaizen_components.message_display import Capture, capture, exception, text

BUILD_COLUMNS = ("built", "project_json", "head", "dirty", "status_rows", "status_sha256", "input_sha256", "snapshot_json", "stats_json", "plane_json", "reasons_json")
REVISION_COLUMNS = ("rev", "kind", "sha", "short", "head", "time", "input_sha256", "dirty", "label", "row_json", "accounting_json")
NODE_COLUMNS = ("id", "kind", "lang", "label", "parent", "x", "y", "z", "x2", "y2", "w2", "h2", "descendants", "intervals_json", "doc", "names", "text_json", "unresolved_json", "un_more", "method")
EDGE_COLUMNS = ("source", "target", "type", "intervals_json", "ev", "st", "ft", "sites_json")
NODE_OPTIONAL = (("doc", "doc"), ("names", "names"), ("text", "text_json"), ("un", "unresolved_json"), ("un_more", "un_more"), ("m", "method"))
JSON_NODE_KEYS = {"intervals_json", "text_json", "unresolved_json", "method"}
DDL = (
    "CREATE TABLE graph_build (id INTEGER PRIMARY KEY CHECK (id = 1), built TEXT NOT NULL, project_json TEXT NOT NULL, head TEXT, dirty INTEGER NOT NULL,"
    " status_rows INTEGER NOT NULL, status_sha256 TEXT NOT NULL, input_sha256 TEXT NOT NULL, snapshot_json TEXT NOT NULL, stats_json TEXT NOT NULL,"
    " plane_json TEXT NOT NULL, reasons_json TEXT NOT NULL) STRICT",
    "CREATE TABLE graph_revision (rev INTEGER PRIMARY KEY, kind TEXT NOT NULL, sha TEXT, short TEXT, head TEXT, time TEXT, input_sha256 TEXT NOT NULL,"
    " dirty INTEGER NOT NULL, label TEXT NOT NULL, row_json TEXT NOT NULL, accounting_json TEXT NOT NULL) STRICT",
    "CREATE TABLE graph_node (id TEXT PRIMARY KEY, kind TEXT NOT NULL, lang TEXT, label TEXT NOT NULL, parent TEXT, x REAL NOT NULL, y REAL NOT NULL,"
    " z REAL NOT NULL, x2 REAL NOT NULL, y2 REAL NOT NULL, w2 REAL NOT NULL, h2 REAL NOT NULL, descendants INTEGER NOT NULL, intervals_json TEXT NOT NULL,"
    " doc TEXT, names TEXT, text_json TEXT, unresolved_json TEXT, un_more INTEGER, method TEXT) STRICT",
    "CREATE TABLE graph_edge (source TEXT NOT NULL, target TEXT NOT NULL, type TEXT NOT NULL, intervals_json TEXT NOT NULL, ev TEXT NOT NULL,"
    " st TEXT NOT NULL, ft INTEGER, sites_json TEXT NOT NULL, PRIMARY KEY (source, target, type)) STRICT",
    "CREATE TABLE graph_frame (sha TEXT PRIMARY KEY, key_json TEXT NOT NULL, accounting_json TEXT NOT NULL, frame BLOB NOT NULL) STRICT",
    "CREATE VIRTUAL TABLE graph_text USING fts5(id UNINDEXED, label, names, doc)",
    "CREATE INDEX graph_edge_target ON graph_edge(target)",
    "CREATE INDEX graph_node_parent ON graph_node(parent)",
    "CREATE INDEX graph_node_label ON graph_node(label)",
    TESTS_TABLE_DDL,
    *TESTS_IMMUTABLE_DDL,
)
TABLES = ("graph_build", "graph_revision", "graph_node", "graph_edge", "graph_text", "graph_frame", "tests")


class StoreAbsent(Exception):
    """No store file at the path: nothing has been built yet, or the build was moved."""


class StoreBusy(Exception):
    """The publication's store rename failed, which on Windows means another process holds the store open; nothing live
    changed."""


def dumps(value):
    return json_text(value, separators=(",", ":"))


def open_readonly(path):
    path = Path(path)
    if not path.is_file():
        raise StoreAbsent(str(path))
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", timeout=5.0, isolation_level=None, uri=True)
    conn.execute("PRAGMA query_only=ON")
    return conn


def open_writable(path):
    conn = sqlite3.connect(str(path), timeout=5.0, isolation_level=None)
    try:
        conn.execute("PRAGMA journal_mode=DELETE")
    except sqlite3.DatabaseError:
        conn.close()
        raise
    return conn


def node_row(node):
    row = [node["id"], node["kind"], node["lang"], node["label"], node["parent"], node["x"], node["y"], node["z"], node["x2"], node["y2"], node["w2"], node["h2"],
           node["desc"], dumps(node["intervals"])]
    for key, column in NODE_OPTIONAL:
        value = node.get(key)
        row.append(None if value is None else (dumps(value) if column in JSON_NODE_KEYS else value))
    return row


def edge_row(edge):
    return [edge["s"], edge["t"], edge["type"], dumps(edge["intervals"]), edge["ev"], edge["st"], 1 if edge.get("ft") else None, dumps(edge["sites"])]


def text_row(node):
    """A node's id and every label, names text and docstring it carries in any revision, for the full-text index."""
    variants = [node, *node.get("text", [])]
    return [node["id"], *("\n".join(dict.fromkeys(value for variant in variants if (value := variant.get(key)))) for key in ("label", "names", "doc"))]


def write_candidate(path, data, accounting, frames=()):
    """Write the payload, the per-revision accounting and the commit frames, each a sha, key, accounting row and frame,
    into a new store file at the path, replacing any earlier file."""
    validate_payload(data, accounting)
    path = Path(path)
    if path.exists():
        path.unlink()
    conn = open_writable(path)
    try:
        for statement in DDL:
            conn.execute(statement)
        conn.execute("BEGIN IMMEDIATE")
        snapshot = data["snapshot"]
        conn.execute(f"INSERT INTO graph_build (id, {', '.join(BUILD_COLUMNS)}) VALUES (1, {', '.join('?' * len(BUILD_COLUMNS))})",
                     (data["built"], dumps(data["project"]), snapshot["head"], int(bool(snapshot["dirty"])), snapshot["status_rows"] or 0, snapshot["status_sha256"] or "",
                      snapshot["input_sha256"], dumps(snapshot), dumps(data["stats"]), dumps(data["plane"]), dumps(data["reasons"])))
        for row, full in zip(data["revisions"], accounting):
            conn.execute(f"INSERT INTO graph_revision ({', '.join(REVISION_COLUMNS)}) VALUES ({', '.join('?' * len(REVISION_COLUMNS))})",
                         (row["rev"], row["kind"], row.get("sha"), row.get("short"), row.get("head"), row.get("time"), row["input_sha256"], int(bool(row["dirty"])),
                          row["label"], dumps(row), dumps(full)))
        conn.executemany(f"INSERT INTO graph_node ({', '.join(NODE_COLUMNS)}) VALUES ({', '.join('?' * len(NODE_COLUMNS))})", (node_row(node) for node in data["nodes"]))
        conn.executemany(f"INSERT INTO graph_edge ({', '.join(EDGE_COLUMNS)}) VALUES ({', '.join('?' * len(EDGE_COLUMNS))})", (edge_row(edge) for edge in data["edges"]))
        conn.executemany("INSERT INTO graph_text (id, label, names, doc) VALUES (?, ?, ?, ?)", (text_row(node) for node in data["nodes"]))
        conn.executemany("INSERT INTO graph_frame (sha, key_json, accounting_json, frame) VALUES (?, ?, ?, ?)",
                         ((sha, dumps(key), dumps(row), frame) for sha, key, row, frame in frames))
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def load_node(row):
    node: dict[str, Any] = dict(zip(NODE_COLUMNS[:14], row[:14]))
    node["desc"] = node.pop("descendants")
    node["intervals"] = json.loads(node.pop("intervals_json"))
    for (key, column), value in zip(NODE_OPTIONAL, row[14:]):
        if value is not None:
            node[key] = json.loads(value) if column in JSON_NODE_KEYS else value
    return node


def load_edge(row):
    edge = {"s": row[0], "t": row[1], "type": row[2], "intervals": json.loads(row[3]), "ev": row[4], "st": row[5]}
    if row[6]:
        edge["ft"] = True
    edge["sites"] = json.loads(row[7])
    return edge


def load_payload(conn):
    """The page payload reconstructed from the rows, equal to the dict the store was written from."""
    build = dict(zip(BUILD_COLUMNS, conn.execute(f"SELECT {', '.join(BUILD_COLUMNS)} FROM graph_build WHERE id = 1").fetchone()))
    revisions = [json.loads(row[0]) for row in conn.execute("SELECT row_json FROM graph_revision ORDER BY rev").fetchall()]
    nodes = [load_node(row) for row in conn.execute(f"SELECT {', '.join(NODE_COLUMNS)} FROM graph_node ORDER BY id").fetchall()]
    edges = [load_edge(row) for row in conn.execute(f"SELECT {', '.join(EDGE_COLUMNS)} FROM graph_edge ORDER BY source, target, type").fetchall()]
    return {"built": build["built"], "project": json.loads(build["project_json"]), "snapshot": json.loads(build["snapshot_json"]), "revisions": revisions,
            "reasons": json.loads(build["reasons_json"]), "nodes": nodes, "edges": edges, "stats": json.loads(build["stats_json"]), "plane": json.loads(build["plane_json"])}


def build_facts(conn):
    """The identity of the build a store holds: the checkout it was built from, what a read reports as its snapshot and
    compares for freshness, with the paths the build excluded so the comparison recomputes the identity the same way,
    the extractor that ran with its TypeScript gap, and the relationship contract version."""
    columns = ("built", "project_json", "head", "dirty", "status_rows", "status_sha256", "input_sha256", "snapshot_json")
    row = conn.execute(f"SELECT {', '.join(columns)} FROM graph_build WHERE id = 1").fetchone()
    facts: dict[str, Any] = dict(zip(columns, row))
    facts["dirty"] = bool(facts["dirty"])
    facts["project"] = json.loads(facts.pop("project_json"))
    snapshot = json.loads(facts.pop("snapshot_json"))
    # Nullable Git observations live in the versioned JSON; numeric columns remain readable by existing stores.
    for key in ("dirty", "status_rows", "status_sha256", "source_sha256", "source_policy", "input_version", "history_status", "history"):
        if key in snapshot:
            facts[key] = snapshot[key]
    facts["excluded"] = snapshot.get("excluded", [])
    facts["extractor"] = snapshot["extractor"]
    facts["relationship_version"] = snapshot.get("relationship_version")
    return facts


def contract_failures(conn):
    """The explicit persisted contract marker, and the full-text index a store an older build wrote lacks; source
    identity versions have another purpose."""
    snapshot = json.loads(conn.execute("SELECT snapshot_json FROM graph_build WHERE id = 1").fetchone()[0])
    failures = [] if snapshot.get("relationship_version") == VERSION else ["relationship contract"]
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'graph_text'").fetchone() is None:
        failures.append("full-text index")
    return failures


def require_contract(conn):
    """Refuse unconverted stores even when a consumer calls the read layer directly."""
    if contract_failures(conn):
        raise ContractMismatch("run manage graph reconcile for this folder before reading its source graph")


def revision_extraction(conn, rev):
    """A revision's language coverage, its TypeScript accounting with the configurations and its skipped subjects with
    their reasons, from the row the page shows."""
    row = json.loads(conn.execute("SELECT row_json FROM graph_revision WHERE rev = ?", (rev,)).fetchone()[0])
    return {"coverage": row.get("coverage"), "typescript": row.get("typescript"), "skipped": row["skipped_rows"]}


def stored_frames(path):
    """Each commit frame of the store at the path by sha, as its key, accounting row and frame; none when there is no
    store or it was written before stores held frames."""
    if not Path(path).is_file():
        return {}
    conn = open_readonly(path)
    try:
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'graph_frame'").fetchone() is None:
            return {}
        return {sha: (json.loads(key), json.loads(row), frame)
                for sha, key, row, frame in conn.execute("SELECT sha, key_json, accounting_json, frame FROM graph_frame")}
    finally:
        conn.close()


def revisions(conn):
    columns = ("rev", "kind", "sha", "short", "head", "time", "input_sha256", "dirty", "label")
    return [dict(zip(columns, row)) for row in conn.execute(f"SELECT {', '.join(columns)} FROM graph_revision ORDER BY rev").fetchall()]


def counts(conn):
    return {table: conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0] for table in TABLES}


def _verify_capture(path):
    """The integrity verdict of a closed store file, "ok" or the check's first complaint; sidecars are litter."""
    for suffix in ("-journal", "-wal", "-shm"):
        if Path(str(path) + suffix).exists():
            return capture(text('runtime.manage.graph.store.sidecar', name=capture(Path(str(path) + suffix).name)))
    conn = open_readonly(path)
    try:
        return Capture(str(conn.execute("PRAGMA integrity_check").fetchone()[0]))
    finally:
        conn.close()


def verify(path):
    """Return the unchanged canonical integrity verdict string."""
    return _verify_capture(path).canonical


def prepare(candidate, target):
    """Carry the retained test rows of the store at the target over into the candidate and check the candidate's
    integrity; the fingerprint of the carried rows, or None when no store exists. Nothing at the target changes."""
    candidate, target = Path(candidate), Path(target)
    fingerprint = None
    if target.is_file():
        source = open_readonly(target)
        try:
            replacement = open_writable(candidate)
            try:
                fingerprint = preserve_test_rows(source, replacement)
            finally:
                replacement.close()
        finally:
            source.close()
    verdict = _verify_capture(candidate)
    if verdict.canonical != "ok":
        raise exception(RuntimeError, 'runtime.manage.graph.store.integrity', verdict=verdict)
    return fingerprint
