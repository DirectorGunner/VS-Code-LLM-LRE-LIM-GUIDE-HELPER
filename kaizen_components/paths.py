"""Define $KAIZEN (the tool root), the selected project's code folder and Kaizen folder, the data-plane path anchors,
and the shared path-trust helpers."""

from __future__ import annotations

import importlib.util
import os
import re
from pathlib import Path, PurePath, PurePosixPath
from typing import Any, Mapping
from .language_text import flag, word
from kaizen_components.message_display import capture, exception

from .denials import KaizenDenied
from .model_roots import VARIABLE_PREFIX as MODEL_ROOT_PREFIX, optional_model_roots
from .project_selection import PROJECT, SELECTION


# Three roots exist and every path resolution declares which one it means.
#
# TOOL_ROOT is $KAIZEN, the current Kaizen installation and shared implementation: engine code,
# defining documents, package resources, and Kaizen's own db/, work/, runtime/, generation/ and user/
# folders at its top level. It is read from the KAIZEN variable when the project is selected
# (kaizen_components.project_selection), never by counting parent directories from a calling file.
_spec = importlib.util.find_spec("kaizen_components")
_PACKAGE_DIR = (
    Path(_spec.origin).resolve().parent
    if _spec is not None and _spec.origin
    else Path(__file__).resolve().parent
)
TOOL_ROOT = SELECTION.tool_root

# ENGINE_ROOT is where the package itself sits on disk. It is resolved, never declared: a KAIZEN naming
# another folder moves the data plane to a directory that may hold no engine code, so a caller that must
# reach the code reads this name and a caller that must reach records reads TOOL_ROOT. The working
# directory of a ``python -m kaizen_components...`` child is the case that decides it, because a
# child started in a data root imports the module it was launched to run only with this root on its
# import path (child_environment). With KAIZEN naming the package's own installation the two names
# resolve to the same path.
ENGINE_ROOT = _PACKAGE_DIR.parent

# SOURCE_ROOT is the selected project's code folder, $KAIZEN for Kaizen: the tree work acts on, the
# code an audit walks, the corpus a vector build indexes, the file a citation resolves against, the
# surfaces a skill host publishes into, and the repository whose commit a task record names. Records
# never live in it: they go to the data root, so a site that reaches for a record names a record
# anchor and a site that reaches for source names this.
SOURCE_ROOT = SELECTION.source_root

# DATA_ROOT is the selected project's data root: $KAIZEN when Kaizen works on itself, else the project's
# Kaizen folder in $DEVROOT/PROJECTS. Selection makes nothing at import, and the project check
# (kaizen_components.project_check) confirms the folder before a command runs. The record, work,
# generation, user, project runtime and transcript anchors below sit in it.
DATA_ROOT = SELECTION.data_root

# The KAIZEN and DEVROOT text selection read at import, and the folders it resolved: KAIZEN always, DEVROOT for a
# project alone, because Kaizen's selection reads KAIZEN alone.
_SELECTED_FROM = {name: (os.environ.get(name) or "").strip() for name in ("KAIZEN", "DEVROOT")}
_SELECTED = {"KAIZEN": TOOL_ROOT}
if SELECTION.kind == PROJECT:
    _SELECTED["DEVROOT"] = Path(_SELECTED_FROM["DEVROOT"]).expanduser().resolve()


def assert_selection_not_stale() -> None:
    """Refuse to act when the environment names a KAIZEN or DEVROOT folder this module did not select from.

    The selection is computed once at import, and every consumer binds its roots by value, so a process that
    changes either variable AFTER importing keeps writing to the data root that was current at import time, so
    in-process test calls that export the variable after the import write into the live control database.
    Subprocess callers are immune, because a fresh process selects again at its import.

    Detection is exact, comparing what the environment says now against what was resolved, and the failure is
    loud rather than a silent write to the wrong database. A variable cleared since import is not checked.
    """

    for name, selected in _SELECTED.items():
        text = (os.environ.get(name) or "").strip()
        if not text or text == _SELECTED_FROM[name]:
            continue
        declared = Path(text).expanduser().resolve()
        if declared != selected:
            raise exception(RuntimeError, "runtime.savmi.path_errors.stale_root",
                            declared=capture(declared), resolved=capture(selected))


def child_environment(environment: Mapping[str, str] | None = None) -> dict[str, str]:
    """A copy of os.environ, or of environment, with ENGINE_ROOT first on PYTHONPATH, for Kaizen code started as a
    child process in DATA_ROOT, where its import selects this process's project (specification section 2.2)."""

    copied = dict(os.environ if environment is None else environment)
    engine = os.path.normcase(str(ENGINE_ROOT))
    kept = [part for part in copied.get("PYTHONPATH", "").split(os.pathsep)
            if part and os.path.normcase(part) != engine]
    copied["PYTHONPATH"] = os.pathsep.join([str(ENGINE_ROOT), *kept])
    return copied


