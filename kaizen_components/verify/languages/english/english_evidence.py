# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English text of the verify family for domain-owned evidence and blocker investigations."""

PACK: dict[str, str] = {
    'evidence.field.candidate_id': 'the staged source candidate identifier',
    'evidence.field.evidence_paths': 'repository paths of the files the decision rests on, each read, hashed and recorded when the receipt is written',
    'evidence.field.conclusion': 'the evidence decision; EVIDENCE_RECORDED when omitted',
    'evidence.field.object_key': "the candidate's destination key",
    'evidence.field.object_sha256': 'the exact candidate object hash',
    'evidence.field.remedies': 'actions addressing the findings',
    'evidence.field.review': 'the exact structured delegation-review object with assignment and evidence bindings',
    'evidence.field.to_store_id': 'the intended content-store identifier',
    'evidence.field.research_evidence': 'nonempty source references or structured research evidence; required unless evidence_paths is nonempty',
    'evidence.research.required': 'supply nonempty research evidence or evidence_paths',
}
