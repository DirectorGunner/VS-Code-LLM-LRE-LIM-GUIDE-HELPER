"""Shared CLI input contract types."""

from __future__ import annotations

from dataclasses import dataclass



Field = tuple[str, str]


@dataclass(frozen=True)
class LeafInputs:
    """One leaf's body contract: the fields that must be present, and the fields that may be.

    `record_type` names the record schema this leaf's write path validates, and is set only where
    that call chain was read and confirmed. It stays empty where a required field of that record
    reaches the writer some other way, by the identifier, by the verb, or by the writer's own default,
    because the leaf is then right to leave it out of the body and the two declarations do not
    compare. An empty value is a gap to be filled by reading, never an assertion that no record
    is written.
    """

    required: tuple[Field, ...] = ()
    optional: tuple[Field, ...] = ()
    record_type: str = ""
    modes: str = ""  # Catalogue key describing conditionally required payload combinations.