# Kaizen's own db folder: fleet.db, node_identity.json and the installation's control database, whose
# published machine rules govern every project.
DB_ROOT = TOOL_ROOT / "db"

# The record folder is the data root's db folder, which is DB_ROOT when Kaizen works on itself. A
# project keeps its control database, backups, vector shards and graph stores in its Kaizen folder,
# which serves that project alone.
_RECORD_ROOT = DATA_ROOT / "db"

DB_PATH = _RECORD_ROOT / "kaizen.db"
BACKUP_ROOT = _RECORD_ROOT / "backups"
VECTORS_ROOT = _RECORD_ROOT / "vectors"

WORK_ROOT = DATA_ROOT / "work"
# Generated assets (e.g. ComfyUI outputs). `generation/` has its own .gitignore, so the folder stays in
# the repo tree while its binary contents are ignored.
GENERATED_ROOT = DATA_ROOT / "generation"
USER_ROOT = DATA_ROOT / "user"
REPORT_ROOT = USER_ROOT / "reports"

# The fleet plane describes the machine rather than a project, so it stays in Kaizen's own db folder.
# fleet.db is the SEPARATE synced coordination DB (daemon-owned handle; append-only coord_events sync
# to the hub). It NEVER shares the control database's schema/manifest and is disposable
# (re-bootstrappable from the hub). node_identity.json is machine-local and sync-excluded by
# construction (only fleet.db syncs); both live in the gitignored db folder.
FLEET_DB_PATH = DB_ROOT / "fleet.db"
NODE_IDENTITY_PATH = DB_ROOT / "node_identity.json"

# The engine-wide runtime folder holds the state of the one installation that serves every project, such as the
# managed ComfyUI server's state, the database explorer's preferences, the model monitor and database explorer window
# logs and the machine-wide reprose worker ceiling. A project's own runtime state goes to PROJECT_RUNTIME_ROOT.
RUNTIME_ROOT = TOOL_ROOT / "runtime"

# The project runtime folder is the data root's runtime folder, RUNTIME_ROOT itself when Kaizen works on itself. It
# holds the process state of the selected project: its supervisor daemon's control files, its vector funnels, its
# knowledge graph build staging, its doctrine publication staging and its reprose window log. ensure_data_folder makes
# a folder beneath it, so no runtime write reaches another project's Kaizen folder or the project's code folder.
PROJECT_RUNTIME_ROOT = DATA_ROOT / "runtime"

# The selected project's transcript library: Kaizen's own at the tool root, another project's in its data root. The
# fetcher's code loads from ENGINE_ROOT wherever the library lies. The library sits beneath the generation folder,
# whose .gitignore hides it. The first fetch makes it through ensure_data_folder, and every transcript nests beneath
# it by channel and video.
YT_TRANSCRIPTS_ROOT = GENERATED_ROOT / "transcriptor" / "YT_transcripts"

# Kaizen's own data folders, named from the tool root rather than through the record, work, generation, user, project
# runtime and transcript anchors, which a project points at its Kaizen folder. The code audit and the code-vector
# inventory leave out whichever of them lie inside the audited workspace, so Kaizen's data stays out of its own audit
# while another project's own db or work source folder is audited.
DATA_FOLDERS = (
    TOOL_ROOT / "db",
    TOOL_ROOT / "work",
    TOOL_ROOT / "generation",
    TOOL_ROOT / "user",
    TOOL_ROOT / "lint",
    TOOL_ROOT / "graph",
    RUNTIME_ROOT,
    TOOL_ROOT / "setup" / "logs",
    TOOL_ROOT / "setup" / "state",
    TOOL_ROOT / "setup" / "downloads",
    TOOL_ROOT / "setup" / "vscode",
)


def relative_posix(root: Path, path: Path) -> str:
    """POSIX rendering of a path relative to a root, with leading parent segments when it lies outside."""
    try:
        return Path(os.path.relpath(path, root)).as_posix()
    except ValueError as error:
        raise KaizenDenied("DENIED_PATH_NOT_RELATIVE", {
            "path": path.name, "required_action": word('runtime.savmi.boundary.relative_volume'),
        }, exit_code=2) from error


