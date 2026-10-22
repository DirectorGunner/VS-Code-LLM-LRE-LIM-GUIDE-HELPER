"""One revision of the repository as a graph: its nodes, its edges with their evidence sites, and every unresolved site
with its reason, extracted from the files of one commit or of the working tree."""
from kaizen_components.language_text import word
from kaizen_components.message_display import capture as owned_capture, exception as display_exception

from .inputs import MAX_FILE_BYTES, ROOT_PACKAGE, language
from .python_extract import parse_python, resolve_python
from .scripts_md import extract_markdown, extract_script

SITE_CANDIDATES = 8


def module_name(path):
    name = path[:-3].replace("/", ".")
    return name[:-9] if name.endswith(".__init__") else name


def parent_of(path):
    return path.rsplit("/", 1)[0] if "/" in path else ROOT_PACKAGE


def call_counts():
    return {"sites": 0, "resolved": 0, "candidate": 0, "unresolved": 0, "by_reason": {}, "by_rule": {}}


class Revision:
    """The graph of one revision: nodes, edges with their sites, unresolved sites, and the extraction state the
    resolvers share. ``typescript`` is the compiler bridge or None; a TypeScript file the bridge does not compile, every
    one when there is no bridge, falls back to the pattern extractor and is counted as such, and the bridge puts its
    TypeScript configuration rows on the revision. ``gaps`` names the subjects the inputs left unread, each skipped
    with its gap and carrying no node."""

    def __init__(self, paths, blobs, typescript=None, gaps=None):
        self.paths = paths
        self.blobs = blobs
        self.typescript = typescript
        self.gaps = gaps or {}
        self.present = set(paths)
        self.parsed = {path for path in paths if blobs[path] is not None and len(blobs[path]) <= MAX_FILE_BYTES}
        self.nodes = {}
        self.edges = {}
        self.unresolved = {}
        self.members = {}
        self.class_bases = {}
        self.subclasses = {}
        self.module_scopes = {}
        self.lines = {}
        self.failures = []
        self.skipped = [{"path": path, "reason": reason} for path, reason in sorted(self.gaps.items())]
        self.methods = {}
        self.modules = {module_name(path): path for path in paths if path.endswith(".py")}
        self.calls = {}
        self.languages = {}
        self.typescript_configurations = []

    def scope_path(self, scope):
        while scope.parent is not None:
            scope = scope.parent
        return scope.symbol

    def is_class(self, symbol):
        return self.nodes.get(symbol, {}).get("kind") == "class"

    def add_packages(self, path):
        parts = path.split("/")
        for depth in range(1, len(parts)):
            directory = "/".join(parts[:depth])
            if directory not in self.nodes:
                self.nodes[directory] = {"kind": "package", "lang": None, "label": parts[depth - 1],
                                         "parent": "/".join(parts[:depth - 1]) if depth > 1 else None}
        if len(parts) == 1 and ROOT_PACKAGE not in self.nodes:
            self.nodes[ROOT_PACKAGE] = {"kind": "package", "lang": None, "label": ROOT_PACKAGE, "parent": None}

    def add_file(self, path):
        self.add_packages(path)
        self.nodes[path] = {"kind": "file", "lang": language(path), "label": path.rsplit("/", 1)[-1], "parent": parent_of(path)}

    def add_symbol(self, path, name, kind, parent):
        symbol = f"{parent}::{name}"
        if __debug__ and not (parent in self.nodes):
            raise display_exception(AssertionError, 'graph.invariant.symbol_parent', parent=owned_capture(parent))
        if symbol not in self.nodes:
            self.nodes[symbol] = {"kind": kind, "lang": language(path), "label": name, "parent": parent}
        return symbol

    def set_text(self, identity, doc, names):
        if doc:
            self.nodes[identity]["doc"] = doc
        if names:
            self.nodes[identity]["names"] = names

    def add_site(self, source, target, kind, evidence, status, line, text, rule, others, callee=None, bases=(), truncated=()):
        """One site of one edge: the line and its text, the callee or path expression when the statement holds
        several, the rule that resolved it, its status and the other candidates of its set when the status is
        candidate, the unresolved bases that may supply its member first, each as its class and its spelling, and the
        bounds that cut its search."""
        edge = self.edges.setdefault((source, target, kind), {"ev": evidence, "sites": {}})
        key = (line, text, callee or "")
        if key not in edge["sites"]:
            site = {"l": line, "x": text, "k": rule, "st": status}
            if callee:
                site["f"] = callee
            if others:
                site["c"] = sorted(others)[:SITE_CANDIDATES]
            if bases:
                site["u"] = [list(pair) for pair in bases][:SITE_CANDIDATES]
            if truncated:
                site["tr"] = list(truncated)
            edge["sites"][key] = site

    def unresolved_site(self, owner, kind, line, callee, reason, candidates):
        self.unresolved.setdefault(owner, []).append((kind, line, callee, reason, tuple(sorted(candidates)[:SITE_CANDIDATES])))

    def count_call(self, lang, status, reason, rule):
        stats = self.calls.setdefault(lang, call_counts())
        stats["sites"] += 1
        stats[status] += 1
        if status == "unresolved":
            stats["by_reason"][reason] = stats["by_reason"].get(reason, 0) + 1
        else:
            stats["by_rule"][rule] = stats["by_rule"].get(rule, 0) + 1

    def extract(self):
        typescript_paths = []
        for path in self.paths:
            blob = self.blobs[path]
            lang = language(path)
            if blob is None or len(blob) > MAX_FILE_BYTES:
                self.skipped.append({"path": path, "reason": "missing" if blob is None else word('runtime.graph.knowledge.answer.larger_bytes', max_bytes=MAX_FILE_BYTES)})
                continue
            self.languages[lang] = self.languages.get(lang, 0) + 1
            self.add_file(path)
            if lang == "python":
                parse_python(self, path, blob)
            elif lang == "typescript":
                typescript_paths.append(path)
            elif lang in ("javascript", "powershell", "shell"):
                extract_script(self, path, blob.decode("utf-8", "replace"), lang)
        compiled = self.typescript(self) if self.typescript is not None else set()
        for path in typescript_paths:
            if path not in compiled:
                self.methods[path] = "regex"
                extract_script(self, path, self.blobs[path].decode("utf-8", "replace"), "typescript")
        for path in self.paths:
            if language(path) == "markdown" and path in self.nodes:
                extract_markdown(self, path, self.blobs[path].decode("utf-8", "replace"))
        resolve_python(self)
        dangling = [edge for edge in self.edges if edge[0] not in self.nodes or edge[1] not in self.nodes]
        if __debug__ and not (not dangling):
            raise display_exception(AssertionError, 'graph.invariant.dangling_edges', edges=owned_capture(dangling[:3]))
        for owner in self.unresolved:
            if __debug__ and not (owner in self.nodes):
                raise display_exception(AssertionError, 'graph.invariant.unresolved_owner', owner=owned_capture(owner))
        return self

    def summary(self):
        kinds, types = {}, {}
        for node in self.nodes.values():
            kinds[node["kind"]] = kinds.get(node["kind"], 0) + 1
        for (_, _, kind), edge in self.edges.items():
            types[kind] = types.get(kind, 0) + 1
        unresolved = sum(len(v) for v in self.unresolved.values())
        calls = " ".join(f"{lang}:sites={c['sites']},resolved={c['resolved']},candidate={c['candidate']},unresolved={c['unresolved']}" for lang, c in sorted(self.calls.items()))
        return (f"files={sum(self.languages.values())} skipped={len(self.skipped)} parse_failures={len(self.failures)} calls {calls} unresolved_sites={unresolved}"
                + " | nodes " + " ".join(f"{k}={v}" for k, v in sorted(kinds.items())) + " | files " + " ".join(f"{k}={v}" for k, v in sorted(self.languages.items()))
                + " | edges " + " ".join(f"{k}={v}" for k, v in sorted(types.items())))
