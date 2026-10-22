# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English text of the improve family for domain-owned evidence and blocker investigations."""

PACK: dict[str, str] = {
    'evidence.field.blocker_id': 'the codebase blocker this investigation concerns',
    'evidence.field.category': 'the lab case category',
    'evidence.field.evidence': 'evidence files as path and sha256 objects, each read, checked and recorded when the investigation is written',
    'evidence.field.expected_event_id': 'the exact current blocker event; stale occurrences are refused',
    'evidence.field.expected_json': "a JSON-encoded string describing the lab case's expected behavior",
    'evidence.field.limitations': 'what the evidence does not establish',
    'evidence.field.method': 'the checks and reasoning used to investigate the condition',
    'evidence.field.observations': 'what the investigation observed, including incomplete attempts',
    'evidence.field.path': 'the fixture path',
    'evidence.field.previous_evaluation_id': 'an earlier investigation of the same blocker',
    'evidence.field.question': 'the blocking condition or clearance criterion being investigated',
    'evidence.field.scope': 'the case scope',
    'evidence.field.status': 'the case state',
    'evidence.field.subjects': 'tested subjects as path and sha256 objects; current bytes must match',
    'evidence.field.task_revision_id': 'the exact task revision belonging to the blocker',
    'evidence.field.title': 'the lab case title',
}
