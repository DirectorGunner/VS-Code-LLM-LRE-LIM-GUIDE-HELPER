"""MANAGE gui: open one named window as a detached child and return the terminal at once."""

from __future__ import annotations

from kaizen_components.denial_display import attach_denial

from kaizen_components.language_text import word, flag as language_flag

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from kaizen_components.denials import KaizenDenied
from kaizen_components.folder_creation import make_folder
from kaizen_components.paths import DATA_ROOT, PROJECT_RUNTIME_ROOT, RUNTIME_ROOT, child_environment, shown_error

# The windows this build can open, keyed by verb and then by the flag that names each window,
# mapped to the module that owns it, the runtime directory its log lands in when no campaign
# root is named, and the remedy a caller needs when that window refuses to open. The reprose
# monitor reads the selected project's campaigns, so its log is project state in the project
# runtime folder; the model monitor and database explorer logs are engine state in the
# engine-wide runtime folder. A window added here must also publish its flag on the leaf, or
# the contract never accepts it from a caller.
_WINDOWS = {
    "monitor": {
        "--reprose": {
            "name": "reprose",
            "module": "kaizen_components.reprose_engine.monitor.monitor_commands",
            "log_below": PROJECT_RUNTIME_ROOT / "reprose",
            "remedy": 'runtime.manage.adapters.gui.campaign_root',
        },
        "--model": {
            "name": "model",
            "module": "kaizen_components.model_monitor_window",
            "log_below": RUNTIME_ROOT / "model_monitor",
            "remedy": 'runtime.manage.adapters.gui.log_recovery',
        },
    },
    "explorer": {
        "--database": {
            "name": "database",
            "module": "kaizen_components.database_explorer.explorer_commands",
            "log_below": RUNTIME_ROOT / "database_explorer",
            "remedy": 'runtime.manage.adapters.gui.log_recovery',
        },
    },
}
# A window that cannot start fails inside its first second (import error, bad root, no
# display); one poll after this grace period separates that from a window that is up.
_STARTUP_GRACE_SECONDS = 1.0


def _interpreter() -> str:
    """The windowless interpreter beside the current one when it exists, else the current one."""

    current = Path(sys.executable)
    if os.name == "nt":
        windowless = current.with_name("pythonw.exe")
        if windowless.is_file():
            return str(windowless)
    return str(current)


def _log_path(interface: dict[str, Any], verb: str, root: Path | None) -> Path:
    base = root / "process" if root is not None else interface["log_below"]
    stamp = time.strftime("%Y%m%dT%H%M%S", time.gmtime())
    return base / f"{interface['name']}-{verb}-{stamp}-{os.getpid()}.log"


def _spawn(argv: list[str], log_path: Path) -> subprocess.Popen:
    """Start argv detached from this console in the selected project's data root, where the child's import selects
    the same project, with the engine root on its import path, its output appended to log_path."""

    make_folder(log_path.parent)
    environment = child_environment()
    environment.setdefault("PYTHONIOENCODING", "utf-8")
    if os.name == "nt":
        # No console window may appear for a window's child. CREATE_NO_WINDOW is never combined
        # with DETACHED_PROCESS: the two are exclusive, and that pair lets a terminal pop an
        # empty window.
        detach: dict[str, Any] = {
            "creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP,
        }
    else:
        detach = {"start_new_session": True}
    with open(log_path, "ab") as log:
        return subprocess.Popen(
            argv,
            cwd=str(DATA_ROOT),
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            close_fds=True,
            **detach,
        )


def _interface_remedy(interface):
    """Resolve the selected window remedy only when a launch needs recovery."""
    key = interface["remedy"]
    if key == "runtime.manage.adapters.gui.campaign_root":
        return word(key, flag_campaign_root=language_flag("--campaign-root"))
    return word(key)


