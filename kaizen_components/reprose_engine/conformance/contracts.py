"""Strict contracts the conformance steps share: sealed artifacts, refusals, JSON, bytes and physical lines.

Every artifact a step writes is sealed. Its kind, its schema version and the conformance implementation digest are
part of the bytes its digest covers, so an artifact another implementation made reads as stale to the steps
(``checked``). A deployment trusts the exact artifacts the owner approved by their digests (``sealed``), whichever
implementation made them. Each kind names its fields, and a missing or unknown field refuses.
"""

import base64
import hashlib
import json
import re
from typing import Any

from kaizen_components.paths import shown_error
from kaizen_components.json_text import json_text


class Failure(ValueError):
    """A refusal with a stable code and the detail behind it."""

    def __init__(self, code, detail):
        self.code, self.detail = code, detail
        super().__init__(f"{code}: {detail}")


def require(condition, code, detail):
    if not condition:
        raise Failure(code, detail)


def fields(value, required, optional=()):
    require(isinstance(value, dict), "contract", "Expected an object")
    missing = set(required) - value.keys()
    require(not missing, "contract", f"Missing: {sorted(missing)}")
    unknown = value.keys() - set(required) - set(optional)
    require(not unknown, "contract", f"Unknown fields: {sorted(unknown)}")


def canonical(value):
    return json_text(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


# The fields of each sealed artifact besides schema_version, kind, implementation and digest.
SHAPES = {
    # The source snapshot of one campaign's skill: every file of the source root with its role, bytes, blocks and
    # units, and the paths left out.
    "inventory": ("campaign_id", "skill", "root", "policy", "sources", "exclusions"),
    # The source-defect findings the audit step records over an inventory.
    "audit": ("inventory_digest", "findings"),
    # Imported files and captured URLs that content repairs may cite.
    "evidence_index": ("items",),
    # The operations the engine makes itself over an inventory: the removals and retirements of export residue, the
    # restructures of units over the line limit after the repairs, and the findings those restructures cite.
    "engine": ("inventory_digest", "removals", "retirements", "repairs", "findings"),
    # One model answer, after its shape was checked, for one batch of one round. A repair batch keeps the repairs its
    # checks accepted and lists each refused repair with the reason; a review batch keeps the fixes its checks
    # accepted, lists each refused fix with the reason and holds, by item ID, the digest of the operations each
    # decision was made on, so a later round carries an accepted decision over unchanged operations.
    "decompose": ("inventory_digest", "round", "batch", "sources", "answer"),
    "repair": ("inventory_digest", "round", "batch", "findings", "answer", "refused"),
    "review_batch": ("candidate_digest", "round", "batch", "items", "answer", "facts", "refused"),
    # What became of one review round's fixes: by item ID, each fix applied or refused with the reason.
    "review_fixes": ("candidate_digest", "round", "items"),
    # The assembled operations of one round.
    "proposal": ("inventory_digest", "round", "outputs", "areas", "repairs", "retirements", "removals", "profile"),
    # The rendered outputs, the map from every source file and unit to its outputs, and the review items.
    "candidate": ("inventory_digest", "proposal_digest", "outputs", "file_map", "required_reviews"),
    "verification": ("inventory_digest", "proposal_digest", "candidate_digest", "condition", "findings", "metrics",
                     "required_reviews"),
    # Every review decision of the latest round over one verified candidate.
    "review": ("verification_digest", "candidate_digest", "round", "decisions", "condition"),
    # The deploy tasks for one target root: each file's action, live hash and expected hash.
    "deploy_plan": ("candidate_digest", "review_digest", "target", "tasks"),
    # The deployment's per-file outcomes, the differences the final comparison of the target with the candidate found
    # besides the skipped files, and its condition.
    "deployment": ("plan_digest", "outcomes", "differences", "condition"),
}


def seal(kind: str, **data: Any) -> dict[str, Any]:
    """The artifact of one kind with its implementation digest and its own digest over everything else."""

    from .identity import current
    require(kind in SHAPES, "contract", f"Unknown artifact kind: {kind}")
    value: dict[str, Any] = dict(schema_version=1, kind=kind, implementation=current(), **data)
    fields(value, ("schema_version", "kind", "implementation", *SHAPES[kind]))
    value["digest"] = sha(canonical(value))
    return value


def sealed(value, kind):
    """The artifact itself when it has its kind's fields and its digest covers its bytes, whichever implementation
    made it."""

    require(kind in SHAPES, "contract", f"Unknown artifact kind: {kind}")
    require(isinstance(value, dict), "contract", "Artifact must be an object")
    fields(value, ("schema_version", "kind", "implementation", "digest", *SHAPES[kind]))
    require(value["schema_version"] == 1 and value["kind"] == kind, "contract", f"Expected a {kind} artifact")
    payload = {key: item for key, item in value.items() if key != "digest"}
    require(value["digest"] == sha(canonical(payload)), "artifact_digest", kind)
    return value


def checked(value, kind):
    """The artifact itself when it is sealed and the running implementation made it."""

    from .identity import current
    sealed(value, kind)
    require(value["implementation"] == current(), "stale", f"{kind} was made by another conformance implementation")
    return value


def encode(raw):
    return base64.b64encode(raw).decode("ascii")


def decode(value):
    try:
        return base64.b64decode(value, validate=True)
    except (ValueError, TypeError) as exc:
        raise Failure("encoding", shown_error(exc)) from exc


def text(raw):
    try:
        return raw.decode("utf-8-sig")
    except UnicodeError as exc:
        raise Failure("encoding", "Only UTF-8 input is supported") from exc


def lines(raw):
    """Physical lines: every line terminator ends one, and text after the last terminator is one more."""

    # A byte order mark is encoding metadata, not a physical line by itself.
    body = raw[3:] if raw.startswith(b"\xef\xbb\xbf") else raw
    return len(re.findall(rb"\r\n|\r|\n", body)) + int(bool(body) and not body.endswith((b"\r", b"\n")))


def lf(raw):
    """Text bytes as an output holds them: no byte order mark and LF line endings."""

    body = raw[3:] if raw.startswith(b"\xef\xbb\xbf") else raw
    return body.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def load_json(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "duplicate_key", key)
            result[key] = value
        return result
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique,
                      parse_constant=lambda v: (_ for _ in ()).throw(Failure("json_number", v)))


def policy(value):
    """The conformance policy: the one output profile and its physical-line limit."""

    fields(value, ("profile", "max_lines"))
    require(value["profile"] == "skill", "policy", "The skill profile is the only output profile")
    require(type(value["max_lines"]) is int and value["max_lines"] >= 8, "policy", "max_lines must be an integer >=8")
    return value
