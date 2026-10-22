"""Assemble the canonical, hash-confirmable restore plan.

The plan is the whole of the restore's read phase: it names one confined backup directory, proves the bytes
in it are the bytes the manifest hashed, classifies the schema they carry against this engine,
proves nothing is holding the databases it would replace, gives every corpus exactly one
disposition, and ends with a ``plan_sha256`` the apply phase demands back unchanged.

Three properties make that hash worth demanding. It is canonical, so the order keys happen to be
written in cannot change it. It is derived only from bytes on disk and engine constants (no clock,
no machine path, no pid on the applicable path) so re-planning the same backup reproduces it
exactly. And ``operations`` is emitted only when the plan is applicable: a plan that cannot run
proposes nothing, so apply never has to decide which of a blocked plan's steps were still safe.
"""

from __future__ import annotations

from kaizen_components.language_text import word

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import paths
from ..db_schema import MIGRATION_ID, SCHEMA_VERSION
from ..denials import KaizenDenied
from ..hashing import utc_text_hash
from . import process_absence, verification, spec_bundles
from .backup_root import SIDECAR_SUFFIXES, resolve_backup_dir, rooted, stale_sidecars

PLAN_VERSION = 1


def plan_sha256(plan: dict[str, Any]) -> str:
    """The plan's confirmation hash, ignoring its own self-referential field.

    ``utc_text_hash`` is byte-for-byte the canonical JSON the skill-management plan/confirm idiom
    uses (``kaizen_components/skill_management/core.py``), sorted keys, no whitespace,
    UTF-8, so the two confirmation surfaces cannot drift.
    """
    return utc_text_hash({key: value for key, value in plan.items() if key != "plan_sha256"})


@dataclass(frozen=True)
class RestoreTargets:
    """Every root a restore plan reads or would write, passed in rather than looked up.

    ``paths.DB_PATH`` and friends are process-global anchors bound from the environment at import
    time, so a planner that read them could not be exercised in process without aiming at the live
    data plane. Taking them as arguments is what lets the deterministic half of the restore run as
    ordinary fast tests; ``current`` is the one place that reads them.
    """

    repo_root: Path
    backups_root: Path
    rescue_root: Path
    target_db: Path
    vectors_root: Path
    vector_runtime_root: Path
    supervisor_pidfile: Path

    @classmethod
    def current(cls) -> RestoreTargets:
        """The targets of this process's data plane, read from the path anchors when called.

        The control database, its backups and the vector shards sit in the data root's record
        folder, the vector funnels and the supervisor in the data root's runtime folder, and the
        tool root is the base that stored shard paths are relative to.
        """
        return cls(
            repo_root=Path(os.path.realpath(paths.TOOL_ROOT)),
            backups_root=paths.BACKUP_ROOT,
            # Beside the backups rather than inside one: a backup directory is immutable evidence,
            # and an apply that wrote its rescue copy into the artefact it is restoring FROM would
            # change the thing whose hashes it just verified.
            rescue_root=paths.DB_PATH.parent / "restore-rescue",
            target_db=paths.DB_PATH,
            vectors_root=paths.VECTORS_ROOT,
            vector_runtime_root=paths.PROJECT_RUNTIME_ROOT / "orchestration" / "vector",
            supervisor_pidfile=paths.PROJECT_RUNTIME_ROOT / "orchestration" / "runtime" / "supervisor.pid",
        )


def _blocker(code: str, subject: str, detail: str) -> dict[str, str]:
    return {"code": code, "subject": subject, "detail": detail}


def _confined_shard(targets: RestoreTargets, shard_path: str) -> Path | None:
    """Resolve a registered shard path beneath the vector root, or ``None`` when it escapes.

    A control database is data, and a restore reads the shard locations out of a backed-up one, so
    the stored path is untrusted input exactly like the operator's own argument.
    """
    raw = Path(shard_path)
    absolute = raw if raw.is_absolute() else targets.repo_root / raw
    candidate = Path(os.path.abspath(absolute))
    root = Path(os.path.abspath(targets.vectors_root))
    key, root_key = os.path.normcase(str(candidate)), os.path.normcase(str(root))
    if key == root_key or not key.startswith(root_key.rstrip("\\/") + os.sep):
        return None
    return candidate


