"""Keep every rejected candidate beside the findings that rejected it.

A lane that fails deletes its attempt bytes, so without this record the text the verifier
refused is gone the moment the refusal lands, and a verifier change can only be judged by
running the model again. One record per distinct candidate, written under the campaign's
report root, is what lets rejection_replay re-verify the whole rejected population offline.
"""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from typing import Any
from typing import Iterable
from typing import Mapping
from typing import Sequence

from . import rejection_reader
from . import rejection_summary
from ..campaign import submission
from ..campaign.configuration import Campaign
from ..campaign.configuration import PipelineError
from ..campaign.configuration import VerificationRejected
from ..serialization import canonical_bytes
from ..serialization import utc_now

REJECTED_DIRECTORY = "rejected"
RECORD_KIND = "reprose-rejected-candidate"
LEGACY_SCHEMA_VERSION = 1
AUTHENTICATED_SCHEMA_V2 = 2
SCHEMA_VERSION = 3
STAGES = ("prelint", "verifier", "fidelity")
ENVELOPE_KIND = "reprose-rejection-context"
ENVELOPE_VERSION = 1
_HASH_CHARS = frozenset("0123456789abcdef")
_COMMON_RECORD_FIELDS = frozenset(
    {
        "schema_version", "kind", "rel", "stage", "attempt_count", "worker_id",
        "owner_id", "execution_id", "recorded_at", "tool_hashes",
        "candidate_sha256", "findings", "rejection", "spans",
        "patches",
    }
)
_V2_RECORD_FIELDS = _COMMON_RECORD_FIELDS | {"rendered"}
_V2_FIELDS = _V2_RECORD_FIELDS | {"record_sha256"}
_V3_FIELDS = _COMMON_RECORD_FIELDS | {"record_sha256"}
_MAX_GUIDANCE_TEXT = 4096
_ENVELOPE_V1_FIELDS = frozenset(
    {"schema_version", "kind", "stage", "previous_patches", "findings", "guidance"}
)
_GUIDANCE_V1_FIELDS = frozenset({"family", "finding_codes", "instruction"})
_GUIDANCE_V1_FAMILIES = frozenset(
    {
        "critical-token", "overlap", "meaning", "structure", "filler", "identity",
        "coverage", "deterministic",
    }
)
_FINDING_NAMESPACES = frozenset({"FID"})


_GUIDANCE = {
    "critical-token": (
        "Restore every protected token in its source count and relative order; use the finding "
        "details as the exact lost, added, or reordered token list."
    ),
    "overlap": (
        "Rebuild the reported shared run structurally; keep protected tokens but change clause "
        "order, subject, and connective prose."
    ),
    "meaning": (
        "Match the source's exact negation, modality, qualification, number, direction, and "
        "conditions identified by the finding."
    ),
    "structure": (
        "Restore the exact Markdown, encoding, render, or immutable structure named by the "
        "finding without changing unrelated prose."
    ),
    "filler": (
        "Remove the reported repetition or low-diversity sequence while preserving the source "
        "meaning and protected tokens."
    ),
    "identity": (
        "Produce a substantive prose rewrite for the named span; do not return the source or an "
        "empty replacement."
    ),
    "coverage": (
        "Return exactly one ordered patch for every span requested by this repair and no patch "
        "for any other span."
    ),
    "deterministic": (
        "Correct only the deterministic defect described by the finding and preserve every "
        "unreported property."
    ),
}


def _finding_family(code: str) -> str:
    upper = code.upper()
    namespace, separator, local = upper.partition(":")
    if separator and namespace in _FINDING_NAMESPACES and local:
        upper = local
    if "CRITICAL_TOKEN" in upper or upper == "NUMBER_CHANGED":
        return "critical-token"
    if "VERBATIM" in upper:
        return "overlap"
    if upper.startswith(("MODALITY_", "NEGATION_", "FIDELITY_")) or "DEFAULT_CONCEPT" in upper:
        return "meaning"
    if upper.startswith("ORG_PATCH_") or "REQUIRED_SPAN" in upper:
        return "coverage"
    if (
        upper.startswith(("MD_", "ENC_"))
        or "RENDER" in upper
        or "IMMUTABLE" in upper
        or "FUNCTIONAL" in upper
        or "MULTILINE" in upper
        or "PROSE_PARENTHESIS" in upper
        or "PUBLICATION_MARKER" in upper
    ):
        return "structure"
    if "REPEAT" in upper or "FILLER" in upper or "DIVERSITY" in upper:
        return "filler"
    if "NOOP" in upper or "EMPTY" in upper:
        return "identity"
    return "deterministic"


