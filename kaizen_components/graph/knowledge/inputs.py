"""Read-only inputs of the knowledge graph builder: the languages, the inclusion rule and the count by extension of the
listed files it leaves out, retained commit blobs through Git, and current files through the configured filesystem
policy or a stored build's explicit policy. Revision fingerprints hash exact input bytes with SHA-256,
independently of Git's object format. Current-source freshness also covers the listed file manifest. Optional Git
status compares exact bytes with HEAD's blobs; unavailable Git observations are null rather than clean. A file that
moves while read is named, never hidden. Commit link entries are left unread. Filesystem policy reads regular files as
bytes even when Git's index labels them links; their text is never followed as a path.
No current-file path is opened when any component from the root is a symbolic link or a
Windows junction or other name-surrogate reparse point, or when its directory resolves outside the root, so nothing
outside the selected project becomes a subject because a path inside it points there. Every
git call goes through one wrapper that keeps the repository's, the user's and the inherited configuration from running
a program and ends the call at a time limit; no filter, hook or other configured program runs over the files."""
import hashlib
import os
import posixpath
import stat
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from kaizen_components.language_text import word
from ...paths import shown_error

LANG_BY_EXT = {".py": "python", ".ts": "typescript", ".tsx": "typescript", ".js": "javascript", ".mjs": "javascript",
               ".cjs": "javascript", ".ps1": "powershell", ".psm1": "powershell", ".psd1": "powershell",
               ".sh": "shell", ".bash": "shell", ".cmd": "shell", ".bat": "shell", ".md": "markdown",
               ".toml": "config", ".json": "config", ".yml": "config", ".yaml": "config", ".html": "web",
               ".css": "web", ".sql": "sql", ".txt": "text"}
MAX_FILE_BYTES = 2_000_000
ROOT_PACKAGE = "(root)"
GIT_ERROR_TEXT = 200
READ_MOVED = "its size or modification time moved while it was read"
LISTED_BEFORE = "listed before the read, not after it"
LISTED_AFTER = "listed after the read, not before it"
LINK_GAP = "link not followed"
OUTSIDE_GAP = "resolves outside the selected project"
LINK_MODE = "120000"
# The reparse-tag bit Windows sets on every name surrogate, a reparse point naming another place for the path to reach:
# symbolic links, directory junctions and volume mount points.
NAME_SURROGATE = 0x20000000
GIT_SECONDS = 300
# Options every git call carries, over any repository, user or inherited configuration: no pager, no optional index
# write, no filesystem-monitor hook and no signature verification, so no program the configuration names runs.
GIT_OPTIONS = ("--no-pager", "--no-optional-locks", "-c", "core.fsmonitor=false", "-c", "log.showSignature=false")
"""What the extractor reads per language: how definitions, relationships and text are found, and what it never sees."""
LANGUAGE_METHODS = {
    "python": {"method": "python-ast", "finds": "modules, classes, functions, calls resolved through imports and class bases, docstrings, identifier names",
               "misses": "calls through values of unknown type, dynamic dispatch beyond repository overrides, decorators' effects, attribute chains beyond module paths"},
    "typescript": {"method": "typescript-compiler", "finds": "functions, classes, methods, arrow constants, calls bound by the compiler's checker",
                   "misses": "calls the checker cannot bind, dynamic property access, declarations only in node_modules of the current tree, "
                             "declaration files and files no tsconfig.json owns, which the line patterns read"},
    "javascript": {"method": "regex", "finds": "top-level functions, classes, arrow constants",
                   "misses": "calls, inheritance, nested definitions, anything a line pattern does not match"},
    "powershell": {"method": "regex", "finds": "functions", "misses": "calls, everything else"},
    "shell": {"method": "regex", "finds": "functions", "misses": "calls, everything else"},
    "markdown": {"method": "markdown-scan", "finds": "sections by heading outside fenced code, section bodies",
                 "misses": "headings inside fenced code; a heading's identity is its ordinal"},
    "config": {"method": "none", "finds": "the file node only", "misses": "keys, values, references"},
    "web": {"method": "none", "finds": "the file node only", "misses": "everything inside"},
    "sql": {"method": "none", "finds": "the file node only", "misses": "everything inside"},
    "text": {"method": "none", "finds": "the file node only", "misses": "everything inside"},
}
# The coverage group a method's reading counts in: semantic extraction, pattern extraction or the file node only.
METHOD_COVERAGE = {"python-ast": "semantic", "typescript-compiler": "semantic", "regex": "pattern", "markdown-scan": "pattern", "none": "file_only"}


