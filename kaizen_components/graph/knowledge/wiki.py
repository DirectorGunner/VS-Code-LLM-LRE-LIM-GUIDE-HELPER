"""The codebase wiki: one generated markdown page per folder of a project's knowledge graph whose tree holds code, read at
the store's newest revision and routing from a root page down the folder tree. A folder's page says what the folder is
for from its package docstring, links its parent and the root, routes to each subfolder's page with the first sentence
of that folder's docstring, lists its own files with the first sentence of each docstring, names the command areas
whose handler reaches the folder's tree through resolved calls, and counts by folder the resolved caller and callee
pairs it makes into other folders and receives from them. The pages live under docs/codebase_wiki/ of the project's
data root: the root page CODEBASE_WIKI.md, and the page of folder a/b at a/b.md beside a/b/, which holds its
subfolders' pages. A build leaves that folder out when it lies under the graph's root, so the graph never reads the
wiki back. ``pages`` renders in the active language, ``report`` compares the rendering with the files and ``write``
writes it and removes every other file beneath the folder."""
import json
import posixpath
import re
from collections import defaultdict
from pathlib import Path

from kaizen_components.language_text import word
from .reads import alive

FOLDER = "docs/codebase_wiki"
ROOT_PAGE = "CODEBASE_WIKI.md"
ROOT = "(root)"
CODE_LANGUAGES = frozenset({"python", "typescript", "javascript", "powershell", "shell"})
MARKUP = re.compile(r"<!--.*?-->|</?[A-Za-z][^>]*>", re.S)
SENTENCE = re.compile(r"(.+?[.!?])(?=\s+[A-Z0-9`\"'(\[]|\s*$)")


def excluded(root, data_root):
    """The wiki folder relative to the graph's root when the data root's wiki lies beneath that root, else nothing."""
    try:
        return ((Path(data_root) / FOLDER).resolve().relative_to(Path(root).resolve()).as_posix(),)
    except ValueError:
        return ()


def paragraphs(doc, markup=False):
    """A docstring's paragraphs, each on one line with every < escaped, markup tags and comments first removed from a
    markdown file's text."""
    found = []
    for block in re.split(r"\n\s*\n", MARKUP.sub(" ", doc or "") if markup else doc or ""):
        line = " ".join(block.split())
        if line:
            found.append(line.replace("<", "&lt;"))
    return found


def first_sentence(doc, markup=False):
    """The first sentence of a docstring's first paragraph, the whole paragraph when no sentence ends in it, or None."""
    found = paragraphs(doc, markup)
    if not found:
        return None
    match = SENTENCE.match(found[0])
    return match.group(1) if match else found[0]


class Snapshot:
    """The nodes and resolved calls alive at the store's newest revision, with each node's folder."""

    def __init__(self, conn):
        rev = max(row[0] for row in conn.execute("SELECT rev FROM graph_revision"))
        self.nodes = {}
        for identity, kind, lang, label, parent, intervals, doc in conn.execute(
                "SELECT id, kind, lang, label, parent, intervals_json, doc FROM graph_node"):
            if alive({"intervals": json.loads(intervals)}, rev):
                self.nodes[identity] = {"kind": kind, "lang": lang, "label": label, "parent": parent, "doc": doc}
        self.calls = defaultdict(set)
        for source, target, intervals in conn.execute(
                "SELECT source, target, intervals_json FROM graph_edge WHERE type = 'calls' AND st = 'resolved'"):
            if source in self.nodes and target in self.nodes and alive({"intervals": json.loads(intervals)}, rev):
                self.calls[source].add(target)
        self.folders = {}

    def doc(self, identity):
        return (self.nodes.get(identity) or {}).get("doc")

    def folder(self, identity):
        """The package holding a node, the package itself for a package."""
        if identity not in self.folders:
            node = self.nodes[identity]
            self.folders[identity] = identity if node["kind"] == "package" else self.folder(node["parent"])
        return self.folders[identity]

    def chain(self, folder):
        """A folder and every package above it."""
        found = []
        while folder is not None:
            found.append(folder)
            folder = self.nodes[folder]["parent"]
        return found


def reach(snapshot, areas):
    """Each folder's command areas: those whose handler node reaches a node of the folder's tree by resolved calls."""
    found = defaultdict(set)
    for index, area in enumerate(areas):
        if area["handler"] not in snapshot.nodes:
            continue
        seen, pending = {area["handler"]}, [area["handler"]]
        while pending:
            for target in snapshot.calls.get(pending.pop(), ()):
                if target not in seen:
                    seen.add(target)
                    pending.append(target)
        for folder in {snapshot.folder(identity) for identity in seen}:
            for holder in snapshot.chain(folder):
                found[holder].add(index)
    return found


def crossings(snapshot):
    """By folder, the resolved caller and callee pairs leaving its tree, counted by the callee's folder, and those
    entering it, counted by the caller's folder."""
    out, into = defaultdict(lambda: defaultdict(int)), defaultdict(lambda: defaultdict(int))
    for source, targets in snapshot.calls.items():
        start = snapshot.folder(source)
        above = set(snapshot.chain(start))
        for target in targets:
            end = snapshot.folder(target)
            if end == start:
                continue
            below = set(snapshot.chain(end))
            for folder in above - below:
                out[folder][end] += 1
            for folder in below - above:
                into[folder][start] += 1
    return out, into


