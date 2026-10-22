"""The project context every graph verb shares: the repository a verb acts on, chosen by an explicit --repository, else
the active root the harness names, and the stable identities and harness-owned storage of that folder. Any existing
folder under the declared roots is admitted. Checkout identity is its resolved path as the platform compares paths;
new project identity is path-based, while an existing registered project ID is retained by explicit version handling.
Git lineage and availability are observations separate from the persistent identity and do not determine admission.
A root must lie under a declared root: DEVROOT, or the tool root when DEVROOT is undeclared; a declared model root
serves model use only and holds no checkout, and a relative path is taken from the tool root. A checkout's location is
tool-root-relative POSIX on the tool root's volume and $<variable>/<path> under the declared root that holds it on
another volume, and a suggested command carries it as one quoted shell word. Every checkout's store, page and staging
lie in the selected project's data root, the Kaizen folder of the project the command runs in, a --repository checkout
included: the store at db/graph/knowledge.db for that project's own folder and at db/graph/<checkout id>/knowledge.db
for any other, so each graph a project keeps has a store of its own. Those harness-owned paths stay tool-root-relative
POSIX, and an operating system error a denial carries names its files the same way."""
import hashlib
import os
import re
from pathlib import Path

from ...denials import KaizenDenied
from kaizen_components.denial_display import attach_denial
from kaizen_components.message_display import Capture, Message, capture, clip, text
from ...paths import DATA_ROOT, ENGINE_ROOT, SOURCE_ROOT, TOOL_ROOT, named_join, shown_path, stored_path
from . import history

STORE_NAME = "knowledge.db"
PAGE_NAME = "knowledge_graph.html"
CHOOSER_NAME = "index.html"
SETTING_PREFIX = "knowledge_graph.checkout."
SELECTIONS = ("explicit", "active project", "kaizen", "tool root")
ID_DIGITS = 16
ERROR_TEXT = 300
PLAIN = re.compile(r"[A-Za-z0-9./_-]+")
ESCAPED = str.maketrans({character: "\\" + character for character in "$`\"\\"})


def denial(code, fields, exit_code=2):
    """Keep wire fields canonical while retaining explicit graph-owned human recipes."""
    owned = {name: value for name, value in fields.items()
             if name in {"reason", "required_action"} and isinstance(value, (Message, Capture))}
    canonical = {name: value.canonical if name in owned else value for name, value in fields.items()}
    return attach_denial(KaizenDenied(code, canonical, exit_code=exit_code), **owned)


def invalid(reason, path, required_action):
    return denial("DENIED_GRAPH_PROJECT_INVALID", {"reason": reason, "path": path, "required_action": required_action}, exit_code=2)


def unsupported(reason, path, required_action, **fields):
    return denial("DENIED_GRAPH_PROJECT_UNSUPPORTED", {"reason": reason, "path": path, **fields, "required_action": required_action}, exit_code=2)


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:ID_DIGITS]


def normalized(path):
    """The spelling two names of one directory share: resolved, then cased and separated as the platform compares paths."""
    return os.path.normcase(str(Path(path).resolve()))


def shown(path):
    """A path as answers and denials show it, the form paths.shown_path writes."""
    return shown_path(Path(path))


def error_capture(error):
    """Preserve the bounded canonical error and only explicitly owned nested wording."""
    if not isinstance(error, OSError) or error.filename is None:
        kind, reason = type(error).__name__, capture(error)
        if reason.message is not None:
            return capture(clip(text('runtime.manage.graph.error.prefix', kind=kind, reason=reason), ERROR_TEXT))
        return Capture(f"{kind}: {reason.canonical}"[:ERROR_TEXT])
    winerror = getattr(error, "winerror", None)
    code = f"[WinError {winerror}] " if winerror else f"[Errno {error.errno}] " if error.errno is not None else ""
    names = [shown(name) if isinstance(name, (str, os.PathLike)) else str(name) for name in (error.filename, error.filename2) if name is not None]
    return Capture(f"{type(error).__name__}: {code}{error.strerror}: {' -> '.join(names)}"[:ERROR_TEXT])


def error_text(error):
    """Return the original canonical path-normalized, bounded exception diagnostic."""
    return error_capture(error).canonical


def rooted(path):
    """A repository path as a verb names it, taken from the tool root when relative, so a suggested command names the
    same checkout from any working directory."""
    return named_join(str(path))[1]


def declared_roots():
    """The roots a checkout may lie under, named by the variable that declares it: DEVROOT, read on every call, with the
    tool root standing in when it is undeclared. A declared model root is not among them, because it serves model use
    only."""
    devroot = os.environ.get("DEVROOT", "").strip()
    return [("DEVROOT", Path(devroot).expanduser().resolve()) if devroot else ("KAIZEN", TOOL_ROOT)]


