"""Shared support for the knowledge graph tests: a scratch git repository with designed Python, markdown, JavaScript
and configuration subjects across two commits and a modified working tree, two commits whose node labels and kinds
change, the settings the builds and reads take, one
build into scratch store, page and staging paths, an empty in-memory control database for the service tests, the
declared roots and the simulated other volume the repository path tests take, and the node and Playwright lookups the
browser and view checks need.
The modules run through tests/run_tests.py, which confines every scratch directory to the run root."""
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from kaizen_components.graph.knowledge import build, page, store

SUPPORT = Path(__file__).resolve().parent
SETTINGS = {"history_commits": 3, "walk_depth": 2, "walk_depth_limit": 4, "hub_degree": 3, "skip_hubs": False, "rows": 50, "rows_limit": 200}
ESCAPES = ("<!--", "<script", "</script>", "<!--TITLE-->", "<!--LOGO-->", "/*DATA*/", "/*SCRIPT*/")
HELPER_ONE = "First helper text."
HELPER_TWO = "Second helper text."
CORE = '''"""Core helpers."""


def helper():
    """{doc}"""
    return 1


def alpha():
    return helper()


def beta():
    return helper()


def gamma():
    return helper()


def delta():
    return helper()
'''
USE = '''"""Uses the core helpers."""
import os

from pkg.core import helper


def a():
    return 1


def b():
    return 2


f = a
f = b


def run():
    """Adds a rebound call to a helper call."""
    return f() + helper()


def outside():
    return os.path.join("a", "b")
'''
ESCAPES_MODULE = '''"""Docstring holding <!-- and <script and </script> markers."""


def marked():
    """Holds </script> and <!--LOGO--> too."""
    return 1
'''
GUIDE = "# Guide\nSee pkg/core.py for the helpers.\n[use](../pkg/use.py)\n```\n# a comment inside fenced code, not a heading\n```\n"
# A fenced block spelling an open call over two cited paths under a hash line: two textual citations marked as fenced,
# no section and no operation; the prose line after it cites a third path plainly.
FENCED = "# Fenced\n```python\n# Not a heading\nopen('pkg/core.py', 'w').write(read('config.toml'))\n```\nProse cites tool.js.\n"
NOTES = "# Escapes\nText with " + " and ".join(ESCAPES) + " inside.\n"
FIRST = {
    ".gitignore": "ignored.py\n",
    "pkg/__init__.py": "",
    "pkg/core.py": CORE.format(doc=HELPER_ONE),
    "pkg/use.py": USE,
    "pkg/escapes.py": ESCAPES_MODULE,
    "docs/guide.md": GUIDE,
    "docs/fenced.md": FENCED,
    "notes.md": NOTES,
    "tool.js": "function main() {\n  return 1;\n}\n",
    "config.toml": "[section]\nkey = 1\n",
    "tests/test_core.py": "from pkg.core import helper\n\n\ndef test_helper():\n    assert helper() == 1\n",
}
SECOND = {"pkg/core.py": CORE.format(doc=HELPER_TWO), "pkg/extra.py": "def extra():\n    return 1\n", "pkg/legacy.py": "def gamma():\n    return 2\n"}
WORKTREE = {"docs/guide.md": GUIDE + "Also see tool.js.\n", "scratch.py": "def scratch():\n    return 1\n\n\ndef alpha():\n    return 2\n",
            "ignored.py": "def ignored():\n    return 1\n"}
# pkg/legacy.py is committed second and deleted in the working tree, so it and its gamma, a namesake of pkg/core.py::gamma,
# are alive at revision 2 only; scratch.py::alpha is a namesake of pkg/core.py::alpha alive at the newest revision.
WORKTREE_REMOVED = ("pkg/legacy.py",)
# The working tree's subjects: the eleven tracked files of a known language present in the tree (.gitignore has none and
# pkg/legacy.py is deleted) plus the untracked scratch.py; ignored.py is ignored and never a subject.
SUBJECTS = 12
# Two commits over which one node's label, another's kind and the ranking of two headings change: guide.md's first heading
# reads OldHeading then NewHeading, m.py::item is a function then a class, and notes.md's first heading grows from Topic
# to Topic overview while its second stays Topic notes, so the shorter of the two labels swaps between the commits.
HISTORY = ({"guide.md": "# OldHeading\n\nGuide text.\n", "m.py": "def item(): pass\n", "notes.md": "# Topic\n\n# Topic notes\n"},
           {"guide.md": "# NewHeading\n\nGuide text.\n", "m.py": "class item: pass\n", "notes.md": "# Topic overview\n\n# Topic notes\n"})
