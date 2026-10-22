# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish schema recovery instructions for kaizen_components/schemas."""

PACK = {'core.savmi.schema.accelerator': 'corrige los datos para que cumplan el esquema del registro',
 'core.savmi.schema.bound_type': '{bound} debe ser numérico',
 'core.savmi.schema.enum': 'usa un valor permitido para {field}',
 'core.savmi.schema.maximum': '{field} debe ser <= {maximum}',
 'core.savmi.schema.minimum': '{field} debe ser >= {minimum}',
 'core.savmi.schema.object_action': 'vuelve a enviar los datos como un objeto JSON',
 'core.savmi.schema.object_reason': 'los datos deben ser un objeto JSON',
 'core.savmi.schema.required': 'indica {fields} en los datos de {flag_input_json}',
 'core.savmi.schema.type': 'vuelve a enviar {field} con el tipo {type_name}',
 'core.savmi.schema.unknown': 'elimina los campos que no pertenecen al esquema; no inventes campos',
 'core.savmi.schema.unsupported_type': 'declara un tipo de campo admitido por el esquema',
 'core.savmi.schema.word_limit': 'max_words debe ser un entero no negativo'}
