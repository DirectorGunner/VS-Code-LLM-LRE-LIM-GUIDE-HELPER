"""Replaceable denial remedies and storage messages for blocker evaluations."""

from typing import NoReturn

from kaizen_components.language_text import word

from .denials import KaizenDenied


MESSAGES = {
    "DENIED_RECORD_NOT_FOUND": 'runtime.improve.blocker_evaluation.record_missing',
    "DENIED_BLOCKER_EVALUATION_BINDING": (
        'runtime.improve.blocker_evaluation.binding'
    ),
    "DENIED_BLOCKER_EVALUATION_INTEGRITY": 'runtime.improve.blocker_evaluation.integrity',
    "DENIED_BLOCKER_EVALUATION_REQUIRED": 'runtime.improve.blocker_evaluation.required',
    "DENIED_BLOCKER_EVALUATION_REFERENCES": (
        'runtime.improve.blocker_evaluation.references'
    ),
    "DENIED_BLOCKER_EVALUATION_SUBJECT": 'runtime.improve.blocker_evaluation.subject',
    "DENIED_BLOCKER_EVALUATION_EVIDENCE": 'runtime.improve.blocker_evaluation.evidence',
}
STORAGE_MESSAGES = {"immutable": "blocker evaluation evidence is append-only"}


def deny(code: str, **facts) -> NoReturn:
    raise KaizenDenied(code, {**facts, "required_action": word(MESSAGES[code])}, exit_code=2)