SOURCE_ROOT_TOKEN = "$SOURCE_ROOT"
DATA_ROOT_TOKEN = "$DATA_ROOT"
TOOL_ROOT_VARIABLE = "KAIZEN"
# An absolute path inside free text: a drive and a separator, or a slash that starts a path rather than continuing a
# URL, a variable form or a relative segment such as ../, up to the characters a path cannot hold.
_ABSOLUTE_PATH = re.compile(r"(?<![\w$/:.])(?:[A-Za-z]:[\\/]|/)[^\s'\"<>|?*]+")


def _absolute(path: Path) -> Path:
    """The path resolved, or at its lexical absolute place when the file system cannot resolve it, so a shown form
    never raises a second error about the folder it names."""
    try:
        return path.resolve()
    except OSError:
        return Path(os.path.abspath(path))


def _declared_folder(variable: str) -> Path | None:
    """The folder an environment variable declares, resolved, or None while it is undeclared."""
    declared = os.environ.get(variable, "").strip()
    return _absolute(Path(declared).expanduser()) if declared else None


def named_folders() -> list[tuple[Path, str]]:
    """Every folder a stored or shown path is written against, each with the variable that names it: $KAIZEN, the
    selected project's $SOURCE_ROOT and $DATA_ROOT when they are not $KAIZEN, $DEVSKILLS, every declared
    $DEVMODELS<n>, and $DEVROOT. A path below $KAIZEN is written with no prefix."""
    folders: list[tuple[Path, str]] = [(TOOL_ROOT, TOOL_ROOT_VARIABLE)]
    for root, variable in ((SOURCE_ROOT, "SOURCE_ROOT"), (DATA_ROOT, "DATA_ROOT")):
        if root != TOOL_ROOT:
            folders.append((_absolute(root), variable))
    skills = _declared_folder("DEVSKILLS")
    if skills is not None:
        folders.append((skills, "DEVSKILLS"))
    try:
        folders += [(root.path, root.variable) for root in optional_model_roots()]
    except KaizenDenied:
        # A model root declared on a folder that is missing refuses model use where it is used; it holds no path.
        pass
    devroot = _declared_folder("DEVROOT")
    if devroot is not None:
        folders.append((devroot, "DEVROOT"))
    return folders


def _holding_folder(path: Path) -> tuple[Path, str] | None:
    """The most specific named folder that holds a resolved path: the deepest one, $KAIZEN first among equals."""
    holding = [(root, variable) for root, variable in named_folders() if path == root or root in path.parents]
    if not holding:
        return None
    return max(holding, key=lambda item: (len(item[0].parts), item[1] == TOOL_ROOT_VARIABLE))


def _variable_form(path: Path, root: Path, variable: str) -> str:
    below = path.relative_to(root).as_posix()
    if variable == TOOL_ROOT_VARIABLE:
        return below
    return f"${variable}" if below == "." else f"${variable}/{below}"


def stored_path(path: Path) -> str:
    """The form a record stores a path in, which resolve_user_path reads back to the same file: the POSIX path below
    $KAIZEN with no prefix, or $SOURCE_ROOT, $DATA_ROOT, $DEVSKILLS, $DEVMODELS<n> or $DEVROOT and the POSIX path below
    that folder, the most specific folder that holds the path winning. A path under none of them is refused."""
    resolved = path.resolve()
    holding = _holding_folder(resolved)
    if holding is None:
        raise KaizenDenied("DENIED_PATH_OUTSIDE_ROOTS", {
            "field": "path", "path": resolved.name, "roots": [variable for _root, variable in named_folders()],
            "required_action": word('runtime.savmi.boundary.declared_roots'),
        }, exit_code=2)
    return _variable_form(resolved, *holding)


def shown_path(path: Path, *, resolve_links: bool = True) -> str:
    """The form an answer or denial shows a path in: the stored form when a named folder holds it, or the bare name
    for a relative path or one under no named folder, so a folder such as a user profile is never named. A caller
    that shows a link at its own place, such as a skills host surface beside its target, passes resolve_links
    false, and the path is made absolute without following its final link, as is a path the file system cannot
    resolve, so a denial about an unreachable folder still shows it."""
    if not path.is_absolute():
        return path.name
    resolved = _absolute(path) if resolve_links else Path(os.path.abspath(path))
    holding = _holding_folder(resolved)
    return path.name if holding is None else _variable_form(resolved, *holding)


def _shown_text(text: str) -> str:
    """The text with every absolute path in it replaced by its shown form."""
    return _ABSOLUTE_PATH.sub(lambda found: shown_path(Path(found.group(0))), text)


