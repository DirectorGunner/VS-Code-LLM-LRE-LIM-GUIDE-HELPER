"""Shared helpers of the catalogue validation tests: the failure the validator raises and a merged validation call."""

from __future__ import annotations

from kaizen_components.savmi import catalogue, contract
from kaizen_components.savmi.catalogue import validation


class ValidationFailure(Exception):
    def __init__(self, reason, fields):
        super().__init__(reason)
        self.reason = reason
        self.fields = fields


def fail(reason, **fields):
    raise ValidationFailure(reason, fields)


def validate(overrides=None, *, reference=None, **domains):
    reference = catalogue.ENGLISH_PACK if reference is None else reference
    defaults = {"families": contract.FAMILIES, "areas": contract.AREAS,
                "verbs": contract.VERBS, "leaves": contract.LEAVES}
    defaults.update(domains)
    return validation.validate_merged(dict(reference) | (overrides or {}), reference, fail=fail, **defaults)
