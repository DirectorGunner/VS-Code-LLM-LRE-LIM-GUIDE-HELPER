Document: ${document_json}

AUTHOR CONTRACT
${author_contract_json}

SOURCE-BOUND AUTHORING UNITS
${units_json}

Read each unit as one continuous sentence or paragraph. The ordered parts concatenate exactly.
Only parts with kind "editable" receive patches. Immutable parts, including their whitespace,
are supplied by the engine; never copy them into a replacement. Each span_id names only that
part's text. Keep all technical tokens in their existing parts, counts, and order. A short part
marked allow_unchanged may stay exact if the complete unit is substantively rewritten.

RESPONSE CONTRACT
${response_contract_json}
Return exactly these editable span IDs in this order. Return JSON with a patches array; each
entry contains only span_id and replacement_text. Do not return units or immutable parts.