def placement(root):
    """Where a resolved checkout root lies, from the form paths.stored_path writes: no variable and the POSIX path below
    the tool root, else the variable of the folder that holds it and the POSIX path below that folder, "." for the
    folder itself; a root that no declared root holds is refused, naming the declared roots by variable."""
    roots = declared_roots()
    if not any(root == path or path in root.parents for _variable, path in roots):
        raise unsupported(text('runtime.manage.graph.project.outside'), shown(root), text('runtime.manage.graph.project.roots'),
                          roots=[variable for variable, _ in roots])
    form = stored_path(root)
    if not form.startswith("$"):
        return None, form
    variable, _separator, relative = form[1:].partition("/")
    return variable, relative or "."


def location(root):
    """A resolved checkout root as answers show it, the form paths.stored_path writes: the POSIX path below the tool
    root, else $<variable>/<path> under the folder that holds it, or the variable alone for that folder itself."""
    variable, relative = placement(root)
    if variable is None:
        return relative
    return f"${variable}" if relative == "." else f"${variable}/{relative}"


def named(path):
    """A directory as a denial names it: its location when a declared root holds it, else as shown."""
    try:
        return location(Path(path).resolve())
    except KaizenDenied:
        return shown(path)


def command_word(root):
    """A resolved checkout root as one POSIX shell word naming it again from any working directory: its location bare
    when that holds only letters, digits and ./_-, else in double quotes with $, backquote, double quote and backslash
    escaped, except the $<variable> a location on another volume starts with, which is left for the shell to expand."""
    variable, relative = placement(root)
    if variable is None:
        return relative if PLAIN.fullmatch(relative) else f'"{relative.translate(ESCAPED)}"'
    rest = "" if relative == "." else f"/{relative}"
    return f'"${variable}{rest.translate(ESCAPED)}"'


def identify(root):
    """Identify an existing selected folder independently of optional Git history."""
    root = rooted(root)
    if not root.is_dir():
        raise invalid(text('runtime.manage.graph.project.missing'), shown(root), text('runtime.manage.graph.project.directory'))
    where = location(root.resolve())
    checkout_id = digest(normalized(root))
    optional = history.probe(root)
    return {"name": root.resolve().name, "root": where, "checkout_id": checkout_id,
            "project_id": digest("folder\n" + normalized(root)), "identity_version": 2, "project_id_origin": "folder",
            "worktree": optional["worktree"] or "folder",
            "kaizen": normalized(root) == normalized(ENGINE_ROOT)}


def retain_identity(current, previous):
    """Keep an existing project's identity after verifying its path-based checkout ownership.

    Old registrations remain untouched on reads. A subsequent build writes the version and retained origin alongside
    the same project ID, making migration explicit without moving the store or erasing prior identity evidence.
    """
    if not previous or any(previous.get(key) != current.get(key) for key in ("checkout_id", "root")):
        return current
    retained = {**current, "project_id": previous["project_id"], "project_id_origin": previous.get("project_id_origin", "git_roots")}
    if "retained_identity_version" in previous or previous.get("identity_version", 1) < 2:
        retained["retained_identity_version"] = previous.get("retained_identity_version", previous.get("identity_version", 1))
    return retained

class Project:
    """One selected checkout: its resolved root, how it was selected, its identity and the harness-owned paths of its graph."""

    def __init__(self, root, selection, identity):
        self.root = Path(root).resolve()
        self.selection = selection
        self.identity = identity
        self.checkout_id = identity["checkout_id"]
        own = normalized(self.root) == normalized(SOURCE_ROOT)
        stores = DATA_ROOT / "db" / "graph"
        self.store_path = stores / STORE_NAME if own else stores / self.checkout_id / STORE_NAME
        self.ui_root = DATA_ROOT / "graph" / "knowledge"
        self.page_path = self.ui_root / self.checkout_id / PAGE_NAME
        self.chooser_path = self.ui_root / CHOOSER_NAME
        self.staging = DATA_ROOT / "runtime" / "graph" / "knowledge" / self.checkout_id
        self.setting = SETTING_PREFIX + self.checkout_id

    def facts(self):
        return {**self.identity, "selection": self.selection}

    def repository_flag(self):
        """The --repository argument that names this checkout again from any working directory, its value one POSIX shell
        word, empty for the default selection."""
        return "" if self.selection in SELECTIONS[2:] else f" --repository {command_word(self.root)}"


def select(explicit, active):
    """The project a verb acts on: the explicit path, taken from the tool root when relative, when one was given, else
    the active root the harness names, labelled by how it was chosen: the selected project's code folder is the active
    project when the command runs in a project, the engine's own repository is Kaizen, and any other tool root is named
    as such. Every graph is kept in the selected project's data root, whichever checkout it reads."""
    if explicit is not None:
        if not isinstance(explicit, str) or not explicit.strip():
            raise invalid(text('runtime.manage.graph.project.empty'), "", text('runtime.manage.graph.project.repository', flag=capture(text('flag.repository'))))
        path = rooted(explicit)
        return Project(path, SELECTIONS[0], identify(path))
    if SOURCE_ROOT != TOOL_ROOT and normalized(active) == normalized(SOURCE_ROOT):
        selection = SELECTIONS[1]
    elif normalized(active) == normalized(ENGINE_ROOT):
        selection = SELECTIONS[2]
    else:
        selection = SELECTIONS[3]
    return Project(active, selection, identify(Path(active)))
