"""Model contract: the three conformance roles, their instructions, their response schemas and the request bounds.

``repair`` declares layout, label and content repairs for one batch of source-defect findings, ``decompose`` places
one batch of a skill's units in files and areas and names the outputs whose first heading only repeats their path,
and ``review`` decides one batch of the review items verification cannot prove, each rejection with its fixes. A role's
instructions are a permanent English Markdown file in ``model_instructions/``, read once per process, so the
conformance implementation digest (``identity.current``) covers what every call is told. A request is the role's
instructions followed by the request object as canonical JSON, and one over ``REQUEST_BYTES`` refuses: a step
splits its work into batches of the sizes below and never truncates one. Each response schema is strict enough for
structured output, every property required and no other allowed, so metadata travels as ``{key, value}`` pairs. An
answer is checked against its role's schema on receipt and read as data: it names operations or decisions, which the
engine checks, and never commands.
"""

import copy
import functools
from pathlib import Path

from . import fixes, proposal, review
from .contracts import Failure, canonical, require

ROLES = ("decompose", "repair", "review")
INSTRUCTIONS = Path(__file__).with_name("model_instructions")
REQUEST_BYTES = 2 * 1024 * 1024
# The most source lines one decompose batch carries, findings one repair batch carries, and items and bytes of files
# and source pages one review batch carries. A reviewer reads every file of its batch against the whole pages it comes
# from, at the controller's effort, so a review batch stays small enough for one call to finish within the call time
# limit; an item whose file and pages alone pass the bytes has a batch of its own.
DECOMPOSE_LINES = 1500
REPAIR_FINDINGS = 25
REVIEW_ITEMS = 4
REVIEW_BYTES = 64 * 1024


def _object(properties):
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def _array(items):
    return {"type": "array", "items": items}


def _nullable(schema):
    return {"anyOf": [schema, {"type": "null"}]}


def _choice(values):
    return {"type": "string", "enum": list(values)}


def _bounded(bounds):
    return {"type": "string", "minLength": bounds[0], "maxLength": bounds[1]}


STRING = {"type": "string"}
PAIRS = _array(_object({"key": STRING, "value": STRING}))
PRODUCT_ROOT = _object({"path": STRING, "topic": STRING, "summary": STRING, "description": STRING, "metadata": PAIRS,
                        "documentation_url": _nullable(STRING)})
PROFILE = _object({"description": STRING, "metadata": PAIRS, "last_updated": STRING,
                   "documentation_url": _nullable(STRING),
                   "translations": _array(_object({"tag": STRING, "name": STRING})),
                   "product_roots": _array(PRODUCT_ROOT)})
FIX = _object({"kind": _choice(fixes.KINDS), "type": _nullable(_choice(fixes.EDIT_TYPES)),
                "target": _nullable(STRING), "before": _nullable(STRING), "after": _nullable(STRING),
                "path": _nullable(STRING), "summary": _nullable(STRING), "text": _nullable(STRING), "reason": STRING})
SCHEMAS = {
    "decompose": _object({
        "outputs": _array(_object({"path": STRING, "units": _array(STRING), "summary": _nullable(STRING)})),
        "areas": _array(_object({"path": STRING, "topic": STRING, "summary": STRING, "router": STRING})),
        "retirements": _array(_object({"target": STRING, "kind": _choice(proposal.RETIREMENT_KINDS),
                                       "reason": STRING})),
        "titles": _array(STRING),
        "profile": _nullable(PROFILE),
    }),
    "repair": _object({"repairs": _array(_object({
        "unit": STRING, "kind": _choice(proposal.MODEL_REPAIR_KINDS), "before": STRING, "after": STRING,
        "reason": STRING, "evidence": _array(STRING)}))}),
    "review": _object({"decisions": _array(_object({
        "id": STRING, "reviewer": _bounded(review.REVIEWER), "result": _choice(review.RESULTS),
        "evidence": _bounded(review.EVIDENCE), "fixes": _array(FIX)}))}),
}