# A TypeScript project the compiler bridge extracts when node and the harness's tracked compiler are present; without them
# the two files fall back to the line patterns, which find the two exported functions.
TYPESCRIPT_PROJECT = {
    "extension/tsconfig.json": '{"compilerOptions": {"strict": true}}\n',
    "extension/src/util.ts": "export function helper(name: string): string {\n  return name;\n}\n",
    "extension/src/main.ts": 'import { helper } from "./util";\n\nexport function greet(name: string): string {\n  return helper(name);\n}\n',
}
# A TypeScript layout outside the extension's: a root-level project whose src/ calls into a nested package with its own
# tsconfig.json, a file of the package only the root configuration matches, so the root owns it, and a configuration under
# another name, which discovery reports without reading. PACKAGES_COMPILER, written after the commit, is an ignored
# node_modules holding a compiler of the project's own that throws if anything runs it.
PACKAGES_OPTIONS = '"compilerOptions": {"strict": true, "target": "ES2022", "module": "commonjs", "types": [], "skipLibCheck": true}'
PACKAGES_PROJECT = {
    ".gitignore": "node_modules/\n",
    "tsconfig.json": "{" + PACKAGES_OPTIONS + "}\n",
    "tsconfig.build.json": '{"extends": "./tsconfig.json", "include": ["src"]}\n',
    "src/util.ts": "export function helper(name: string): string {\n  return name;\n}\n",
    "src/app.ts": ('import { helper } from "./util";\nimport { shout } from "../packages/lib/src/index";\n\n'
                   "export function run(name: string): string {\n  return shout(helper(name));\n}\n"),
    "packages/lib/tsconfig.json": "{" + PACKAGES_OPTIONS + ', "include": ["src"]}\n',
    "packages/lib/src/index.ts": "export function shout(text: string): string {\n  return text.toUpperCase();\n}\n",
    "packages/lib/test/extra.ts": 'import { shout } from "../src/index";\n\nexport function check(): string {\n  return shout("a");\n}\n',
}
PACKAGES_COMPILER = {
    "node_modules/typescript/package.json": '{"name": "typescript", "version": "0.0.0", "main": "./lib/typescript.js"}\n',
    "node_modules/typescript/lib/typescript.js": 'throw new Error("the analyzed project\'s own compiler ran");\n',
}
DATA_OPEN = '<script id="graph-data" type="application/json">'


def git_executable():
    return shutil.which("git")


def inside_work_tree(path):
    """Whether git sees the path inside some work tree, which decides what a plain directory there is reported as."""
    completed = subprocess.run([git_executable(), "-C", str(path), "rev-parse", "--is-inside-work-tree"], capture_output=True)
    return completed.returncode == 0 and completed.stdout.strip() == b"true"


