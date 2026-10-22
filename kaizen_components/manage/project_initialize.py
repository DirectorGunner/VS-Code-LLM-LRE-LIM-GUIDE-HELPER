"""manage projects initialize: make, repair, or rebind the selected project's Kaizen folder (specification sections 2.3
to 2.6, rulings 7, 11, 12, 13, 22 and 23).

Run from a project's code folder in DEVROOT, or from its Kaizen folder, it registers a new project's pointer, then makes
the Kaizen folder, before anything else, so a run that fails partway leaves a registered project the next run repairs;
the pointer comes first because its write deletes a pointer whose Kaizen folder was removed, which may name the same
folder. It then creates only what is missing and changes nothing present, and last binds the code folder: the
pointer takes the folder's identity and the Kaizen folder records the folder's HEAD. Nothing is written in the code
folder and no database is copied. It is the one command the per-command project check does not gate: a renamed code
folder is followed as the check follows it, and an unregistered Kaizen folder or a missing code folder is refused with
the check's own denials.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from collections.abc import Mapping

from kaizen_components import project_head
from kaizen_components.denials import KaizenDenied
from kaizen_components.language_text import boundary_word
from kaizen_components.project_selection import (
    FOLDER_MISSING, KAIZEN, RENAME, SELECTION, UNINITIALIZED, UNREGISTERED,
)

FOLDERS = ("db", "work", "docs", "generation", "user", "runtime", "lint", "graph")
COPIED = ("DEFINITIONS.md", "DB_SCHEMA_KAIZEN.md", "DB_SCHEMA_VECTOR.md", "COMPACTION.md")
RULES_CRITICAL = Path("docs") / "RULES_critical.md"
TEMPLATE = Path("docs") / "BOOTSTRAP.md"
CONFIGURATION = Path("configuration.toml")
RULES_METADATA = {
    "schema_version": 2, "document_id": "rules_critical", "kind": "rules", "title": "RULES_critical.md",
    "coverage": "The critical definitions and rules loaded in full for every session", "edit_ownership": "model",
    "scope": "project", "targets": ["all"],
}
# The owner's approved text of a project's first critical rule (ruling 12): the Kaizen folder's name, its suffix
# included, in the first path and the code folder's name in the second.
CRT_001 = ("Every work artifact of this project lives in $DEVROOT/PROJECTS/{data_root}/: its databases, vectors, work "
           "folders, documents, plans, and reports. The project folder $DEVROOT/{project}/ holds only commit-ready "
           "code and the folders the application itself reads and writes.")
SECTION = '<!-- kaizen-section {"targets": ["all"]} -->'
# The first-install imports, one per noun, each run while the database holds no document of the noun's kinds.
IMPORTED = {"definitions": ("definitions",), "rules": ("rules", "design-reference")}


def _template(project: str) -> bytes:
    """A project's bootstrap template: its title and the two automatic sections alone (section 2.10)."""

    return ("\n".join([
        f"# {project} instructions", "",
        "## Critical Rules and Definitions", SECTION, "", "{{critical:definitions}}", "", "{{critical:rules}}", "",
        "## Project Rules and Definitions", SECTION, "", "<!-- kaizen-disclosure -->", "<!-- /kaizen-disclosure -->",
    ]) + "\n").encode("utf-8")


def _rules_critical(code: Path, data_root: Path) -> bytes:
    """The seeded critical rules document: its block, title, Rules heading and CRT-001, whose identity is allocated
    under the project namespace."""

    from kaizen_components.db import write_tx
    from kaizen_components.doctrine.document_operations import render_document_marker
    from kaizen_components.doctrine.exact_packets import packet_fields, render_packet
    from kaizen_components.doctrine.item_store import allocate_identity
    from kaizen_components.doctrine.source_configuration import PROJECT_NAMESPACE_ID
    from kaizen_components.doctrine.integrity_manifest import item_entry
    from .project_seed import put_entries

    entity = write_tx(lambda conn, _attempt: allocate_identity(conn, PROJECT_NAMESPACE_ID, "rule"))
    body = CRT_001.format(data_root=data_root.name, project=code.name)
    fields = packet_fields(entity_id=entity, kind="rule", body=body, term="",
                           metadata={"categories": ["all"], "critical": ["all"]},
                           placement={"document_id": "rules_critical", "display_id": "CRT-001", "order": 1},
                           predecessor=None)
    put_entries(data_root, RULES_METADATA["document_id"], {entity: item_entry(fields)})
    return (render_document_marker(RULES_METADATA) + b"\n# CRITICAL RULES\n\n## Rules\n\n"
            + render_packet("rule", fields, body))


