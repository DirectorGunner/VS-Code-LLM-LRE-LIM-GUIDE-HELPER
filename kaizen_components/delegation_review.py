"""Validate structured delegation reviews and their exact artifact evidence.

A caller names each output and each check's evidence as a {path, sha256} object. cite_reviews reads those files
before the receipt's transaction and bind_reviews records them inside it, so the stored review holds
{artifact_id, sha256} references, the shape every later check of the review reads.
"""

from __future__ import annotations

import re

from kaizen_components.verify.delegation_check_text import deny
from kaizen_components.verify.delegation_check_text import finding
from kaizen_components.verify.delegation_check_text import verdict
from .artifact_records import CitedFile, cited_file, record_file
from .configuration_settings import integer
from .denials import KaizenDenied
from .hashing import file_sha256, utc_text_hash
from .paths import resolve_user_path


OUTCOMES = frozenset({"passed", "failed", "skipped", "not_run"})
POSITIVE = frozenset({"VERIFIED_ACCEPTABLE", "ACCEPTABLE_WITH_CONCERNS"})
BINDING_FIELDS = ("kind", "format", "request_id", "request_hash", "result_id", "result_hash",
                  "source_manifest_hash", "plan_ids", "task_ids")
_HASH = re.compile(r"[0-9a-f]{64}\Z")


def _names(value, *, empty=False) -> bool:
    return (isinstance(value, list) and (empty or bool(value))
            and all(isinstance(item, str) and item.strip() == item and bool(item) for item in value)
            and len(set(value)) == len(value))


def validate_request_verification(metadata) -> None:
    """Validate the checklist when supplied without changing caller metadata."""
    if not isinstance(metadata, dict) or "verification" not in metadata:
        return
    specification = metadata["verification"]
    if (not isinstance(specification, dict)
            or ("required_checks" in specification and not _names(specification["required_checks"]))):
        deny("DENIED_DELEGATION_CHECKLIST_INVALID")


def required_checks(metadata) -> list[str]:
    validate_request_verification(metadata)
    return metadata.get("verification", {}).get("required_checks", [])


def _refs(value) -> bool:
    if not isinstance(value, list):
        return False
    seen = set()
    for item in value:
        if (not isinstance(item, dict) or set(item) != {"artifact_id", "sha256"}
                or not _names([item["artifact_id"]]) or not isinstance(item["sha256"], str)
                or _HASH.fullmatch(item["sha256"]) is None or item["artifact_id"] in seen):
            return False
        seen.add(item["artifact_id"])
    return True


def _path_refs(value) -> bool:
    """The form a caller cites review files in: {path, sha256} objects naming distinct paths, within the limit."""
    if not isinstance(value, list) or len(value) > integer("record_text.evidence_path_count_limit"):
        return False
    seen = set()
    for item in value:
        if (not isinstance(item, dict) or set(item) != {"path", "sha256"}
                or not _names([item["path"]]) or not isinstance(item["sha256"], str)
                or _HASH.fullmatch(item["sha256"]) is None or item["path"] in seen):
            return False
        seen.add(item["path"])
    return True


def cited_review_shape(review) -> None:
    """The review as a caller writes it, with every output and check evidence named by path."""
    review_shape(review, refs=_path_refs)


def _each_review(evidence: list, convert) -> list:
    """The evidence with every delegation review's outputs and check evidence converted reference list by list."""
    result = []
    for item in evidence:
        if isinstance(item, dict) and item.get("kind") == "delegation-review":
            item = dict(item, outputs=convert(item["outputs"]))
            if "checks" in item:
                item["checks"] = [dict(check, evidence=convert(check["evidence"])) for check in item["checks"]]
        result.append(item)
    return result