def _shard_dispositions(
    targets: RestoreTargets,
    backup_dir: Path,
    manifest: dict[str, Any],
    corpora: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Give every corpus exactly one of restore, quarantine, omit, rebuild.

    ``restore`` installs a verified copy. ``quarantine`` refuses to install one that failed
    verification and leaves it exactly where it is (a backup is evidence, and renaming it would
    destroy the artefact a later forensic pass needs) while marking the corpus for rebuild.
    ``rebuild`` covers a corpus the backup never captured but whose derived data exists or was
    explicitly recorded unrecoverable (KAI-314: shard content is derived, so rebuilding is always
    available). ``omit`` is the corpus with nothing on either side, where the correct action is none.
    """
    entries = {
        str(entry.get("corpus_id")): entry
        for entry in manifest.get("files") or []
        if entry.get("role") == "shard"
    }
    omitted = {
        str(entry.get("corpus_id")): entry for entry in manifest.get("shards_omitted") or []
    }
    registered = {row["corpus_id"]: row for row in corpora}
    blockers: list[dict[str, str]] = []
    dispositions: list[dict[str, Any]] = []
    for corpus_id in sorted(set(registered) | set(entries) | set(omitted)):
        row = registered.get(corpus_id)
        target = _confined_shard(targets, row["shard_path"]) if row else None
        record: dict[str, Any] = {
            "corpus_id": corpus_id,
            "disposition": "omit",
            "source": None,
            "target": rooted(targets.repo_root, target) if target is not None else None,
            "sha256": None,
            "integrity": None,
            "rebuild_required": False,
            "reason": "",
        }
        if row is not None and target is None:
            record["disposition"] = "quarantine"
            record["rebuild_required"] = True
            record["reason"] = "the registered shard path resolves outside the workspace vector root"
            blockers.append(_blocker(
                "DENIED_RESTORE_SHARD_PATH_ESCAPE", corpus_id, str(row["shard_path"])))
        elif corpus_id in entries:
            entry = entries[corpus_id]
            checked = verification.verify_entry(backup_dir, entry)
            record["source"] = rooted(targets.repo_root, backup_dir / checked["name"])
            record["sha256"] = checked["expected_sha256"]
            record["integrity"] = checked["integrity"]
            if checked["verified"]:
                record["disposition"] = "restore"
            else:
                record["disposition"] = "quarantine"
                record["rebuild_required"] = True
                record["reason"] = str(checked.get("reason", "the backup copy failed verification"))
        elif corpus_id in omitted or (target is not None and target.is_file()):
            record["disposition"] = "rebuild"
            record["rebuild_required"] = True
            record["reason"] = str(
                (omitted.get(corpus_id) or {}).get("reason")
                or "the backup holds no copy of this shard"
            )
        dispositions.append(record)
    return dispositions, blockers


def _corpora_to_prove_quiet(targets: RestoreTargets,
                            dispositions: list[dict[str, Any]]) -> list[str]:
    """Every corpus whose funnel must be proven absent, from both sides of the restore.

    The backup's own corpus list is not enough. Apply replaces the control database in which every
    corpus's registry row lives, so a funnel live for a corpus the TARGET workspace has and the
    backup does not would be orphaned by the swap. The target's published funnel directories answer
    that without opening the target control database, which a restore may not assume is readable,
    since being unreadable is the usual reason a restore is happening.
    """
    named = {str(record["corpus_id"]) for record in dispositions}
    try:
        named |= {entry.name for entry in targets.vector_runtime_root.iterdir() if entry.is_dir()}
    except OSError:
        pass
    return sorted(named)


def _operations(control_source: str, target_db: str,
                dispositions: list[dict[str, Any]], specifications: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The exact ordered work an apply would do. Order is the contract, not a rendering choice.

    ``clear-sidecars`` precedes each replacement rather than following it, and the ordering is a
    correctness requirement rather than a preference. A write-ahead log left beside a name while a
    different database is renamed onto that name is a log SQLite may try to recover into bytes it
    was never written for. Clearing first (after the log has been folded into the file it belongs
    to) means no window exists in which that pairing is on disk at all.
    """
    sidecars = list(SIDECAR_SUFFIXES)
    operations: list[dict[str, Any]] = [
        {"op": "rescue-snapshot", "target": target_db},
        *[{"op": "install-specification", "source": item["source"], "target": item["target"]}
          for item in specifications],
        {"op": "clear-sidecars", "target": target_db, "suffixes": sidecars},
        {"op": "replace-control", "source": control_source, "target": target_db},
    ]
    for record in dispositions:
        if record["disposition"] == "restore":
            operations.append(
                {"op": "clear-sidecars", "target": record["target"], "suffixes": sidecars})
            operations.append({
                "op": "replace-shard",
                "corpus_id": record["corpus_id"],
                "source": record["source"],
                "target": record["target"],
            })
        elif record["disposition"] in ("quarantine", "rebuild"):
            operations.append({
                "op": "mark-rebuild",
                "corpus_id": record["corpus_id"],
                "disposition": record["disposition"],
                "reason": record["reason"],
            })
    operations.append({"op": "validate", "target": target_db})
    return operations


def plan_restore(raw_backup: object, *, targets: RestoreTargets) -> dict[str, Any]:
    """Plan a restore from one backup directory without changing a single byte anywhere."""
    backup_dir = resolve_backup_dir(targets.backups_root, raw_backup)
    manifest, manifest_sha256 = verification.load_manifest(backup_dir)

    files = list(manifest.get("files") or [])
    control_entry = next((entry for entry in files if entry.get("role") == "control"), None)
    if control_entry is None:
        raise KaizenDenied(
            "DENIED_RESTORE_MANIFEST_MALFORMED",
            {
                "backup_dir": paths.shown_path(backup_dir),
                "reason": word('core.manage.restore.planning.control_absent'),
                "required_action": word('core.manage.restore.planning.manifest_control'),
            },
            exit_code=2,
        )
    control_check = verification.verify_entry(backup_dir, control_entry)
    control_snapshot = backup_dir / control_check["name"]
    schema = verification.classify_schema(verification.read_schema_stamp(control_snapshot))
    corpora = verification.read_corpora(control_snapshot) if control_check["verified"] else []
    dispositions, blockers = _shard_dispositions(targets, backup_dir, manifest, corpora)
    specifications = []
    if control_check["verified"]:
        try:
            specifications = spec_bundles.plan_spec_bundles(targets, backup_dir, manifest, control_snapshot)
        except (KaizenDenied, OSError, ValueError, TypeError, KeyError) as error:
            reason = error.fields.get("reason", error.code) if isinstance(error, KaizenDenied) else paths.shown_error(error)
            blockers.append(_blocker("DENIED_RESTORE_DESIGN_SPEC", "design_specs", reason))

    absence = {
        "engine": process_absence.engine_absence(targets.supervisor_pidfile),
        "funnels": [
            process_absence.funnel_absence(
                corpus_id, targets.vector_runtime_root / corpus_id)
            for corpus_id in _corpora_to_prove_quiet(targets, dispositions)
        ],
    }
    if not control_check["verified"]:
        blockers.append(_blocker(
            "DENIED_RESTORE_CONTROL_UNVERIFIED",
            control_check["name"],
            str(control_check.get("reason", "the control snapshot failed verification")),
        ))
    if schema["classification"] in ("unreadable", "incompatible_migration"):
        blockers.append(_blocker(
            "DENIED_RESTORE_SCHEMA_INCOMPATIBLE",
            schema["classification"],
            str(schema.get("reason", "the backup's schema cannot be restored by this engine")),
        ))
    unhashed = stale_sidecars(backup_dir, [Path(str(entry.get("path", ""))).name for entry in files])
    for name in unhashed:
        blockers.append(_blocker(
            "DENIED_RESTORE_STALE_SIDECAR",
            name,
            "an unhashed companion file would change what SQLite opens",
        ))
    if absence["engine"]["live"]:
        blockers.append(_blocker(
            "DENIED_RESTORE_ENGINE_LIVE",
            "supervisor",
            f"pid {absence['engine']['pid']} still holds the control database",
        ))
    for funnel in absence["funnels"]:
        if funnel["live"]:
            blockers.append(_blocker(
                "DENIED_RESTORE_FUNNEL_LIVE", funnel["corpus_id"], str(funnel["reason"])))

    blockers.sort(key=lambda item: (item["code"], item["subject"]))
    absence["clear"] = not absence["engine"]["live"] and not any(
        funnel["live"] for funnel in absence["funnels"])
    applicable = not blockers
    control_source = rooted(targets.repo_root, control_snapshot)
    target_db = rooted(targets.repo_root, targets.target_db)
    plan: dict[str, Any] = {
        "operation": "db-restore",
        "action": "plan",
        "plan_version": PLAN_VERSION,
        "engine": {"schema_version": SCHEMA_VERSION, "migration_id": MIGRATION_ID},
        "backup_dir": rooted(targets.repo_root, backup_dir),
        "manifest_sha256": manifest_sha256,
        "target_db": target_db,
        "control": {
            "source": control_source,
            "sha256": control_check["expected_sha256"],
            "actual_sha256": control_check["actual_sha256"],
            "bytes": control_check["bytes"],
            "integrity": control_check["integrity"],
            "verified": control_check["verified"],
            "classification": (manifest.get("control") or {}).get("classification"),
        },
        "schema": schema,
        "process_absence": absence,
        "shards": dispositions,
        "specifications": specifications,
        "operations": _operations(control_source, target_db, dispositions, specifications) if applicable else [],
        "blockers": blockers,
        "applicable": applicable,
    }
    plan["plan_sha256"] = plan_sha256(plan)
    return plan


__all__ = ["PLAN_VERSION", "RestoreTargets", "plan_restore", "plan_sha256"]