def response_schema(role, request=None):
    """Constrain a decomposition response to its owned retirement targets and requested profile shape."""

    require(role in ROLES, "model_role", str(role))
    schema = copy.deepcopy(SCHEMAS[role])
    if role != "decompose" or request is None:
        return schema
    properties = schema["properties"]
    if "sources" in request:
        targets = list(dict.fromkeys(target for source in request["sources"]
                                     for target in [source["path"], *(unit["id"] for unit in source["units"])]))
        require(bool(targets), "model_request", "a decomposition batch owns at least one source")
        properties["retirements"]["items"]["properties"]["target"] = _choice(targets)
    if "profile" in request:
        properties["profile"] = copy.deepcopy(PROFILE) if request["profile"] is not None else {"type": "null"}
    return schema


@functools.lru_cache(maxsize=None)
def instructions(role):
    """One role's instructions, read once per process."""

    require(role in ROLES, "model_role", str(role))
    return (INSTRUCTIONS / f"{role}.md").read_text(encoding="utf-8")


def prompt(role, request):
    """One role's instructions followed by its request object as canonical JSON, refused over ``REQUEST_BYTES``."""

    text = f"{instructions(role)}\n## Request\n\n{canonical(request).decode('utf-8')}\n"
    size = len(text.encode("utf-8"))
    require(size <= REQUEST_BYTES, "model_request_limit", f"a {role} request of {size} bytes is over {REQUEST_BYTES}")
    return text


def _check(schema, value, where):
    """Refuse ``model_answer`` unless a value has the form its schema describes."""

    if "anyOf" in schema:
        for option in schema["anyOf"]:
            try:
                _check(option, value, where)
                return
            except Failure:
                continue
        raise Failure("model_answer", f"{where} has none of its forms")
    kind = schema["type"]
    if kind == "null":
        require(value is None, "model_answer", f"{where} is null")
    elif kind == "object":
        require(isinstance(value, dict) and set(value) == set(schema["required"]), "model_answer",
                f"{where} holds exactly {', '.join(schema['required'])}")
        for key in schema["required"]:
            _check(schema["properties"][key], value[key], f"{where}.{key}")
    elif kind == "array":
        require(isinstance(value, list), "model_answer", f"{where} is a list")
        for index, item in enumerate(value):
            _check(schema["items"], item, f"{where}[{index}]")
    else:
        require(isinstance(value, str), "model_answer", f"{where} is text")
        if "enum" in schema:
            require(value in schema["enum"], "model_answer", f"{where} is one of {', '.join(schema['enum'])}")
        if "minLength" in schema:
            require(schema["minLength"] <= len(value) <= schema["maxLength"], "model_answer",
                    f"{where} holds {schema['minLength']} to {schema['maxLength']} characters")


def _mapping(pairs, where):
    """``{key, value}`` pairs as a mapping, refused with a repeated key."""

    mapping = {}
    for pair in pairs:
        require(pair["key"] not in mapping, "model_answer", f"{where} repeats {pair['key']}")
        mapping[pair["key"]] = pair["value"]
    return mapping


def answer(role, value, *, request=None):
    """An answer checked against its role's schema on receipt, with metadata pairs read into mappings: the batch's
    operations and profile values for ``decompose``, its repairs for ``repair`` and its decisions for ``review``."""

    require(role in ROLES, "model_role", str(role))
    _check(response_schema(role, request), value, role)
    profile = value["profile"] if role == "decompose" else None
    if profile is None:
        return value
    roots = [dict(item, metadata=_mapping(item["metadata"], f"{role}.profile.product_roots[{index}].metadata"))
             for index, item in enumerate(profile["product_roots"])]
    return dict(value, profile=dict(profile, metadata=_mapping(profile["metadata"], f"{role}.profile.metadata"),
                                    product_roots=roots))
