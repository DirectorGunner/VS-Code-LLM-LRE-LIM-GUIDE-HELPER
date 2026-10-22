Repair the following complete source-bound units. Findings refer to the retained candidate;
the ordered parts below remain the source authority. Reconsider the whole unit when repairing
a fragment. Return all editable parts of each listed unit, including unchanged allowed parts.

Document: ${document_json}
AUTHOR CONTRACT
${author_contract_json}

SOURCE-BOUND AUTHORING UNITS
${units_json}

RETAINED REPAIR EVIDENCE
${defects_json}

RESPONSE CONTRACT
${response_contract_json}
Return JSON with exactly these editable span IDs in this order in a patches array. Each entry
contains only span_id and replacement_text. Immutable bytes come from the engine. Do not copy
protected context into a patch, add tokens, or remove negations to resolve a finding.