def rejection_envelope(
    *,
    stage: str,
    patches: Sequence[Mapping[str, Any]],
    findings: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Build the lossless repair context while keeping guidance finding-specific."""

    if stage not in STAGES:
        raise PipelineError(f"rejection stage must be one of {STAGES}: {stage!r}")
    if not findings:
        raise PipelineError("authenticated rejection requires structured findings")
    raw_findings: list[dict[str, Any]] = []
    for item in findings:
        if not isinstance(item, Mapping):
            raise PipelineError("each structured rejection finding must be an object")
        code = item.get("code")
        if not rejection_summary.is_printable_machine_code(code):
            raise PipelineError(
                "each structured rejection finding needs a bounded code with "
                "printable machine characters"
            )
        raw_findings.append(dict(item))
    families: dict[str, list[str]] = {}
    for item in raw_findings:
        code = str(item.get("code") or "REJECT")
        families.setdefault(_finding_family(code), []).append(code)
    guidance = [
        {
            "family": family,
            "finding_codes": list(dict.fromkeys(codes)),
            "instruction": _GUIDANCE[family],
        }
        for family, codes in families.items()
    ]
    return {
        "schema_version": ENVELOPE_VERSION,
        "kind": ENVELOPE_KIND,
        "stage": stage,
        "previous_patches": [dict(patch) for patch in patches],
        "findings": raw_findings,
        "guidance": guidance,
    }


def structured_rejection_findings(exc: VerificationRejected) -> list[dict[str, Any]]:
    """Return every verifier finding, preserving bare blocking codes as rows."""

    return list(exc.findings) or [
        {"code": code, "message": ""} for code in exc.blocking_codes
    ]


def rejected_directory(campaign: Campaign) -> Path:
    return campaign.report_root / REJECTED_DIRECTORY


def _digest(value: Any) -> bool:
    return (
        type(value) is str
        and len(value) == 64
        and all(character in _HASH_CHARS for character in value)
    )


def _envelope_problem(
    envelope: Any,
    *,
    stage: str,
    patches: Sequence[Mapping[str, Any]],
    findings: Sequence[Mapping[str, Any]],
) -> str:
    """Validate the frozen v1 shape while retaining its authenticated historical wording."""

    if not isinstance(envelope, Mapping) or set(envelope) != _ENVELOPE_V1_FIELDS:
        return "authenticated record rejection envelope schema is invalid"
    if (
        type(envelope.get("schema_version")) is not int
        or envelope.get("schema_version") != 1
        or envelope.get("kind") != ENVELOPE_KIND
    ):
        return "authenticated record rejection envelope version is invalid"
    if envelope.get("stage") != stage:
        return "authenticated record rejection envelope stage is invalid"
    if (
        envelope.get("previous_patches") != list(patches)
        or envelope.get("findings") != list(findings)
    ):
        return "authenticated record rejection envelope linkage is invalid"
    guidance = envelope.get("guidance")
    if not isinstance(guidance, list) or not guidance:
        return "authenticated record rejection guidance is invalid"
    presented: dict[str, set[str]] = {}
    for row in guidance:
        if not isinstance(row, Mapping) or set(row) != _GUIDANCE_V1_FIELDS:
            return "authenticated record rejection guidance is invalid"
        family = row.get("family")
        codes = row.get("finding_codes")
        instruction = row.get("instruction")
        if (
            type(family) is not str
            or family not in _GUIDANCE_V1_FAMILIES
            or not isinstance(codes, list)
            or not codes
            or not all(
                rejection_summary.is_printable_machine_code(code) for code in codes
            )
            or len(set(codes)) != len(codes)
            or type(instruction) is not str
            or not instruction
            or len(instruction) > _MAX_GUIDANCE_TEXT
        ):
            return "authenticated record rejection guidance is invalid"
        if family in presented:
            return "authenticated record rejection guidance is invalid"
        presented[family] = set(codes)
    expected: dict[str, set[str]] = {}
    for finding in findings:
        code = str(finding["code"])
        expected.setdefault(_finding_family(code), set()).add(code)
    if presented != expected:
        return "authenticated record rejection guidance family linkage is invalid"
    return ""


def _record_problem(value: Any, path: Path) -> str:
    if not isinstance(value, Mapping):
        return "record is not an object"
    version = value.get("schema_version")
    if type(version) is not int or value.get("kind") != RECORD_KIND or version not in {
        LEGACY_SCHEMA_VERSION, AUTHENTICATED_SCHEMA_V2, SCHEMA_VERSION
    }:
        return "record kind or schema_version is invalid"
    if not isinstance(value.get("rel"), str) or not value.get("rel"):
        return "record rel is invalid"
    if value.get("stage") not in STAGES:
        return "record stage is invalid"
    for field in ("patches", "spans", "findings"):
        rows = value.get(field)
        if not isinstance(rows, list):
            return f"record {field} is not an array"
        if not all(isinstance(row, Mapping) for row in rows):
            return f"record {field} contains a non-object row"
    if version in {LEGACY_SCHEMA_VERSION, AUTHENTICATED_SCHEMA_V2}:
        rendered = value.get("rendered")
        if not isinstance(rendered, list) or not all(
            isinstance(row, str) for row in rendered
        ):
            return "record rendered contains a non-string row"
    if any(
        not rejection_summary.is_printable_machine_code(row.get("code"))
        for row in value["findings"]
    ):
        return (
            "legacy record finding code is invalid"
            if version == LEGACY_SCHEMA_VERSION
            else "authenticated record finding code is invalid"
        )
    if version == LEGACY_SCHEMA_VERSION:
        return ""
    expected_fields = _V2_FIELDS if version == AUTHENTICATED_SCHEMA_V2 else _V3_FIELDS
    if set(value) != expected_fields:
        return "authenticated record fields are invalid"
    if not value["findings"]:
        return "authenticated record findings are empty"
    if type(value.get("attempt_count")) is not int or value["attempt_count"] < 0:
        return "authenticated record attempt_count is invalid"
    if not all(type(value.get(field)) is str for field in (
        "worker_id", "owner_id", "execution_id", "recorded_at"
    )):
        return "authenticated record identity fields are invalid"
    tools = value.get("tool_hashes")
    if not isinstance(tools, Mapping) or set(tools) != {"parser", "verifier"} or not all(
        _digest(item) for item in tools.values()
    ):
        return "authenticated record tool_hashes are invalid"
    candidate = sha256(canonical_bytes({"patches": value["patches"]})).hexdigest()
    if value.get("candidate_sha256") != candidate:
        return "authenticated record candidate digest is invalid"
    envelope_problem = _envelope_problem(
        value.get("rejection"),
        stage=value["stage"],
        patches=value["patches"],
        findings=value["findings"],
    )
    if envelope_problem:
        return envelope_problem
    digest_fields = (
        _V2_RECORD_FIELDS
        if version == AUTHENTICATED_SCHEMA_V2
        else _COMMON_RECORD_FIELDS
    )
    body = {field: value[field] for field in digest_fields}
    record_digest = sha256(canonical_bytes(body)).hexdigest()
    if value.get("record_sha256") != record_digest:
        return "authenticated record digest is invalid"
    expected_name = (
        f"{sha256(value['rel'].encode('utf-8')).hexdigest()}."
        f"{candidate[:16]}.{record_digest}.json"
    )
    if path.name != expected_name:
        return "authenticated record filename is invalid"
    return ""


def retain(
    campaign: Campaign,
    *,
    rel: str,
    patches: Sequence[Mapping[str, Any]],
    spans: Sequence[Mapping[str, Any]],
    stage: str,
    findings: Sequence[Mapping[str, Any]] = (),
    attempt_count: int = 0,
    worker_id: str = "",
    owner_id: str = "",
    execution_id: str = "",
) -> Path:
    """Write one content-addressed rejection occurrence for later replay."""

    if stage not in STAGES:
        raise PipelineError(f"rejection stage must be one of {STAGES}: {stage!r}")
    if not findings:
        raise PipelineError("authenticated rejection findings must not be empty")
    patch_rows = [dict(patch) for patch in patches]
    candidate_digest = sha256(canonical_bytes({"patches": patch_rows})).hexdigest()
    envelope = rejection_envelope(stage=stage, patches=patch_rows, findings=findings)
    record: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "kind": RECORD_KIND,
        "rel": rel,
        "stage": stage,
        "attempt_count": int(attempt_count),
        "worker_id": worker_id,
        "owner_id": owner_id,
        "execution_id": execution_id,
        "recorded_at": utc_now(),
        "tool_hashes": dict(campaign.tool_hashes),
        "candidate_sha256": candidate_digest,
        "findings": [dict(item) for item in findings],
        "rejection": envelope,
        # The span texts the candidate answered, kept so prelint can be replayed without the
        # packet, which the scheduler prunes on its own schedule.
        "spans": [
            {"span_id": str(span.get("span_id")), "text": str(span.get("text", ""))}
            for span in spans
        ],
        "patches": patch_rows,
    }
    record_digest = sha256(canonical_bytes(record)).hexdigest()
    record["record_sha256"] = record_digest
    name = (
        f"{sha256(rel.encode('utf-8')).hexdigest()}."
        f"{candidate_digest[:16]}.{record_digest}.json"
    )
    return submission._write_report(campaign, f"{REJECTED_DIRECTORY}/{name}", record)


def read_records(
    campaign: Campaign,
    *,
    rels: Iterable[str] | None = None,
    issues: list[dict[str, str]] | None = None,
) -> list[dict[str, Any]]:
    """Return every retained rejection, oldest first, optionally limited to some rels."""

    wanted = None if rels is None else frozenset(rels)
    records: list[dict[str, Any]] = []
    values, read_issues = rejection_reader.read_record_values(
        campaign, REJECTED_DIRECTORY
    )
    if issues is not None:
        issues.extend(read_issues)
    for path, value in values:
        problem = _record_problem(value, path)
        if problem:
            if issues is not None:
                issues.append(
                    {
                        "record_path": str(path),
                        "error": problem,
                    }
                )
            continue
        if wanted is not None and value.get("rel") not in wanted:
            continue
        record = dict(value)
        authenticated = record["schema_version"] in {
            AUTHENTICATED_SCHEMA_V2, SCHEMA_VERSION
        }
        record["authenticated"] = authenticated
        record["evidence_status"] = (
            f"authenticated-v{record['schema_version']}"
            if authenticated
            else "legacy-v1-unauthenticated"
        )
        record["record_path"] = str(path)
        records.append(record)
    records.sort(key=lambda row: (str(row.get("recorded_at", "")), row["record_path"]))
    return records
