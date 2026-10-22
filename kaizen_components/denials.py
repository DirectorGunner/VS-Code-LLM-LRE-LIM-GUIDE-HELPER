"""Define structured CLI denials."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class KaizenDenied(Exception):
    """Carry a denial code, JSON fields, and exit code while preserving Exception.args."""

    code: str
    fields: dict[str, Any]
    exit_code: int = 1

    def __post_init__(self) -> None:
        Exception.__init__(self, self.code)

    def payload(self) -> dict[str, Any]:
        """Return the JSON-emittable ``DENIED`` payload."""
        return {"status": "DENIED", "code": self.code, **self.fields}


def usage_denial(message: str, **fields: Any) -> KaizenDenied:
    """Build an exit-2 usage denial with an overridable resubmission remedy."""
    from kaizen_components.language_text import flag, word

    return KaizenDenied(
        "DENIED_USAGE",
        {"message": message, "required_action": fields.pop("required_action", word("runtime.savmi.usage.help", help=flag("--help"))), **fields},
        exit_code=2,
    )
