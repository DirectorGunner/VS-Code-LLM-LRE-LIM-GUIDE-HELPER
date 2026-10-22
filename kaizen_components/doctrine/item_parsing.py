"""Item primitives shared by the rule itemization and the definition itemization.

Both itemizations hash normalized prose for approval and resolve the same review status
from metadata. The fixed setup adapter also uses HTML attribute primitives.
Whatever only one itemization needs lives in
`rule_itemizer` or `definition_itemizer` instead. Import-time pure: nothing here reads a file.
"""

from __future__ import annotations

from kaizen_components import message_display as display
from kaizen_components.denial_display import attach_denial

import hashlib
import re
from typing import Any

from ..denials import KaizenDenied


# Definition DECLARATIONS may carry DIC, KAI, or EXT ids (EXTENSION_reference.md declares its
# vocabulary in the EXT family); definition REFERENCE tokens inside rule bodies stay DIC/KAI;
# an EXT token in a rule body is a rule citation, never a definition reference.
_DIC_ID_PATTERN = r"(?:DIC|KAI|EXT)-\d{3}"

_LI_ELEMENT_RE = re.compile(
    r"<li\b(?P<attrs>[^>]*)>(?P<body>.*?)</li>", re.DOTALL | re.IGNORECASE
)
_ANCHOR_TAG_RE = re.compile(
    r"\s*<a\b(?P<attrs>[^>]*)>(?P<body>.*?)</a>", re.DOTALL | re.IGNORECASE
)
_ID_ATTR_RE = re.compile(
    r"\bid\s*=\s*(?:\"(?P<double>[^\"]*)\"|'(?P<single>[^']*)'|(?P<bare>[^\s>]+))",
    re.DOTALL | re.IGNORECASE,
)
_CLASS_ATTR_RE = re.compile(
    r"\bclass\s*=\s*(?:\"(?P<double>[^\"]*)\"|'(?P<single>[^']*)'|(?P<bare>[^\s>]+))",
    re.DOTALL | re.IGNORECASE,
)

_STATUS_ATTR_RE = re.compile(r'\sstatus="(?P<value>[^"]*)"(?=\s|$)')
_STATUS_NAME_RE = re.compile(r"(?<![\w-])status\s*=", re.IGNORECASE)
_APPROVED_SHA_ATTR_RE = re.compile(r'\sapproved-sha256="(?P<value>[^"]*)"(?=\s|$)')
_APPROVED_SHA_NAME_RE = re.compile(r"(?<![\w-])approved-sha256\s*=", re.IGNORECASE)
_DIC_TOKEN_RE = re.compile(r"(?<![A-Z0-9-])(?:DIC|KAI)-[A-Z0-9]+(?![A-Z0-9-])")
_DIC_EXACT_RE = re.compile(rf"^{_DIC_ID_PATTERN}$")

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")

# Doctrine review status. Rule and definition items carry `status` plus
# `approved-sha256`; a missing status parses as in-review, approval never arrives by
# omission, and a hash mismatch downgrades to in-review with a recorded finding.
# KS is unconditionally exempt (the six KS entries are
# required framework information, always approved, never disableable) and INS follows
# the same exemption as an executable default (setup/SETUP.md is the owner's applied
# instruction set; defaulting INS to in-review would silently switch off its
# served rules).
_REVIEW_STATUSES = ("approved", "in-review", "disabled")
_STATUS_EXEMPT_FAMILIES = frozenset({"INS", "KS"})


def _projection_denial(code, fields, *, exit_code):
    action = fields["required_action"]
    canonical = action.canonical if isinstance(action, display.Message) else action
    return attach_denial(KaizenDenied(code, {**fields, "required_action": canonical}, exit_code=exit_code),
                         required_action=action)