def shown_error(error: BaseException, text: str | None = None) -> str:
    """The text an answer shows for an exception: an operating system error as its strerror and the shown form of its
    filename and filename2, and any other exception as its text, the one given or str(error), with each absolute path
    in it in the shown form."""
    if isinstance(error, OSError) and error.strerror and error.filename is not None:
        shown = f"{error.strerror}: {shown_path(Path(os.fsdecode(error.filename)))}"
        if error.filename2 is not None:
            shown += f" -> {shown_path(Path(os.fsdecode(error.filename2)))}"
        return shown
    return _shown_text(str(error) if text is None else text)


def assert_under(root: Path, target: Path) -> Path:
    """Returns resolved target iff equal to or contained by root (component-wise via Path.parents); ValueError otherwise; resolves symlinks first."""
    root_resolved = root.resolve()
    target_resolved = target.resolve()
    if target_resolved != root_resolved and root_resolved not in target_resolved.parents:
        raise ValueError(f"path is outside allowed root: {target_resolved}")
    return target_resolved


def path_in_root(root: Path, path: Path) -> bool:
    """Boolean containment of a path within the named root, so a caller states which one it means."""
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _named_roots() -> dict[Path, str]:
    """The declared roots in order, each keyed to the name a denial gives it: DEVROOT, or KAIZEN for the tool root
    standing in while DEVROOT is undeclared, then SOURCE_ROOT and DATA_ROOT, a folder already named keeping its
    first name."""
    devroot = os.environ.get("DEVROOT", "").strip()
    named = {Path(devroot).expanduser().resolve(): "DEVROOT"} if devroot else {TOOL_ROOT: "KAIZEN"}
    named.setdefault(SOURCE_ROOT, "SOURCE_ROOT")
    named.setdefault(DATA_ROOT, "DATA_ROOT")
    return named


def declared_roots() -> tuple[Path, ...]:
    """The roots a payload or content path may resolve under.

    DEVROOT, read on every call, is the first root; when it is undeclared the tool root stands in,
    because a process with no DEVROOT still runs from $KAIZEN. The selected project's code folder and
    its data root follow: exactly those folders, wherever they lie, and never their parents or their
    drive. A declared model root is not among them, because it serves model use only
    (resolve_declared_path).
    """
    return tuple(_named_roots())


def resolve_declared_path(raw_path: str, *, field: str = "path", model_asset: bool = False) -> Path:
    """Resolve one payload or content path and refuse it outside every declared root.

    A model asset, and nothing else, may also lie under a declared model root, which the caller states
    with model_asset. The denial shows the path as shown_path does and names each root as _named_roots
    does: DEVROOT, KAIZEN for the tool root standing in, SOURCE_ROOT, DATA_ROOT or DEVMODELS<n>.
    """
    resolved = Path(raw_path).expanduser().resolve()
    names = _named_roots()
    roots = [(root, names.get(root, shown_path(root))) for root in declared_roots()]
    if model_asset:
        declared = [root for root, _ in roots]
        roots += [(root.path.resolve(), root.variable) for root in optional_model_roots()
                  if root.path.resolve() not in declared]
    if not any(resolved == root or root in resolved.parents for root, _ in roots):
        raise KaizenDenied(
            "DENIED_PATH_OUTSIDE_ROOTS",
            {
                "field": field,
                "path": shown_path(resolved),
                "roots": [name for _, name in roots],
                "required_action": word('runtime.savmi.boundary.declared_roots'),
            },
            exit_code=2,
        )
    return resolved


def declared_path_value(value: Any, *, field: str, model_asset: bool = False) -> Any:
    """Check a payload path field against the declared roots and hand the value back unchanged.

    A value that is not a nonblank string is returned as it is, so the record layer that owns the
    field answers with its own type denial. A model asset field states model_asset, which admits the
    declared model roots too.
    """
    if isinstance(value, str) and value.strip():
        resolve_declared_path(value, field=field, model_asset=model_asset)
    return value


def named_join(raw_path: str) -> tuple[str | None, Path]:
    """The path a stored form names before links resolve, with the variable it names or None: a $NAME or $NAME/<path>
    form joined onto the folder its variable names, a relative path onto the tool root, an absolute path as it is.
    A variable that names no folder is refused."""
    if not raw_path.startswith("$"):
        path = Path(raw_path)
        return None, path if path.is_absolute() else TOOL_ROOT / path
    variable, _separator, below = raw_path[1:].partition("/")
    folders = {name: root for root, name in named_folders()}
    if variable not in folders:
        raise KaizenDenied("DENIED_PATH_OUTSIDE_ROOTS", {
            "field": "path", "path": PurePosixPath(raw_path).name, "roots": list(folders),
            "required_action": word('runtime.savmi.boundary.declared_roots'),
        }, exit_code=2)
    return variable, folders[variable].joinpath(*PurePosixPath(below).parts)


