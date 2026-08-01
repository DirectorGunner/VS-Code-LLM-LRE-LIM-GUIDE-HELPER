"""Every repository-relative path written in tracked prose must name a file that exists.

Two renames landed seven silent stale references between them and nothing caught either.
``docs/EMBEDDING-BENCHMARK.md`` became ``docs/EMBEDDING_BENCHMARK.md``, leaving dead pointers in
``README.md``, ``setup/PYTORCH.md``, ``setup/OLLAMA.md`` and
``kaizen_components/backends/sentence_transformers_backend.py``; ``prompt-builder-scripts/`` moved to
``docs/legacy_scripts/``, leaving ``tests/test_aux.py`` -- a core-lane module -- opening a path that no longer
existed, so the lane failed with ``FileNotFoundError``. This is the check that would have been red.

WHAT IS COVERED. Three literal shapes, in every tracked ``.md`` and ``.py`` file:
  1. markdown link and image destinations, inline ``[text](docs/X.md)`` and reference definitions ``[l]: docs/X.md``;
  2. inline-code spans in markdown, ```docs/X.md```;
  3. path-shaped tokens in Python comments and docstrings, ``see docs/X.md``.

WHAT IS NOT COVERED, deliberately -- a reference outside these bounds is unchecked, not blessed:
  * a path a program builds at runtime from parts (``REPO_ROOT / "docs" / "X.md"``) is invisible to any
    text scan; that exact shape is what broke ``tests/test_aux.py`` and no literal check can see it;
  * Python string literals other than docstrings -- they are code (SQL, URLs, templates), not references;
  * fenced code blocks in markdown -- command examples carry placeholders by design;
  * a bare filename with no ``/`` (``skill_package_prompt_builder.py``) -- it names no directory, so there is
    nothing repository-relative to resolve;
  * a directory reference (``docs/legacy_scripts/``) whose first segment is not a live top-level entry -- see
    the prose anchor rule below;
  * a reference from a file git does not track, and a target whose only difference is letter case (existence is
    asked of the filesystem, which is case-insensitive on Windows).

TWO RULES DO THE NOISE CONTROL, and both are deliberately asymmetric.

A **link destination is a resolvable claim**, so it is checked wherever it points. A **prose mention is not**:
this repository writes ``accept/start/``, ``coordinator/lease/handoff/`` and ``code_vectors/integrity.py``
(package-relative) constantly, and none of those are repository-relative paths. A prose reference is therefore
checked only when it is *anchored* -- its first segment names a live top-level repository entry. The cost is
stated plainly: after a top-level directory is renamed, prose that still names the old directory is no longer
anchored and goes unchecked. Links to it are still checked, and that is the shape that carried five of the
seven stale references.

A reference is satisfied when it exists relative to the file that wrote it, or relative to the repository root.
Being lenient about which of the two is intentional: a rename kills both, so the drift this exists to catch is
still caught, while the "correct link, wrong base" argument is left to a renderer.

``ALLOWED_MISSING`` is the escape hatch and is deliberately small. Every entry is keyed by the exact
(source, reference) pair and carries its justification here in the source. It is asserted minimal in both
directions: an entry whose target starts existing fails, and so does an entry whose source stopped citing it.
"""

from __future__ import annotations

import ast
import io
import posixpath
import re
import shutil
import subprocess
import tempfile
import tokenize
import unittest
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import Iterable, NamedTuple, Sequence

from tests._harness import REPO_ROOT

# Suffixes that make a slash-separated token a claim about a repository FILE. Anything else -- a model id
# (``codefuse-ai/F2LLM-v2-1.7B``), a version, a prose alternation -- is not a path and is not checked.
FILE_SUFFIXES = frozenset({
    ".bat", ".cjs", ".cmd", ".css", ".html", ".ipynb", ".js", ".json", ".md", ".mjs", ".png", ".ps1",
    ".py", ".sh", ".svg", ".toml", ".ts", ".tsx", ".txt", ".vsix", ".wsb", ".yaml", ".yml",
})

# Targets under a root that is gitignored or generated: legitimately absent on a fresh clone, so their
# absence proves nothing. One line of justification each, as required of every exemption in this module.
IGNORED_ROOTS = (
    "AI/",            # agent working tree; `AI/.gitignore` ignores everything but three placeholder files
    ".claude/",       # local agent state; `.claude/skills/*` are directory junctions into the external store
    ".agents/",       # same store, second mirror; `.agents/skills/*` are junctions and are gitignored
    ".vscode/",       # local editor settings, gitignored
    "node_modules/",  # npm install output, gitignored
    "_workspace/",    # local VS Code bootstrap artifacts, gitignored
    "out/",           # build output, gitignored
    "dist/",          # build output, gitignored
    "build/",         # build output, gitignored
    "target/",        # Cargo build output, gitignored
)