class Repository:
    """A scratch git repository whose commits and working tree are written from the designed sources, in its own
    temporary directory or at the directory a test names, with git's default object format or the one a test names."""

    def __init__(self, prefix="knowledge-graph-", at=None, object_format=None):
        self.temporary = None if at is not None else tempfile.TemporaryDirectory(prefix=prefix)
        self.root = Path(at if at is not None else self.temporary.name).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.environment = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_AUTHOR_NAME="Kaizen tests",
                                GIT_AUTHOR_EMAIL="tests@example.invalid", GIT_COMMITTER_NAME="Kaizen tests", GIT_COMMITTER_EMAIL="tests@example.invalid")
        for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES"):
            self.environment.pop(key, None)
        self.shorts = []
        self.git("init", "--quiet", "--initial-branch=main", *([f"--object-format={object_format}"] if object_format else []))
        self.git("config", "core.autocrlf", "false")
        self.git("config", "commit.gpgsign", "false")

    def close(self):
        if self.temporary is not None:
            self.temporary.cleanup()

    def git(self, *args, when=None):
        """One git command in the repository; ``when``, an ISO time, is the author and committer time of a commit the
        command makes, set only in that command's environment."""
        environment = self.environment if when is None else dict(self.environment, GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
        completed = subprocess.run([git_executable(), "-C", str(self.root), *args], capture_output=True, env=environment)
        if completed.returncode != 0:
            raise RuntimeError(f"git {' '.join(args)} failed: {completed.stderr.decode('utf-8', 'replace')}")
        return completed.stdout.decode("utf-8", "replace")

    def write(self, files):
        for relative, text in files.items():
            target = self.root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8", newline="\n")

    def remove(self, paths):
        for relative in paths:
            (self.root / relative).unlink()

    def commit(self, files, message, when=None):
        self.write(files)
        self.git("add", "--all")
        self.git("commit", "--quiet", "-m", message, when=when)
        short = self.git("rev-parse", "--short", "HEAD").strip()
        self.shorts.append(short)
        return short

    def commit_tree(self, tree_of, parents, message, when=None):
        """The short sha of a new commit holding the tree of ``tree_of`` with the given parents, made without touching
        the index, the working tree or any branch."""
        sha = self.git("commit-tree", f"{tree_of}^{{tree}}", *[part for parent in parents for part in ("-p", parent)], "-m", message, when=when).strip()
        return self.git("rev-parse", "--short", sha).strip()

    def head(self):
        return self.git("rev-parse", "HEAD").strip()


def sample_repository():
    """Two commits of the designed sources, then the working tree's modification, untracked file, ignored file and deletion."""
    repository = Repository()
    repository.commit(FIRST, "first")
    repository.commit(SECOND, "second")
    repository.write(WORKTREE)
    repository.remove(WORKTREE_REMOVED)
    return repository


def scratch(test, prefix):
    temporary = tempfile.TemporaryDirectory(prefix=prefix)
    test.addCleanup(temporary.cleanup)
    return Path(temporary.name).resolve()


def declared_environment(**values):
    """This process's environment without DEVROOT or any DEVMODELS variable and with the given values set, for a test
    to patch os.environ with so the declared roots are the ones it names."""
    kept = {name: value for name, value in os.environ.items() if name != "DEVROOT" and not name.startswith("DEVMODELS")}
    return {**kept, **values}


def other_volume(held, tool_root):
    """A simulated other volume: an os.path.relpath that raises for the held directory and every path under it against
    the tool root, as it does for a path on another drive, and answers every other call as the real one does."""
    real, held_text, tool_text = os.path.relpath, os.path.normcase(str(held)), os.path.normcase(str(tool_root))

    def relpath(path, start=None):
        text = os.path.normcase(str(path))
        if start is not None and os.path.normcase(str(start)) == tool_text and (text == held_text or text.startswith(held_text + os.sep)):
            raise ValueError(f"path is on mount 'X:', start on mount '{Path(tool_root).drive}'")
        return real(path) if start is None else real(path, start)

    return relpath


def store_path(out):
    return Path(out) / "db" / "graph" / "knowledge.db"


def page_path(out):
    return Path(out) / "generation" / "knowledge_graph.html"


def staging_path(out):
    return Path(out) / "runtime" / "graph" / "knowledge"


def build_graph(repository, out, mode="rebuild", settings=SETTINGS, render=page.render_page, node="node"):
    """One build of the repository into the scratch layout under ``out``: the report and the captured registration."""
    captured = {}
    report = build.run(repository.root, mode, settings, store_path(out), page_path(out), staging_path(out),
                       register=lambda text: captured.update(json.loads(text)), render=render, node=node)
    return report, captured


def open_store(out):
    return store.open_readonly(store_path(out))


def embedded_payload(page_text):
    """The payload text between the data script's opening tag and the closing tag that follows it."""
    start = page_text.index(DATA_OPEN) + len(DATA_OPEN)
    return page_text[start:page_text.index("</script>", start)]


def node_executable():
    return shutil.which("node")


def playwright_modules():
    """The node_modules directory of the shared Playwright installation under DEVROOT, or None with the reason."""
    devroot = os.environ.get("DEVROOT")
    if not devroot:
        return None, "DEVROOT is not set, so the shared Playwright installation cannot be located"
    modules = Path(devroot) / "node" / "npm-global" / "node_modules"
    if not (modules / "playwright" / "package.json").is_file():
        return None, f"no playwright package under {modules}"
    return modules, None


def run_node(arguments, cwd, extra_env=None, timeout=600):
    environment = dict(os.environ)
    environment.update(extra_env or {})
    return subprocess.run([node_executable(), *arguments], cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env=environment, timeout=timeout)
