"""Dispatch generated-reference checks and writes to their declared domain owner. From Kaizen, the schema leaf's
--projects carries the same write or check to every registered project through kaizen.py run in its Kaizen folder."""

import json
import os
import subprocess
import sys
from pathlib import Path

from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi.catalogue import surface_flag, word

_FLAGS = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def execute(leaf, options: dict) -> dict:
    actions = [flag for flag in ("--regenerate", "--check") if options.get(flag)]
    if len(actions) > 1:
        raise KaizenDenied("DENIED_ARGUMENT_CONFLICT", {
            "flags": [surface_flag(flag) for flag in actions],
            "required_action": word("reference.required_action", regenerate=surface_flag("--regenerate"),
                                    check=surface_flag("--check")),
        }, exit_code=2)
    if not actions:
        from kaizen_components.savmi.help_text import render_leaf

        return {"status": "OK", "message": render_leaf(leaf.family, leaf.area, leaf.verb)}
    if options.get("--projects"):
        from kaizen_components.language_text import boundary_word
        from kaizen_components.project_selection import KAIZEN, SELECTION

        if SELECTION.kind != KAIZEN:
            raise KaizenDenied("DENIED_SCHEMA_PROJECTS_KAIZEN_ONLY", {
                "required_action": boundary_word('runtime.savmi.boundary.schema_projects'),
            }, exit_code=2)
    if leaf.area == "cli" and options.get("--language") is not None:
        from kaizen_components.savmi.catalogue import using_language

        with using_language(options["--language"]):
            return reference_result(leaf.area, regenerate=actions[0] == "--regenerate")
    result = reference_result(leaf.area, regenerate=actions[0] == "--regenerate")
    if options.get("--projects"):
        result["projects"] = project_schemas(regenerate=actions[0] == "--regenerate")
    return result


def reference_result(area: str, *, regenerate: bool) -> dict:
    from kaizen_components.paths import DATA_ROOT, TOOL_ROOT
    from kaizen_components.manage import command_doc
    from kaizen_components.manage import schema_doc

    renderer, root = {"cli": (command_doc, TOOL_ROOT), "database": (schema_doc, DATA_ROOT)}[area]
    result = renderer.write(root) if regenerate else renderer.report(root)
    return {"status": "OK", "reference": result, "drift": result["drift"]}


def _code_folder(devroot: Path, pointer: dict) -> Path | None:
    """The pointer's code folder at its recorded name, else the direct child of DEVROOT with its identity."""
    from kaizen_components.project_selection import PROJECTS, identity, same_name

    code = devroot / pointer["project"]
    if code.is_dir():
        return code
    for entry in sorted(os.scandir(devroot), key=lambda item: item.name):
        if entry.is_dir() and not same_name(entry.name, PROJECTS) and identity(Path(entry.path)) == pointer["identity"]:
            return Path(entry.path)
    return None


def _child(folder: Path, *arguments: str) -> dict:
    """kaizen.py run in folder, which selects that folder's project: the answer's status, and its denial code and
    drift when it carries them."""
    from kaizen_components.paths import ENGINE_ROOT, child_environment

    done = subprocess.run([sys.executable, str(ENGINE_ROOT / "kaizen.py"), *arguments, "--output_json"], cwd=folder,
                          capture_output=True, text=True, encoding="utf-8",
                          env=child_environment({**os.environ, "PYTHONIOENCODING": "utf-8"}), creationflags=_FLAGS)
    try:
        answer = json.loads(done.stdout or done.stderr)
    except ValueError:
        return {"status": "FAILED", "exit_code": done.returncode}
    return {key: answer[key] for key in ("status", "code", "drift") if key in answer}


def project_schemas(*, regenerate: bool) -> list[dict]:
    """Every registered project in name order: database reconcile then schema --regenerate, or schema --check alone,
    each run in its Kaizen folder; a project whose code folder is found neither by name nor by identity is reported
    missing and skipped, and a failed reconcile skips that project's schema write."""
    from kaizen_components.project_selection import PROJECTS, live_pointers, read_database_pointers, resolve_variable

    devroot = resolve_variable("DEVROOT")
    projects = devroot / PROJECTS
    entries = []
    for pointer in sorted(live_pointers(projects, read_database_pointers()), key=lambda row: row["project"]):
        entry = {"project": pointer["project"], "data_root": pointer["data_root"]}
        if _code_folder(devroot, pointer) is None:
            entries.append(entry | {"missing": "folder_missing"})
            continue
        folder = projects / pointer["data_root"]
        if regenerate:
            entry["reconcile"] = _child(folder, "manage", "database", "reconcile")
            if entry["reconcile"].get("status") == "OK":
                entry["schema"] = _child(folder, "manage", "database", "schema", "--regenerate")
        else:
            entry["schema"] = _child(folder, "manage", "database", "schema", "--check")
        entries.append(entry)
    return entries