class GitUnavailable(Exception):
    """git could not answer, or the root is not a repository: the caller reports the gap instead of guessing."""


class GitProcessFailed(GitUnavailable):
    """git itself could not be started or did not finish within GIT_SECONDS, which no repository can answer for."""


def git_environment():
    """The process environment less every GIT_ variable, so no inherited repository, index, configuration, trace or
    helper setting reaches git, with the system configuration and a partial clone's lazy fetches turned off."""
    environment = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    environment.update(GIT_CONFIG_NOSYSTEM="1", GIT_NO_LAZY_FETCH="1")
    return environment


def git(args, root, input_bytes=None):
    """One git command at the root under GIT_OPTIONS and git_environment, ended at GIT_SECONDS; its stdout bytes."""
    command = f"git {' '.join(args[:2])}"
    try:
        completed = subprocess.run(["git", *GIT_OPTIONS, *args], cwd=str(root), input=input_bytes, capture_output=True, check=False, env=git_environment(),
                                   timeout=GIT_SECONDS)
    except subprocess.TimeoutExpired as error:
        raise GitProcessFailed(f"{command} did not finish within {GIT_SECONDS} seconds") from error
    except OSError as error:
        raise GitProcessFailed(f"{command} could not run: {shown_error(error)}") from error
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", "replace").strip()[:GIT_ERROR_TEXT]
        raise GitUnavailable(f"git {' '.join(args[:2])} failed with exit {completed.returncode}: {detail}")
    return completed.stdout


def language(path):
    return LANG_BY_EXT.get(posixpath.splitext(path)[1].lower())


def included(path):
    """Whether a listed subject is analyzed: every subject of a known language."""
    return language(path) is not None


def left_out(path, exclude):
    """Whether a path is an excluded path or lies beneath one."""
    return any(path == excluded or path.startswith(excluded + "/") for excluded in exclude)


def unsupported_counts(paths):
    """The listed files of no known language counted by extension, "no extension" for a name without one; the graph
    carries no node for them."""
    counts = {}
    for path in paths:
        if not included(path):
            extension = posixpath.splitext(path)[1].lower() or "no extension"
            counts[extension] = counts.get(extension, 0) + 1
    return dict(sorted(counts.items()))


def is_test(path):
    name = path.rsplit("/", 1)[-1]
    return path.split("/")[0] == "tests" or name.startswith("test_") or name.endswith("_test.py") or ".test." in name or ".spec." in name


def commit_count(root):
    return int(git(["rev-list", "--count", "HEAD"], root).decode().strip())


def commit_list(root, window):
    """The newest ``window`` commits of HEAD's history in ancestry order, oldest first, as (sha, short sha, committer
    time): git log --topo-order, so the window and its order follow the parents and never the committer times."""
    text = git(["log", "--topo-order", "--reverse", "-n", str(window), "--format=%H%x09%h%x09%cI"], root).decode()
    return [line.split("\t") for line in text.splitlines() if line.strip()]


def ancestry_order(root, shas):
    """The given commits in one ancestry order, oldest first: git rev-list --topo-order over them, read from standard
    input in sha order, so each follows its parents among them, a merge follows both of its parents, and the same
    commits in the same repository always take the same order."""
    wanted = set(shas)
    text = git(["rev-list", "--topo-order", "--reverse", "--stdin"], root, input_bytes="".join(sha + "\n" for sha in sorted(wanted)).encode()).decode()
    order = [sha for sha in text.split() if sha in wanted]
    if len(order) != len(wanted):
        raise GitUnavailable(f"git rev-list listed {len(order)} of the {len(wanted)} commits it was given")
    return order


def commit_entries(root, sha):
    """Every blob of a commit as (path, mode, blob sha), sorted by path; the mode keeps a link entry, 120000, apart from
    a file."""
    out = git(["ls-tree", "-r", "-z", sha], root).decode("utf-8", "surrogateescape")
    entries = []
    for record in out.split("\0"):
        if not record:
            continue
        meta, path = record.split("\t", 1)
        mode, kind, blob = meta.split()
        if kind == "blob":
            entries.append((path, mode, blob))
    return sorted(entries)


def read_blobs(root, sha, paths):
    request = "".join(f"{sha}:{path}\n" for path in paths).encode("utf-8", "surrogateescape")
    out = git(["cat-file", "--batch"], root, request)
    blobs, position = {}, 0
    for path in paths:
        newline = out.index(b"\n", position)
        header = out[position:newline].decode("utf-8", "replace").split()
        position = newline + 1
        if header[-1] == "missing":
            blobs[path] = None
            continue
        size = int(header[2])
        blobs[path] = out[position:position + size]
        position += size + 1
    return blobs