# (source file, reference) -> why this target is allowed not to exist. Keep this list short: an entry is an
# admission that a written path points at nothing, and the minimality test below deletes entries that stop
# earning their place.
ALLOWED_MISSING: dict[tuple[str, str], str] = {
    ("docs/research/turso-vs-sqlite3.md", "kaizen_components/db_process_gate.py"):
        "dated inspection record (2026-07-27); the gate module was deleted by the turso->sqlite3 migration and "
        "rewriting the citation would falsify the finding it supports",
    # An entry for the minified setup guide's widget-spec argument was here until 2026-08-01. It never described
    # a real exception: that argument sits inside a fenced powershell block, which this contract already excludes
    # by design (see the fenced-example fixture below). It existed only because the minifier was flattening
    # fences, stripping the rails and re-exposing the argument as prose. With the minifier fixed the fence
    # survives regeneration, the extractor skips it, and the entry stopped earning its place -- which is exactly
    # what the minimality test detected.
    #
    # The two entries below are this module documenting itself. Its own docstrings quote example paths to explain
    # what the four extraction shapes look like, and it is a tracked Python file, so the contract scans its
    # illustrations as though they were real references. They are deliberately unresolvable: one is the
    # pre-rename filename this check was built to catch, the other is a placeholder.
    ("tests/doc_link_cases/link_contract.py", "docs/EMBEDDING-BENCHMARK.md"):
        "the stale pointer that motivated this contract, quoted verbatim in the module and test docstrings; "
        "resolving it would erase the example",
    ("tests/doc_link_cases/link_contract.py", "docs/X.md"):
        "placeholder in the extraction-shape documentation, not a path this repository is expected to have",
    ("tests/test_otel_rx.py", "kaizen_components/orchestration/otel_rx.py"):
        "retirement guard: the ABSENCE of that module is the contract the test asserts, so the reference is "
        "correct precisely while it is dead",
}

_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:")
_FENCE = re.compile(r"^[ \t]*```.*?^[ \t]*```", re.MULTILINE | re.DOTALL)
_LINK = re.compile(r"\]\(\s*<?([^)>\s]+)")
_REFERENCE_DEFINITION = re.compile(r"^[ \t]*\[[^\]]+\]:[ \t]*<?([^>\s]+)", re.MULTILINE)
_INLINE_CODE = re.compile(r"`+([^`\n]+)`+")
# ``path.py:34-67,206-208`` -- this repository's own file:line citation form (MOO-005).
_CITATION = re.compile(r":\d+(?:-\d+)?(?:,\d+(?:-\d+)?)*$")
# A token that could be a path: no sigils (``$HOME/x``, ``%CODEX_HOME%/x``), no placeholders (``<category>/x``).
_PATH_TOKEN = re.compile(r"^[A-Za-z0-9_./\-]+$")
_TRIM = "'\"`*,;:!?()[]{}<>"


class Reference(NamedTuple):
    """One repository-relative path reference found in prose, and whether its target exists."""

    source: str
    reference: str
    shape: str
    target: str
    live: bool


class ScanResult(NamedTuple):
    """Every reference the scan checked, and the subset whose target is missing."""

    references: tuple[Reference, ...]
    dead: tuple[Reference, ...]

    def dead_pairs(self) -> set[tuple[str, str]]:
        return {(item.source, item.reference) for item in self.dead}


def repository_paths(root: Path) -> list[str]:
    """Every path git tracks under ``root``, repository-relative with forward slashes.

    Tracked content is the definition of "repository text" used here: it excludes ``node_modules``, the
    ``AI/`` working tree and any scratch file a concurrent agent left behind, none of which ship.
    """

    proc = subprocess.run(
        ["git", "ls-files", "-z"], cwd=str(root), capture_output=True, text=True,
        encoding="utf-8", timeout=120, check=True,
    )
    return [entry for entry in proc.stdout.split("\0") if entry]


def _candidate(token: str, *, anchored: bool, top_level: frozenset[str]) -> str | None:
    """Return ``token`` as a repository-relative path reference, or None if it is not one.

    ``anchored`` marks a prose mention, which must start at a live top-level entry to be treated as a path.
    """

    token = token.strip().strip(_TRIM)
    token = token.split("#", 1)[0].split("?", 1)[0]
    token = _CITATION.sub("", token).rstrip(".,;")
    if not token or "/" not in token:
        return None
    if _SCHEME.match(token) or token.startswith("/"):
        return None  # URL, ``mailto:``, drive letter, or an absolute path: not repository-relative
    if not _PATH_TOKEN.match(token):
        return None
    segments = [segment for segment in token.split("/") if segment not in ("", ".")]
    if not segments:
        return None
    if any(PurePosixPath(segment).suffix.lower() in FILE_SUFFIXES for segment in segments[:-1]):
        return None  # ``CLAUDE.md/AGENTS.md``: an interior file name means prose alternation, not a path
    if anchored and segments[0] not in top_level:
        return None
    if token.endswith("/"):
        # A directory reference has no suffix to key on, so ``accept/start/`` and ``docs/legacy_scripts/``
        # are only told apart by the anchor. Require it for links too.
        return token if segments[0] in top_level else None
    return token if PurePosixPath(token).suffix.lower() in FILE_SUFFIXES else None