def cite_reviews(evidence: list) -> tuple[list, dict[tuple[str, str], CitedFile]]:
    """Read every file a caller's reviews name, before the write, refusing a missing file or a changed sha256.

    Returns the evidence with each reference in the stored path form, and the files read, keyed by path and sha256.
    """
    files: dict[tuple[str, str], CitedFile] = {}

    def cite(refs: list) -> list:
        cited = []
        for ref in refs:
            file = cited_file(ref["path"], field="review", expected=ref["sha256"])
            files[(file.path, file.sha256)] = file
            cited.append({"path": file.path, "sha256": file.sha256})
        return cited

    for item in evidence:
        if isinstance(item, dict) and item.get("kind") == "delegation-review":
            cited_review_shape(item)
    return _each_review(evidence, cite), files


def bind_reviews(conn, evidence: list, files: dict[tuple[str, str], CitedFile]) -> list:
    """Record each cited review file on the receipt's transaction, giving every reference its artifact id."""

    def bind(refs: list) -> list:
        return [{"artifact_id": record_file(conn, files[(ref["path"], ref["sha256"])], kind="evidence"),
                 "sha256": ref["sha256"]} for ref in refs]

    return _each_review(evidence, bind)


def review_shape(review, *, refs=_refs) -> None:
    """Binding and reference shapes are strict; omitted assessments remain incomplete."""
    required = {*BINDING_FIELDS, "outputs"}
    optional = {"checks", "scope_review", "requirements_review"}
    if not isinstance(review, dict) or not required <= set(review) or set(review) - required - optional:
        deny("DENIED_DELEGATION_REVIEW_INVALID")
    if review["kind"] != "delegation-review" or type(review["format"]) is not int or review["format"] != 1:
        deny("DENIED_DELEGATION_REVIEW_INVALID")
    for name in ("request_id", "result_id"):
        if not _names([review[name]]):
            deny("DENIED_DELEGATION_REVIEW_INVALID", field=name)
    for name in ("request_hash", "result_hash", "source_manifest_hash"):
        if not isinstance(review[name], str) or _HASH.fullmatch(review[name]) is None:
            deny("DENIED_DELEGATION_REVIEW_INVALID", field=name)
    if not _names(review["plan_ids"]) or not _names(review["task_ids"], empty=True) or not refs(review["outputs"]):
        deny("DENIED_DELEGATION_REVIEW_INVALID")
    checks = review.get("checks", [])
    if not isinstance(checks, list):
        deny("DENIED_DELEGATION_REVIEW_INVALID", field="checks")
    names = []
    for check in checks:
        if (not isinstance(check, dict) or set(check) != {"name", "outcome", "evidence"}
                or not _names([check["name"]]) or not isinstance(check["outcome"], str)
                or check["outcome"] not in OUTCOMES or not refs(check["evidence"])):
            deny("DENIED_DELEGATION_REVIEW_INVALID", field="checks")
        names.append(check["name"])
    if not _names(names, empty=True):
        deny("DENIED_DELEGATION_REVIEW_INVALID", field="checks")
    for name in ("scope_review", "requirements_review"):
        if name in review and (not isinstance(review[name], str) or review[name] not in OUTCOMES):
            deny("DENIED_DELEGATION_REVIEW_INVALID", field=name)


def binding_matches(review: dict, binding: dict) -> bool:
    for name in BINDING_FIELDS:
        if name in {"plan_ids", "task_ids"}:
            if set(review[name]) != set(binding[name]):
                return False
        elif review[name] != binding[name]:
            return False
    return True


def artifact_findings(conn, references: list[dict]) -> list[dict]:
    """Compare each typed reference with its registry identity and actual declared-path bytes."""
    problems = []
    for ref in references:
        artifact_id = ref["artifact_id"]
        row = conn.execute("SELECT path,sha256,body,content_hash FROM artifacts WHERE id=?", (artifact_id,)).fetchone()
        valid = False
        try:
            claimed = ref.get("sha256", row[1] if row is not None else None)
            if row is not None and isinstance(claimed, str) and _HASH.fullmatch(claimed) and row[1] == claimed:
                expected = utc_text_hash({"id": artifact_id, "path": row[0], "sha256": row[1], "body": row[2]})
                path = resolve_user_path(row[0], require_file=False)
                valid = expected == row[3] and path.is_file() and file_sha256(path) == claimed
        except (KaizenDenied, OSError, ValueError, TypeError):
            valid = False
        if not valid:
            problems.append(finding("DELEGATION_ARTIFACT_INTEGRITY", artifact_id=artifact_id))
    return problems