def _published_rules_critical(data_root: Path) -> bytes | None:
    """The seeded critical rules document as its published revision renders it, the way publication writes it; None
    when the database publishes no such document or publishes it at another path."""

    from kaizen_components.db import read_retry
    from kaizen_components.doctrine.application_selection import published_document
    from kaizen_components.doctrine.document_operations import prepare_document
    from kaizen_components.doctrine.item_store import read_revision
    from kaizen_components.doctrine.source_configuration import load_source_configuration

    def read(conn: Any) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        document = published_document(conn, RULES_METADATA["document_id"])
        members = document["members"] if document is not None else []
        return document, {member["revision_id"]: read_revision(conn, member["revision_id"]) for member in members}

    document, revisions = read_retry(read)
    if document is None or document["path"] != RULES_CRITICAL.as_posix():
        return None
    members = [{**member, "revision_sha256": revisions[member["revision_id"]]["revision_sha256"]}
               for member in document["members"]]
    operation = {"path": document["path"], "metadata": document["metadata"], "framing": document["framing"],
                 "members": members}
    prepared = prepare_document(data_root, load_source_configuration(data_root), operation, revisions, noun="rules")
    from .project_seed import put_entries

    put_entries(data_root, document["document_id"], prepared.integrity)
    return prepared.raw


def _published(kinds: tuple[str, ...]) -> bool:
    """Whether the project's database holds a document of these kinds."""

    from kaizen_components.db import fetch_one
    from kaizen_components.doctrine.source_configuration import PROJECT_NAMESPACE_ID

    marks = ",".join("?" for _ in kinds)
    return fetch_one(f"SELECT 1 FROM doctrine_document WHERE namespace_id=? AND kind IN ({marks}) LIMIT 1",
                     (PROJECT_NAMESPACE_ID, *kinds)) is not None


def _outcome(code: Path, pointer: Mapping[str, Any], recorded: str | None, commit: str | None) -> str:
    """rebound where the per-command check refuses the code folder as no longer the project (section 2.5), else
    repaired."""

    if recorded is not None:
        kept = commit == recorded or (project_head.git_folder(code) is not None
                                      and project_head.contains(code, recorded))
        return "repaired" if kept else "rebound"
    return "rebound" if commit is None and SELECTION.identity != pointer["identity"] else "repaired"