def _resolve(root: Path, source: str, reference: str) -> tuple[bool, str]:
    """Return (satisfied, repository-relative target) for ``reference`` as written in ``source``."""

    relative = reference.rstrip("/")
    source_directory = posixpath.dirname(source)
    for base in (source_directory, ""):
        normalized = posixpath.normpath(posixpath.join(base, relative))
        if normalized.startswith("..") or normalized.startswith("/"):
            continue  # escapes the repository: not a repository-relative reference, so not this test's business
        if (root / normalized).exists() or normalized.startswith(IGNORED_ROOTS):
            return True, normalized
    normalized = posixpath.normpath(posixpath.join(source_directory, relative))
    if normalized.startswith("..") or normalized.startswith("/"):
        return True, normalized
    return False, normalized


def _markdown_tokens(text: str) -> Iterable[tuple[str, str, bool]]:
    """Yield (shape, token, anchored) for link destinations and inline-code spans, fences removed."""

    text = _FENCE.sub("\n", text)
    for match in _LINK.finditer(text):
        yield "link", match.group(1), False
    for match in _REFERENCE_DEFINITION.finditer(text):
        yield "reference-definition", match.group(1), False
    for match in _INLINE_CODE.finditer(text):
        for token in match.group(1).split():
            yield "inline-code", token, True


def _python_tokens(text: str) -> Iterable[tuple[str, str, bool]]:
    """Yield (shape, token, anchored) for docstrings and comments only -- other literals are code."""

    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        tree = None
    if tree is not None:
        for node in ast.walk(tree):
            if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            docstring = ast.get_docstring(node, clean=False)
            if docstring:
                for token in docstring.split():
                    yield "docstring", token, True
    try:
        for item in tokenize.generate_tokens(io.StringIO(text).readline):
            if item.type == tokenize.COMMENT:
                for token in item.string.split():
                    yield "comment", token, True
    except (tokenize.TokenError, IndentationError, SyntaxError, ValueError):
        pass  # an unparsable file is a different test's failure; its docstrings were still read above


def scan(root: Path, paths: Sequence[str]) -> ScanResult:
    """Check every repository-relative reference written in the ``.md`` and ``.py`` files among ``paths``."""

    top_level = frozenset(path.split("/", 1)[0] for path in paths)
    references: list[Reference] = []
    for relative in paths:
        if not relative.endswith((".md", ".py")):
            continue
        source = root / relative
        if not source.is_file():
            continue  # tracked but absent from the working tree: nothing to read
        text = source.read_text(encoding="utf-8", errors="replace")
        tokens = _markdown_tokens(text) if relative.endswith(".md") else _python_tokens(text)
        for shape, token, anchored in tokens:
            reference = _candidate(token, anchored=anchored, top_level=top_level)
            if reference is None:
                continue
            live, target = _resolve(root, relative, reference)
            references.append(Reference(relative, reference, shape, target, live))
    return ScanResult(tuple(references), tuple(item for item in references if not item.live))


def _write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _fixture_tree(root: Path) -> list[str]:
    """Plant a tree with one dead reference per shape plus every kind of legitimate non-path. Returns paths."""

    _write(root, "docs/REAL.md", "# real\n")
    _write(root, "CLAUDE.md", "# instructions\n")
    _write(root, "AI/.gitignore", "*\n")
    _write(root, "README.md", "\n".join([
        "[benchmark](docs/GONE.md)",                        # dead: inline link destination
        "[real](docs/REAL.md)",                             # live
        "[moved](former-tree/moved.py)",                    # dead: link to an unanchored target, still checked
        "[label][bench]",
        "[bench]: docs/ALSO_GONE.md",                       # dead: reference definition
        "prose `docs/GONE.md` prose",                       # dead: inline code
        "prose `docs/REAL.md` prose",                       # live
        "prose `former-tree/moved.py` prose",               # not checked: prose, and not anchored
        "[external](https://example.com/docs/GONE.md)",     # not checked: URL destination
        "prose `https://example.com/docs/GONE.md` prose",   # not checked: URL in inline code
        "prose `$HOME/docs/GONE.md` prose",                 # not checked: environment placeholder
        "prose `docs/<category>/GONE.md` prose",            # not checked: template placeholder
        "prose `accept/start/` prose",                      # not checked: prose alternation, unanchored
        "prose `CLAUDE.md/AGENTS.md` prose",                # not checked: interior file name is alternation
        "prose `AI/work/absent.md` prose",                  # not checked: gitignored working tree
        "```sh",
        "python kaizen.py E1 --path docs/GONE.md",          # not checked: fenced example
        "```",
    ]) + "\n")
    _write(root, "pkg/mod.py", "\n".join([
        '"""Module that names docs/GONE.md in prose."""',   # dead: docstring
        "",
        "# see docs/GONE.md for the numbers",               # dead: comment
        'PATH = "docs/GONE.md"',                            # not checked: a string literal is code
        "",
        "",
        "def helper():",
        '    """Live: docs/REAL.md."""',
        "    return None",
    ]) + "\n")
    return ["AI/.gitignore", "CLAUDE.md", "README.md", "docs/REAL.md", "pkg/mod.py"]