def _own_text_sha256(text: str) -> str:
    """The approval-hash extraction rule: the item's own flattened normative text.

    For a rule this is exactly the flattened rule body; for a definition it is the
    flattened term, one newline, and the flattened definition text. UTF-8, lowercase hex.
    """

    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _status_attributes(
    attrs: str | dict[str, str], *, item_id: str, source_doc: str
) -> tuple[str | None, str | None]:
    """Extract optional canonical status and approved-sha256 attributes, refusing malformed ones."""
    if isinstance(attrs, dict):
        status, sha = attrs.get("status"), attrs.get("approved-sha256")
        return (status.strip() if status is not None else None,
                sha.strip().lower() if sha is not None else None)
    for pattern, name_pattern, name in (
        (_STATUS_ATTR_RE, _STATUS_NAME_RE, "status"),
        (_APPROVED_SHA_ATTR_RE, _APPROVED_SHA_NAME_RE, "approved-sha256"),
    ):
        if len(tuple(name_pattern.finditer(attrs))) != len(tuple(pattern.finditer(attrs))) \
                or len(tuple(pattern.finditer(attrs))) > 1:
            raise _projection_denial(
                "DENIED_DOCTRINE_STATUS_INVALID",
                {
                    "item_id": item_id,
                    "source_doc": source_doc,
                    "attribute": name,
                    "required_action": display.text('core.manage.projection_messages.attributes.syntax', name=display.capture(name)),
                },
                exit_code=2,
            )
    status_match = _STATUS_ATTR_RE.search(attrs)
    sha_match = _APPROVED_SHA_ATTR_RE.search(attrs)
    return (
        status_match.group("value").strip() if status_match else None,
        sha_match.group("value").strip().lower() if sha_match else None,
    )


def _review_status(
    family: str,
    attrs: str | dict[str, str],
    own_text_sha: str,
    *,
    item_id: str,
    source_doc: str,
    findings: list[dict[str, Any]],
) -> str:
    """Resolve one item's review status, downgrading unverifiable approvals."""
    declared, approved_sha = _status_attributes(
        attrs, item_id=item_id, source_doc=source_doc
    )
    if family in _STATUS_EXEMPT_FAMILIES:
        if declared is not None or approved_sha is not None:
            findings.append({
                "kind": "parse-anomaly",
                "rule_id": item_id,
                "source_doc": source_doc,
                "detail": (
                    f"status attribute attempted on exempt family {family}; the entry is "
                    "unconditionally approved and the attribute was refused"
                ),
            })
        return "approved"
    if declared is None:
        declared = "in-review"
    if declared not in _REVIEW_STATUSES:
        raise KaizenDenied(
            "DENIED_DOCTRINE_STATUS_INVALID",
            {
                "item_id": item_id,
                "source_doc": source_doc,
                "status": declared,
                "allowed": list(_REVIEW_STATUSES),
            },
            exit_code=2,
        )
    if declared != "approved":
        return declared
    if approved_sha is None:
        findings.append({
            "kind": "parse-anomaly",
            "rule_id": item_id,
            "source_doc": source_doc,
            "detail": "approved item carries no approved-sha256; downgraded to in-review",
        })
        return "in-review"
    if approved_sha != own_text_sha:
        findings.append({
            "kind": "parse-anomaly",
            "rule_id": item_id,
            "source_doc": source_doc,
            "detail": (
                "approved-sha256 does not match the normalized item text; "
                "the item is downgraded to in-review"
            ),
        })
        return "in-review"
    return "approved"


def _flatten(fragment: str) -> str:
    return _WS_RE.sub(" ", _TAG_RE.sub("", fragment)).strip()


def _definition_references(text: str, *, owner_id: str, source_doc: str) -> tuple[str, ...]:
    """Return visible DIC references in source order and reject noncanonical DIC tokens."""
    references: list[str] = []
    for match in _DIC_TOKEN_RE.finditer(text):
        token = match.group(0)
        if _DIC_EXACT_RE.fullmatch(token) is None:
            raise _projection_denial(
                "DENIED_DOCTRINE_DEFINITION_REFERENCE",
                {
                    "owner_id": owner_id,
                    "source_doc": source_doc,
                    "definition_id": token,
                    "reason": "noncanonical-definition-identifier",
                    "required_action": display.text('core.manage.projection_messages.attributes.reference'),
                },
                exit_code=2,
            )
        references.append(token)
    return tuple(references)


def _attribute_value(match: re.Match[str]) -> str:
    return next(
        value
        for value in (match.group("double"), match.group("single"), match.group("bare"))
        if value is not None
    )
