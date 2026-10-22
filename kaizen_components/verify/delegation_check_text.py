"""Replaceable remedies for delegation review admission and advisory checks."""

from typing import NoReturn

from kaizen_components.language_text import command, flag, word

from kaizen_components.denials import KaizenDenied


MESSAGES = {
    "DENIED_DELEGATION_RESULT_REQUIRED": 'runtime.verify.records.delegation_result_required',
    "DENIED_DELEGATION_CHECKLIST_INVALID": 'runtime.verify.records.delegation_checklist_action',
    "DENIED_DELEGATION_REVIEW_INVALID": 'runtime.verify.records.delegation_review_action',
    "DENIED_DELEGATION_REVIEW_BINDING": 'runtime.verify.records.delegation_binding_action',
    "DENIED_DELEGATION_REVIEW_EVIDENCE": 'runtime.verify.records.delegation_evidence_action',
    "DENIED_DELEGATION_REVIEW_NOT_PASSED": 'runtime.verify.records.delegation_not_passed',
}

FINDINGS = {
    "DELEGATION_PACKET_INTEGRITY": ("failed", 'runtime.verify.records.delegation_packet_integrity'),
    "DELEGATION_REQUEST_LINK": ("failed", 'runtime.verify.records.delegation_request_link'),
    "DELEGATION_SOURCES_UNVERIFIED": ("needs_review", 'runtime.verify.records.delegation_sources_unverified'),
    "DELEGATION_SOURCE_INTEGRITY": ("failed", 'runtime.verify.records.delegation_source_integrity'),
    "DELEGATION_CHECKLIST_MISSING": ("needs_review", 'runtime.verify.records.delegation_checklist_missing'),
    "DELEGATION_CHECKLIST_INVALID": ("failed", 'runtime.verify.records.delegation_checklist_invalid'),
    "DELEGATION_PROOF_MISSING": ("needs_review", 'runtime.verify.records.delegation_proof_missing'),
    "DELEGATION_PROOF_INTEGRITY": ("failed", 'runtime.verify.records.delegation_proof_integrity'),
    "DELEGATION_REVIEW_INVALID": ("failed", 'runtime.verify.records.delegation_review_invalid'),
    "DELEGATION_REVIEW_BINDING": ("failed", 'runtime.verify.records.delegation_review_binding'),
    "DELEGATION_ARTIFACT_INTEGRITY": ("failed", 'runtime.verify.records.delegation_artifact_integrity'),
    "DELEGATION_CHECK_MISSING": ("needs_review", 'runtime.verify.records.delegation_check_missing'),
    "DELEGATION_CHECK_INCOMPLETE": ("needs_review", 'runtime.verify.records.delegation_check_incomplete'),
    "DELEGATION_CHECK_FAILED": ("failed", 'runtime.verify.records.delegation_check_failed'),
    "DELEGATION_CHECK_EVIDENCE_MISSING": ("needs_review", 'runtime.verify.records.delegation_check_evidence'),
    "DELEGATION_REVIEW_INCOMPLETE": ("needs_review", 'runtime.verify.records.delegation_review_incomplete'),
    "DELEGATION_REVIEW_FAILED": ("failed", 'runtime.verify.records.delegation_review_failed'),
    "DELEGATION_PROOF_FINDINGS": ("failed", 'runtime.verify.records.delegation_proof_findings'),
    "DELEGATION_PROOF_FAILED": ("failed", 'runtime.verify.records.delegation_proof_failed'),
    "DELEGATION_PROOF_INCOMPLETE": ("needs_review", 'runtime.verify.records.delegation_proof_incomplete'),
}


_MESSAGE_ARGUMENTS = {'runtime.verify.records.delegation_binding_action': {'command_verify_delegation_check': ('command',
                                                                                          'verify',
                                                                                          'delegation',
                                                                                          'check')},
 'runtime.verify.records.delegation_proof_missing': {'command_verify_delegation_record': ('command',
                                                                                          'verify',
                                                                                          'delegation',
                                                                                          'record')},
 'runtime.verify.records.delegation_result_required': {'flag_id': ('flag', '--id')}}


def _remedy(key: str) -> str:
    arguments = {}
    for name, (kind, *tokens) in _MESSAGE_ARGUMENTS.get(key, {}).items():
        arguments[name] = flag(*tokens) if kind == 'flag' else command(*tokens)
    return word(key, **arguments)


def deny(code: str, **facts) -> NoReturn:
    raise KaizenDenied(code, {**facts, "required_action": _remedy(MESSAGES[code])}, exit_code=2)


def finding(code: str, **facts) -> dict:
    state, remedy = FINDINGS[code]
    return {"code": code, "verdict": state, "required_action": _remedy(remedy), **facts}


def verdict(findings: list[dict]) -> str:
    if any(item["verdict"] == "failed" for item in findings):
        return "failed"
    return "needs_review" if findings else "passed"