def resolve_user_path(raw_path: str | None, *, require_file: bool = True) -> Path:
    """Resolve one ``path`` input against the tool root and the named folders.

    A relative path is taken from the tool root, so records stay portable, and a $NAME or $NAME/<path> form, the
    forms stored_path writes, is taken from the folder the variable names and must stay inside it. A path read
    back through $DEVROOT, $SOURCE_ROOT, $DATA_ROOT or $KAIZEN, and every other path, must sit under a declared
    root, which is the one trust policy every path input shares; a $DEVMODELS<n> form is a model asset, and a
    $DEVSKILLS form lies in the skills store.
    """
    if not raw_path:
        raise KaizenDenied("DENIED_PATH_REQUIRED", {"required_action": word('runtime.savmi.boundary.path_required', flag_input_json=flag('--input_json'))}, exit_code=2)
    variable, path = named_join(raw_path)
    if variable is not None:
        # The path must stay inside the folder its variable names.
        folder = dict((name, root) for root, name in named_folders())[variable]
        path = path.resolve()
        if path != folder and folder not in path.parents:
            raise KaizenDenied("DENIED_PATH_OUTSIDE_ROOTS", {
                "field": "path", "path": path.name, "roots": [name for _root, name in named_folders()],
                "required_action": word('runtime.savmi.boundary.declared_roots'),
            }, exit_code=2)
        if variable != "DEVSKILLS":
            path = resolve_declared_path(str(path), model_asset=variable.startswith(MODEL_ROOT_PREFIX))
    else:
        path = resolve_declared_path(str(path))
    if require_file and not path.is_file():
        raise KaizenDenied("DENIED_FILE_NOT_FOUND", {"path": shown_path(path)}, exit_code=1)
    return path


def ensure_data_dirs() -> list[Path]:
    """Create the record, work, generation and user folders of the data root, returning the ones it had to make.

    The project check confirms the data root and its required folders before a command runs
    (kaizen_components.project_check). The generation and user folders appear on first use, and this
    is idempotent, so any caller may call it before writing.

    Only a data root outside the tool root has folders to make. At the tool root they are Kaizen's own
    directories, which ship with the tree, and a caller that pins a tool root somewhere else is
    provisioning its own plane and owns when those directories appear.
    """

    if DATA_ROOT == TOOL_ROOT:
        return []
    created = [anchor for anchor in (_RECORD_ROOT, WORK_ROOT, GENERATED_ROOT, USER_ROOT) if not anchor.is_dir()]
    for anchor in created:
        anchor.mkdir(parents=True, exist_ok=True)
    return created


def ensure_data_folder(folder: Path) -> Path:
    """Make one folder beneath the selected project's data root on first use and return it.

    A folder outside the data root is refused, so a project's runtime state and transcripts never land
    in another project's Kaizen folder or in the project's code folder.
    """
    folder = Path(folder)
    if not path_in_root(DATA_ROOT, folder):
        raise exception(ValueError, "runtime.savmi.path_errors.folder_outside", folder=capture(shown_path(folder)))
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def operation_task_dir(name: str) -> Path:
    """Allocate and persist one ordinary-work directory through the admitted control plane."""
    # Imported here so the test data modules stay off every command's startup path.
    from .test_data_store import allocate_tracked_work_directory

    ensure_data_dirs()
    result = allocate_tracked_work_directory(work_root=WORK_ROOT, subject=name)
    return Path(result["path"])


def read_text_file(raw_path: str, *, encoding: str = "utf-8-sig") -> str:
    """Read a user-supplied input file, denying cleanly when it is missing.

    Used for ``--summary-file`` / ``--body-file`` / ``--payload-json-file`` inputs so a
    bad path returns a structured ``DENIED_FILE_NOT_FOUND`` instead of a raw traceback.
    """
    path = resolve_declared_path(raw_path)
    if not path.is_file():
        raise KaizenDenied(
            "DENIED_FILE_NOT_FOUND",
            {"path": shown_path(path), "required_action": word('runtime.savmi.boundary.file_missing')},
            exit_code=2,
        )
    try:
        return path.read_text(encoding=encoding)
    except UnicodeDecodeError as error:
        raise KaizenDenied(
            "DENIED_FILE_NOT_UTF8",
            {"path": shown_path(path), "required_action": word('runtime.savmi.boundary.file_utf8')},
            exit_code=2,
        ) from error