def page_of(folder):
    return ROOT_PAGE if folder == ROOT else f"{folder}.md"


def link(page, target):
    return posixpath.relpath(target, posixpath.dirname(page) or ".")


def folder_link(page, folder, listed):
    shown = f"`{folder}`"
    return f"[{shown}]({link(page, page_of(folder))})" if folder in listed else shown


def entry(text, sentence):
    return f"- {text}: {sentence}" if sentence else f"- {text}"


def heading(page, folder, snapshot, command):
    """A page's title, its links up and home or the root's introduction, and the folder's purpose."""
    if folder == ROOT:
        return [f"# {word('runtime.manage.graph.wiki.title')}", "", word('runtime.manage.graph.wiki.introduction', command=command), ""]
    parent = snapshot.nodes[folder]["parent"]
    links = [f"[{word('runtime.manage.graph.wiki.up', folder=f'`{parent}`')}]({link(page, page_of(parent))})"] if parent else []
    links.append(f"[{word('runtime.manage.graph.wiki.title')}]({link(page, ROOT_PAGE)})")
    purpose = paragraphs(snapshot.doc(f"{folder}/__init__.py"))
    return [f"# `{folder}`", "", " · ".join(links), "", purpose[0] if purpose else word('runtime.manage.graph.wiki.no_purpose'), ""]


def counted(page, counts, listed):
    return [f"- {folder_link(page, other, listed)}: {count}" for other, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))]


def pages(conn, areas, command):
    """Every page by its path beneath the wiki folder. ``areas`` lists the command areas as dicts of their label, their
    command page's path from the data root, and their handler's node id; ``command`` is the command that regenerates
    the wiki, quoted on the root page."""
    snapshot = Snapshot(conn)
    listed = {ROOT}
    for identity, node in snapshot.nodes.items():
        if node["kind"] == "file" and node["lang"] in CODE_LANGUAGES:
            listed.update(snapshot.chain(snapshot.folder(identity)))
    children, files = defaultdict(list), defaultdict(list)
    for identity, node in snapshot.nodes.items():
        if node["kind"] == "package" and identity in listed and identity != ROOT:
            children[node["parent"] or ROOT].append(identity)
        elif node["kind"] == "file":
            files[node["parent"]].append(identity)
    reached, (out, into) = reach(snapshot, areas), crossings(snapshot)
    rendered = {}
    for folder in sorted(listed):
        page = page_of(folder)
        sections = (
            ('runtime.manage.graph.wiki.folders',
             [entry(folder_link(page, child, listed), first_sentence(snapshot.doc(f"{child}/__init__.py"))) for child in sorted(children[folder])]),
            ('runtime.manage.graph.wiki.files',
             [entry(f"`{snapshot.nodes[identity]['label']}`", first_sentence(snapshot.doc(identity), snapshot.nodes[identity]["lang"] == "markdown"))
              for identity in sorted(files[folder], key=lambda name: snapshot.nodes[name]["label"])]),
            ('runtime.manage.graph.wiki.areas',
             [f"- [`{areas[index]['label']}`]({link(posixpath.join(FOLDER, page), areas[index]['page'])})"
              for index in sorted(reached[folder], key=lambda index: areas[index]["label"])]),
            ('runtime.manage.graph.wiki.calls', counted(page, out[folder], listed)),
            ('runtime.manage.graph.wiki.callers', counted(page, into[folder], listed)),
        )
        lines = heading(page, folder, snapshot, command)
        for title, entries in sections:
            if entries:
                lines += [f"## {word(title)}", "", *entries, ""]
        rendered[page] = "\n".join(lines).rstrip("\n") + "\n"
    return rendered


def _files(root):
    """Every file beneath the wiki folder by its path there, and its folders deepest first."""
    base = Path(root) / FOLDER
    if not base.is_dir():
        return [], []
    found = sorted(path.relative_to(base).as_posix() for path in base.rglob("*") if not path.is_dir())
    folders = sorted((path for path in base.rglob("*") if path.is_dir()), key=lambda path: len(path.parts), reverse=True)
    return found, folders


def report(root, rendered):
    """The rendering against the files beneath the data root's wiki folder: the drifted, missing and stray pages."""
    base = Path(root) / FOLDER
    present, _ = _files(root)
    drifted = [page for page, text in rendered.items() if page in present and (base / page).read_bytes() != text.encode("utf-8")]
    missing = [page for page in rendered if page not in present]
    stray = [page for page in present if page not in rendered]
    state = {"directory": FOLDER, "pages": len(rendered), "drift": bool(drifted or missing or stray)}
    for key, found in (("drifted", drifted), ("missing", missing), ("stray", stray)):
        if found:
            state[key] = sorted(found)
    return state


def write(root, rendered):
    """Write every page beneath the data root's wiki folder, remove every other file there and the emptied folders, and
    report the pages written, changed and removed."""
    base = Path(root) / FOLDER
    before = report(root, rendered)
    for page, text in rendered.items():
        target = base / page
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode("utf-8"))
    for page in before.get("stray", []):
        (base / page).unlink()
    _, folders = _files(root)
    for folder in folders:
        if not any(folder.iterdir()):
            folder.rmdir()
    return {**report(root, rendered), "written": len(rendered),
            "changed": len(before.get("drifted", [])) + len(before.get("missing", [])), "removed": len(before.get("stray", []))}