def proof_artifact_findings(conn, evidence: list, artifact_ids) -> list[dict]:
    """Recheck every selected proof artifact, while structured evidence alone supplies subject identity."""
    if not _names(artifact_ids, empty=True):
        return [finding("DELEGATION_ARTIFACT_INTEGRITY")]
    references = [{"artifact_id": artifact_id} for artifact_id in artifact_ids]
    for item in evidence:
        if not isinstance(item, dict) or "artifact_id" not in item:
            continue
        if (not _names([item["artifact_id"]]) or ("sha256" in item
                and (not isinstance(item["sha256"], str) or _HASH.fullmatch(item["sha256"]) is None))):
            return [finding("DELEGATION_ARTIFACT_INTEGRITY")]
        references.append(item)
    return artifact_findings(conn, references)


def assess_review(conn, review: dict, checklist: list[str]) -> list[dict]:
    problems = artifact_findings(conn, review["outputs"])
    checks = {check["name"]: check for check in review.get("checks", [])}
    for check in checks.values():
        problems.extend(artifact_findings(conn, check["evidence"]))
        if check["outcome"] == "failed":
            problems.append(finding("DELEGATION_CHECK_FAILED", check=check["name"]))
        elif check["outcome"] != "passed":
            problems.append(finding("DELEGATION_CHECK_INCOMPLETE", check=check["name"]))
    for name in checklist:
        if name not in checks:
            problems.append(finding("DELEGATION_CHECK_MISSING", check=name))
        elif not checks[name]["evidence"]:
            problems.append(finding("DELEGATION_CHECK_EVIDENCE_MISSING", check=name))
    for name in ("scope_review", "requirements_review"):
        state = review.get(name)
        if state == "failed":
            problems.append(finding("DELEGATION_REVIEW_FAILED", review=name))
        elif state != "passed":
            problems.append(finding("DELEGATION_REVIEW_INCOMPLETE", review=name))
    return problems


def conclusion_findings(conclusion: str, findings: list) -> list[dict]:
    if findings:
        return [finding("DELEGATION_PROOF_FINDINGS")]
    if conclusion in {"VERIFICATION_FAILED", "STRUCTURAL_REWORK_RECOMMENDED"}:
        return [finding("DELEGATION_PROOF_FAILED")]
    return [] if conclusion in POSITIVE else [finding("DELEGATION_PROOF_INCOMPLETE")]


def validate_review(conn, evidence, conclusion, findings) -> None:
    """Admit exact review bindings on the caller's transaction; acceptance must assess as passed."""
    from kaizen_components.verify.delegation_check import result_context

    selected = [item for item in evidence if isinstance(item, dict) and item.get("kind") == "delegation-review"]
    seen = set()
    for review in selected:
        review_shape(review)
        if review["result_id"] in seen:
            deny("DENIED_DELEGATION_REVIEW_INVALID", result_id=review["result_id"])
        seen.add(review["result_id"])
        context = result_context(conn, review["result_id"])
        if "binding" not in context or not binding_matches(review, context["binding"]):
            deny("DENIED_DELEGATION_REVIEW_BINDING", result_id=review["result_id"])
        assessed = assess_review(conn, review, context["required_checks"])
        bad_artifacts = [item for item in assessed if item["code"] == "DELEGATION_ARTIFACT_INTEGRITY"]
        if bad_artifacts:
            deny("DENIED_DELEGATION_REVIEW_EVIDENCE", artifact_id=bad_artifacts[0]["artifact_id"])
        if conclusion in POSITIVE and verdict(context["findings"] + assessed + conclusion_findings(conclusion, findings)) != "passed":
            deny("DENIED_DELEGATION_REVIEW_NOT_PASSED", result_id=review["result_id"])
