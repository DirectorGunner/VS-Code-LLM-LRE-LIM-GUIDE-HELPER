# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English schema recovery instructions for kaizen_components/schemas."""

PACK = {'core.savmi.schema.accelerator': 'fix the payload to satisfy the record schema',
 'core.savmi.schema.bound_type': '{bound} must be numeric',
 'core.savmi.schema.enum': 'use an allowed value for {field}',
 'core.savmi.schema.maximum': '{field} must be <= {maximum}',
 'core.savmi.schema.minimum': '{field} must be >= {minimum}',
 'core.savmi.schema.object_action': 'resubmit the payload as a JSON object',
 'core.savmi.schema.object_reason': 'payload must be a JSON object',
 'core.savmi.schema.required': 'name {fields} in the {flag_input_json} payload',
 'core.savmi.schema.type': 'resubmit {field} as type {type_name}',
 'core.savmi.schema.unknown': 'remove fields not in the schema; do not invent fields',
 'core.savmi.schema.unsupported_type': 'declare a supported schema field type',
 'core.savmi.schema.word_limit': 'max_words must be a non-negative integer'}