def _gui(leaf, verb: str, options: dict) -> dict[str, Any]:
    """Open exactly the one window a flag names as a detached child, and return once it is up."""

    from kaizen_components.reprose_engine.campaign.configuration import shown_location

    windows = _WINDOWS[verb]
    selected = [flag for flag in windows if options.get(flag)]
    if len(selected) != 1:
        chosen = word('runtime.manage.adapters.gui.no_selection') if not selected else word('runtime.manage.adapters.gui.multiple_selection', value=f'{len(selected)}')
        raise KaizenDenied(
            "DENIED_INTERFACE_SELECTION",
            {"leaf": f"{leaf.family} {leaf.area} {leaf.verb}",
             "message": word('runtime.manage.adapters.gui.one_window', chosen=f'{chosen}'),
             "required_action": word('runtime.manage.adapters.gui.required_selection', flags=f"{', '.join((language_flag(option) for option in windows))}")},
            exit_code=2,
        )
    interface = windows[selected[0]]
    root: Path | None = None
    argv = [_interpreter(), "-m", interface["module"]]
    declared = options.get("--campaign-root")
    if declared:
        # Only the reprose window reads a campaign root. One given with any other window is refused before anything is
        # resolved or launched, so it is never dropped and never handed to a window whose parser exits on it.
        if selected[0] != "--reprose":
            raise KaizenDenied(
                "DENIED_ARGUMENT_CONFLICT",
                {"flags": [selected[0], "--campaign-root"],
                 "required_action": word('runtime.manage.adapters.gui.root_conflict', name=f"{interface['name']}", flag_campaign_root=language_flag('--campaign-root'), flag_reprose=language_flag('--reprose'))},
                exit_code=2,
            )
        from kaizen_components.paths import resolve_declared_path
        from kaizen_components.reprose_engine import campaign_layout
        from kaizen_components.workspace_allocation import WorkContainmentError

        # Any spelling that resolves into a campaign of the selected project's two anchors names it. A refusal shows
        # the value and both anchors in their shown form, never absolutely, as the supervisor's --campaigns-root does.
        campaigns = shown_location(campaign_layout.CAMPAIGNS_ROOT)
        work = shown_location(campaign_layout.WORK_ROOT)
        required = (word('runtime.manage.adapters.gui.root_location', campaigns=f'{campaigns}', work=f'{work}', flag_campaign_root=language_flag('--campaign-root')))

        def refused(message: str, value: object, action: str = required) -> KaizenDenied:
            return KaizenDenied(
                "DENIED_INTERFACE_LAUNCH",
                {"interface": interface["name"], "campaign_root": shown_location(str(value)), "message": message,
                 "required_action": action},
                exit_code=1,
            )

        try:
            root = resolve_declared_path(str(declared), field="--campaign-root")
        except KaizenDenied as exc:
            raise refused(word('runtime.manage.adapters.gui.root_outside', value=f'{shown_location(str(declared))}'),
                          declared) from exc
        try:
            root = campaign_layout.require_work_folder(campaign_layout.work_folder(root))
        except WorkContainmentError as exc:
            raise attach_denial(refused(shown_error(exc), root), message=getattr(exc, '_kaizen_message', None)) from exc
        if not root.is_dir():
            raise refused(word('runtime.manage.adapters.gui.root_directory', value=f'{shown_location(root)}'), root, _interface_remedy(interface))
        argv += ["--campaign-root", str(root)]
    log_path = _log_path(interface, verb, root)
    child = _spawn(argv, log_path)
    time.sleep(_STARTUP_GRACE_SECONDS)
    status = child.poll()
    if status is not None:
        raise KaizenDenied(
            "DENIED_INTERFACE_LAUNCH",
            {"interface": interface["name"], "campaign_root": shown_location(root) if root else None,
             "exit_status": status, "log": shown_location(log_path),
             "message": word('runtime.manage.adapters.gui.startup_exit', name=f"{interface['name']}", status=f'{status}', value=f'{shown_location(log_path)}'),
             "required_action": _interface_remedy(interface)},
            exit_code=1,
        )
    return {
        "status": "OK",
        "interface": interface["name"],
        "campaign_root": shown_location(root) if root else None,
        "pid": child.pid,
        "log": shown_location(log_path),
        "message": word('runtime.manage.adapters.gui.running', name=f"{interface['name']}", pid=f'{child.pid}', value=f'{shown_location(log_path)}'),
    }