def is_link(details):
    """Whether lstat details are a link: a symbolic link, or on Windows any name-surrogate reparse point, a directory
    junction or a mount point among them."""
    if stat.S_ISLNK(details.st_mode):
        return True
    reparse = getattr(details, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    return bool(reparse and getattr(details, "st_reparse_tag", 0) & NAME_SURROGATE)


def worktree_listing(root, source_policy=None):
    """Current regular files and unread link entries under the configured or explicitly supplied filesystem policy."""
    from . import configuration
    from .folder_inputs import listing

    return listing(root, configuration.source_policy() if source_policy is None else source_policy)


class Boundary:
    """The link policy and the project boundary over one working tree: a path is opened only when no component from the
    root, the path itself included, is a link and its directory resolves inside the resolved root. Each directory's
    answer is kept for the paths under it."""

    def __init__(self, root):
        self.root = Path(root)
        self.resolved = self.root.resolve()
        self.directories: dict[str, str | None] = {"": None}

    def directory_gap(self, directory):
        if directory not in self.directories:
            gap = self.directory_gap(posixpath.dirname(directory))
            if gap is None:
                target = self.root / directory
                try:
                    gap = LINK_GAP if is_link(os.lstat(target)) else None
                except OSError:
                    gap = None
                if gap is None and not target.resolve().is_relative_to(self.resolved):
                    gap = OUTSIDE_GAP
            self.directories[directory] = gap
        return self.directories[directory]

    def gap(self, path):
        """Why a root-relative path is not opened, or None when it may be."""
        gap = self.directory_gap(posixpath.dirname(path))
        if gap is None:
            try:
                gap = LINK_GAP if is_link(os.lstat(self.root / path)) else None
            except OSError:
                gap = None
        return gap


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def object_format(root):
    """The hash the repository names its objects with: sha256 when it says so, else sha1."""
    return "sha256" if git(["rev-parse", "--show-object-format"], root).decode().strip() == "sha256" else "sha1"


def blob_id(data, algorithm):
    """The id git gives the bytes as a blob stored as they are: the object format's hash over the blob header and the
    bytes, with no filter, line-ending conversion or other configured transformation applied."""
    digest = hashlib.new(algorithm)
    digest.update(b"blob %d\0" % len(data))
    digest.update(data)
    return digest.hexdigest()


def input_identity(pairs):
    """One hash over sorted (path, blob id) pairs: the identity of a revision's analyzed inputs."""
    digest = hashlib.sha256()
    for path, blob in sorted(pairs):
        digest.update(path.encode("utf-8", "surrogateescape"))
        digest.update(b"\0")
        digest.update(blob.encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def collect(root, paths, boundary):
    """Each listed subject the boundary lets open read once, its lstat details taken before and after the read: the
    bytes read; the subjects that did not hold still, each with why: a size, time or file type that moved, or a read
    that failed; and the subjects left unread with their gaps."""
    blobs, changed, gaps = {}, [], {}
    for path in paths:
        gap = boundary.gap(path)
        if gap is not None:
            gaps[path] = gap
            continue
        target = root / path
        try:
            before = os.lstat(target)
            data = target.read_bytes()
            after = os.lstat(target)
        except OSError as error:
            changed.append({"path": path, "reason": word('runtime.graph.knowledge.answer.not_read', name=type(error).__name__, strerror=f": {error.strerror}" if error.strerror else "")})
            continue
        if not (before.st_size == after.st_size == len(data) and before.st_mtime_ns == after.st_mtime_ns and before.st_mode == after.st_mode):
            changed.append({"path": path, "reason": READ_MOVED})
        blobs[path] = data
    return blobs, changed, gaps


def listing_changes(before, after):
    """The paths one listing of the working tree holds and the other lacks, each with the listing that held it."""
    held = set(before)
    return [{"path": path, "reason": LISTED_BEFORE if path in held else LISTED_AFTER} for path in sorted(held ^ set(after))]


def status_rows(ids, listed, head):
    """The working tree's differences from HEAD's blobs, one row per path: A for a listed path HEAD lacks, D for a path
    HEAD holds that is not listed, M for a subject whose bytes are not HEAD's blob. A file of no known language counts
    by presence only, as its bytes are never read, and no line-ending conversion or filter applies before comparing."""
    listed = set(listed)
    rows = []
    for path in sorted(listed | set(head)):
        if path not in head:
            rows.append(f"A {path}")
        elif path not in listed:
            rows.append(f"D {path}")
        elif path in ids and ids[path] != head[path]:
            rows.append(f"M {path}")
    return rows


def head_sha(root):
    return git(["rev-parse", "HEAD"], root).decode().strip()


def now_stamp():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def commit_revision(root, sha, short, stamp, exclude=()):
    """A commit's read paths, their blobs, its identity with the count of its unsupported files, and its link entries
    of a known language, each left unread with the link gap; a path at or beneath an excluded path is no subject of the
    revision and no unsupported file."""
    listed = [entry for entry in commit_entries(root, sha) if not left_out(entry[0], exclude)]
    entries = [(path, blob) for path, mode, blob in listed if included(path) and mode != LINK_MODE]
    gaps = {path: LINK_GAP for path, mode, _ in listed if included(path) and mode == LINK_MODE}
    paths = [path for path, _ in entries]
    blobs = read_blobs(root, sha, paths)
    missing = [path for path, blob in blobs.items() if blob is None]
    if missing:
        raise GitUnavailable(f"git cat-file answered missing for {missing[:3]} of commit {short}")
    tree = git(["rev-parse", f"{sha}^{{tree}}"], root).decode().strip()
    identity = {"kind": "commit", "sha": sha, "short": short, "tree": tree, "time": stamp, "input_version": 2,
                "input_sha256": input_identity((path, sha256_hex(data)) for path, data in blobs.items()), "dirty": False,
                "unsupported": unsupported_counts(path for path, _, _ in listed)}
    return paths, blobs, identity, gaps


def worktree_snapshot(root, exclude=(), source_policy=None):
    """The working tree read once: its listed paths less the excluded ones, the bytes of its subjects, its identity,
    whose input hash covers exactly those bytes, and the subjects left unread with their gaps: an actual filesystem
    link and a path the boundary refuses. The listing is taken again after the read, and a subject that moved while
    read or could not be read, or a path in only one listing, makes the collection inconsistent, each path named with
    its reason."""
    from . import configuration
    from .folder_inputs import selected_paths

    source_policy = configuration.source_policy() if source_policy is None else source_policy
    listing = {path: mode for path, mode in worktree_listing(root, source_policy).items() if not left_out(path, exclude)}
    subjects = [path for path in listing if included(path)]
    gaps = {path: LINK_GAP for path in subjects if listing[path] == LINK_MODE}
    blobs, changed, refused = collect(root, [path for path in subjects if path not in gaps], Boundary(root))
    gaps.update(refused)
    changed += listing_changes(list(listing), [path for path in worktree_listing(root, source_policy) if not left_out(path, exclude)])
    from . import history

    ids = {path: sha256_hex(data) for path, data in blobs.items()}
    capability = history.probe(root)
    rows = None
    if capability["available"]:
        try:
            algorithm = object_format(root)
            git_ids = {path: blob_id(data, algorithm) for path, data in blobs.items()}
            head = {path: blob for path, _, blob in commit_entries(root, capability["head"]) if not left_out(path, exclude)}
            head = {path: head[path] for path in selected_paths(root, head, source_policy)}
            rows = status_rows(git_ids, listing, head)
        except GitUnavailable as error:
            capability = history.unavailable(error)
    manifest = [(path, ids.get(path, "unread:" + gaps.get(path, "unsupported"))) for path in listing]
    identity = {"kind": "worktree", "sha": None, "head": capability["head"], "time": now_stamp(), "input_sha256": input_identity(ids.items()),
                "input_version": 2, "source_sha256": input_identity(manifest), "source_policy": source_policy,
                "history": capability, "dirty": bool(rows) if rows is not None else None,
                "status_rows": len(rows) if rows is not None else None,
                "status_sha256": sha256_hex("\n".join(rows).encode("utf-8", "surrogateescape")) if rows is not None else None, "subjects": len(ids),
                "collection": {"consistent": not changed, "changed": changed}}
    return list(listing), blobs, identity, dict(sorted(gaps.items()))


def worktree_identity(root, exclude=(), source_policy=None):
    """The working tree's identity by the definition a build uses, recomputed with the build's exclusions so a read can
    say whether a stored build is fresh."""
    return worktree_snapshot(root, exclude, source_policy)[2]


def worktree_revision(root, exclude=(), source_policy=None):
    """The working tree's read subjects less the excluded ones, their bytes, its identity against HEAD with the count
    of its unsupported files, and its subjects left unread with their gaps."""
    listed, blobs, identity, gaps = worktree_snapshot(root, exclude, source_policy)
    return sorted(blobs), blobs, {**identity, "unsupported": unsupported_counts(listed)}, gaps
