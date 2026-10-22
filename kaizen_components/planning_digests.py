"""The digest formula of program, plan and task revision chains and of the member manifest a program digest covers.

Callers read the stored rows and pass them in; nothing here reads or writes a store. Each chain recomputes every
revision in the order given, which is revision_number order, over the prior revision's recomputed digest, so one
chain serves both the check a return makes and the values a rehash writes.
"""

from __future__ import annotations

from typing import Any

from .plan_task_support import _TASK_FIELDS, _plan_hash, _task_hash
from .program_support import _PROGRAM_FIELDS, _member_manifest_hash, _program_hash

# The writer provenance every revision digest covers.
PROVENANCE = ("model_execution_id", "machine_id_hash", "creator_kind")


def _provenance(row: dict[str, Any]) -> dict[str, Any]:
    return {key: row[key] for key in PROVENANCE}


def task_chain(revisions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each task revision's previous_hash and content_hash, recomputed from its own row."""

    chain: list[dict[str, Any]] = []
    prior = None
    for row in revisions:
        digest = _task_hash(row["task_id"], row["id"], row["plan_id"], int(row["revision_number"]),
                            row["created_at"], {key: row[key] for key in _TASK_FIELDS}, prior, _provenance(row))
        chain.append({"content_hash": digest, "previous_hash": prior})
        prior = digest
    return chain


def plan_chain(revisions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each plan or research revision's previous_hash and content_hash. A row carries its digest fields as `fields`,
    with any archived columns already restored."""

    chain: list[dict[str, Any]] = []
    prior = None
    for row in revisions:
        digest = _plan_hash(row["plan_id"], row["id"], int(row["revision_number"]), row["created_at"], row["fields"],
                            prior, _provenance(row), owner_explicit=bool(row["owner_explicit"]))
        chain.append({"content_hash": digest, "previous_hash": prior})
        prior = digest
    return chain


def program_chain(revisions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each program revision's member_manifest_hash, previous_hash and content_hash. A row carries its members, each
    with the digest of the plan revision it pins."""

    chain: list[dict[str, Any]] = []
    prior = None
    for row in revisions:
        manifest = _member_manifest_hash(row["members"])
        digest = _program_hash(row["program_id"], row["id"], int(row["revision_number"]), row["created_at"],
                               {key: row[key] for key in _PROGRAM_FIELDS}, manifest, prior, _provenance(row))
        chain.append({"content_hash": digest, "member_manifest_hash": manifest, "previous_hash": prior})
        prior = digest
    return chain


__all__ = ["PROVENANCE", "plan_chain", "program_chain", "task_chain"]