class DocLinkContractPart:
    """Cases proving the repository has no dead path references, and that the check can see one."""

    def test_planted_dead_references_are_reported_once_per_shape(self):
        """The detector fires on a fixture tree -- proof the green repository result is not vacuous."""

        with tempfile.TemporaryDirectory(prefix="doc-link-fixture-") as temp:
            root = Path(temp)
            paths = _fixture_tree(root)
            result = scan(root, paths)

        found = {(item.source, item.reference, item.shape) for item in result.dead}
        self.assertEqual(found, {
            ("README.md", "docs/GONE.md", "link"),
            ("README.md", "former-tree/moved.py", "link"),
            ("README.md", "docs/ALSO_GONE.md", "reference-definition"),
            ("README.md", "docs/GONE.md", "inline-code"),
            ("pkg/mod.py", "docs/GONE.md", "docstring"),
            ("pkg/mod.py", "docs/GONE.md", "comment"),
        }, sorted(found))
        live = {(item.source, item.reference) for item in result.references if item.live}
        self.assertIn(("README.md", "docs/REAL.md"), live)
        self.assertIn(("pkg/mod.py", "docs/REAL.md"), live)

    @unittest.skipUnless(shutil.which("git"), "git is required to enumerate tracked repository text")
    def test_every_repository_path_reference_names_a_file_that_exists(self):
        """The contract itself: no tracked prose points at a path this repository does not have."""

        root = Path(REPO_ROOT)
        result = scan(root, repository_paths(root))
        shapes = Counter(item.shape for item in result.references)
        # Non-vacuity floors, well under the counts observed at 104b50c2 (link 75, inline-code 186,
        # docstring 142, comment 15): a shape that stops extracting must fail rather than pass empty.
        self.assertGreaterEqual(shapes["link"], 30, shapes)
        self.assertGreaterEqual(shapes["inline-code"], 80, shapes)
        self.assertGreaterEqual(shapes["docstring"], 60, shapes)
        self.assertGreaterEqual(shapes["comment"], 5, shapes)

        unexplained = [item for item in result.dead if (item.source, item.reference) not in ALLOWED_MISSING]
        report = "\n".join(
            f"  {item.source} -> {item.reference} [{item.shape}] (looked for {item.target})"
            for item in sorted(unexplained)
        )
        self.assertEqual(unexplained, [], f"dead repository path references:\n{report}")

    @unittest.skipUnless(shutil.which("git"), "git is required to enumerate tracked repository text")
    def test_the_rename_that_motivated_this_check_is_covered(self):
        """The four files that carried stale ``docs/EMBEDDING-BENCHMARK.md`` pointers are in scope today."""

        root = Path(REPO_ROOT)
        result = scan(root, repository_paths(root))
        benchmark = {item.source for item in result.references
                     if item.reference.endswith("docs/EMBEDDING_BENCHMARK.md")}
        for source in ("README.md", "setup/PYTORCH.md", "setup/OLLAMA.md",
                       "kaizen_components/backends/sentence_transformers_backend.py"):
            self.assertIn(source, benchmark, sorted(benchmark))

    @unittest.skipUnless(shutil.which("git"), "git is required to enumerate tracked repository text")
    def test_the_allowlist_stays_minimal(self):
        """An exemption survives only while its target is still missing and its source still cites it."""

        root = Path(REPO_ROOT)
        result = scan(root, repository_paths(root))
        dead = result.dead_pairs()
        cited = {(item.source, item.reference) for item in result.references}
        stale = []
        for pair, justification in ALLOWED_MISSING.items():
            self.assertTrue(justification.strip(), f"allowlist entry without a justification: {pair}")
            if pair in dead:
                continue
            reason = "its target now exists" if pair in cited else f"{pair[0]} no longer cites it"
            stale.append(f"  {pair[0]} -> {pair[1]}: {reason}")
        self.assertEqual(stale, [], "remove these allowlist entries:\n" + "\n".join(stale))