def initialize() -> dict[str, Any]:
    """Make, repair, or rebind the selected project's Kaizen folder; answers its name, the paths created in it, and
    whether the run registered, repaired, or rebound the project."""

    if SELECTION.kind == KAIZEN:
        raise KaizenDenied("DENIED_PROJECT_INITIALIZE_KAIZEN", {
            "required_action": boundary_word('runtime.savmi.boundary.initialize_kaizen'),
        }, exit_code=2)
    if SELECTION.state in (UNREGISTERED, FOLDER_MISSING):
        from kaizen_components.project_check import check

        check()  # refuses either state with the per-command check's own denial
    if SELECTION.state == RENAME:
        from kaizen_components.project_check import _rename

        _rename(SELECTION)
    from kaizen_components import project_hosts, project_registry, project_vscode
    from kaizen_components.paths import DB_PATH, TOOL_ROOT

    code, data_root, pointer = SELECTION.source_root, SELECTION.data_root, SELECTION.pointer
    # Only the unregistered and folder-missing states, which check() refuses above, lack an identity.
    identity = SELECTION.identity
    assert identity is not None
    created: list[str] = []

    def make(relative: Path, content: bytes) -> None:
        if not (data_root / relative).exists():
            (data_root / relative).write_bytes(content)
            created.append(relative.as_posix())

    recorded, recorded_stamp = project_head.recorded(data_root)
    commit, stamp = project_head.head(code, recorded_stamp, recorded)
    if SELECTION.state == UNINITIALIZED:
        pointer = project_registry.insert(code.name, data_root.name, identity)
        outcome = "registered"
    else:
        # Every state but an uninitialized one has a pointer.
        assert pointer is not None
        outcome = _outcome(code, pointer, recorded, commit)
    # After the pointer, whose write has deleted any gone pointer naming this folder.
    data_root.mkdir(parents=True, exist_ok=True)
    for name in FOLDERS:
        if not (data_root / name).is_dir():
            (data_root / name).mkdir()
            created.append(name)
    created += [path.relative_to(data_root).as_posix() for path in project_hosts.write(data_root, code)]
    created += [path.relative_to(data_root).as_posix() for path in project_vscode.write(data_root, code, TOOL_ROOT)]
    from .project_seed import copy_seed, published_seed, restore_missing_manifest

    available = set(COPIED) | {RULES_CRITICAL.name, TEMPLATE.name}
    for name in COPIED:
        if not (data_root / "docs" / name).exists():
            content = published_seed(data_root, "docs/" + name) if DB_PATH.exists() else None
            manifest = None
            if content is None:
                content, manifest = copy_seed(TOOL_ROOT, data_root, name, available)
            make(Path("docs") / name, content)
            if manifest is not None and manifest not in created:
                created.append(manifest)
    make(CONFIGURATION, b"")
    if not DB_PATH.exists():
        from kaizen_components.db import initialize as initialize_database

        initialize_database()
        created.append(DB_PATH.relative_to(data_root).as_posix())
    restored = restore_missing_manifest(data_root)
    if restored is not None and restored not in created:
        created.append(restored)
    fresh = {noun: not _published(kinds) for noun, kinds in IMPORTED.items()}
    # CRT-001's identity is allocated in the database, so the document is seeded only while no rules are recorded;
    # after that, a missing document is written back from its published revision.
    if not (data_root / RULES_CRITICAL).exists():
        content = _rules_critical(code, data_root) if fresh["rules"] else _published_rules_critical(data_root)
        if content is not None:
            make(RULES_CRITICAL, content)
    template_created = not (data_root / TEMPLATE).exists()
    make(TEMPLATE, _template(code.name))
    if any(fresh.values()):
        from kaizen_components.doctrine.published_import import import_published_sources
        from kaizen_components.doctrine.source_configuration import load_source_configuration

        config = load_source_configuration(data_root)
        for noun in (noun for noun, needed in fresh.items() if needed):
            import_published_sources(request_id="project_initialize_" + noun, root=data_root, config=config, noun=noun)
    if template_created:
        from kaizen_components.doctrine.bootstrap_sync import apply_sync, plan_sync
        from kaizen_components.doctrine.publication_maintenance import maintain_publication
        from kaizen_components.doctrine.source_configuration import load_source_configuration

        config = load_source_configuration(data_root)
        proposed = plan_sync(root=data_root, namespace_id=config.namespace_id)
        apply_sync(root=data_root, namespace_id=config.namespace_id, confirm_plan=proposed["confirm_plan"])
        maintain_publication(request_id="project_initialize_disclosure", root=data_root, config=config, noun="rules")
    from kaizen_components.manage.language_map import destination, generate

    if not destination(data_root).exists():
        generate(code, data_root)
        created.append(destination(data_root).relative_to(data_root).as_posix())
    if SELECTION.state != UNINITIALIZED and identity != pointer["identity"]:
        project_registry.update(pointer["project_id"], identity=identity)
    if commit is not None and (commit, stamp) != (recorded, recorded_stamp):
        project_head.record(data_root, commit, stamp)
    elif commit is None and recorded is not None:
        # A folder bound without git history is recognized by its identity alone.
        (data_root / project_head.RECORDED_COMMIT).unlink()
    return {"status": "OK", "data_root": data_root.name, "outcome": outcome, "created": created}
