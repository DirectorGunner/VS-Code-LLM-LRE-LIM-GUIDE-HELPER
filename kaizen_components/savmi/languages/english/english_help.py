# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English help, denial and recovery sentences for kaizen_components/savmi."""

PACK = {
 "request.duplicate_field": "supply each field once using its canonical name or translated spelling; remove the duplicate and resubmit",
 "request.example_value": "your value",
 "request.channel_conflict": "pass the complete payload through --set or --input_json; remove the other input channel and resubmit",
 "request.batch_conflict": "send every request as a line of the --batch file; remove --id, --input_json and --set and resubmit",
 "request.set_pair": "each --set takes field=value with a nonempty field name; use --help for admitted fields and resubmit",
 "request.set_duplicate": "supply each --set field once; remove the duplicate and resubmit",
 'deny.area_required': 'name an area before any flag: kaizen.py {family} <area> <verb>',
 'deny.confusable': 'Unicode-confusable identities are rejected',
 'deny.flag_no_value': '{flag} takes no value',
 'deny.flag_value_double_dash': 'to pass a value beginning with --, use {flag}=<value>',
 'deny.help_placement': 'place {flag_help} directly after the selectors: kaizen.py {family} {area} {verb} '
                        '{flag_help}',
 'deny.json_invalid': 'resubmit valid strict UTF-8 JSON in {flag_input_json}',
 'deny.language_pack_unknown': 'declare a language folder that exists, such as english, for '
                               'cli.language_pack in configuration.toml',
 'deny.prefix': 'a prefix is never an abbreviation',
 'deny.selectors_exact': 'selectors match by name in any letter case; run `{help_command}` and resubmit',
 'deny.unexpected_error': 'report this structured error for triage',
 'deny.verb_required': 'name a verb before any flag: kaizen.py {family} {area} <verb>',
 'error.language_pack_invalid': 'The selected language pack contains an invalid declaration.',
 'help.area_verbs': '{area} verbs: {verbs}',
 'help.areas_heading': 'Current {family} areas and verbs:',
 'help.deferred': 'deferred: every invocation answers DENIED_DEFERRED_SURFACE until the owner opens this '
                  'surface',
 'help.definitions': 'See docs/DEFINITIONS.md',
 'help.details_verb': 'Details: kaizen.py {family} {area} <verb> --help',
 'help.example': 'example: {example}',
 'help.families_heading': 'Families:',
 'help.family_areas_heading': 'Current CLI family areas:',
 'help.flags_heading': 'Flags:',
 'help.framework': 'Framework: docs/KAIZEN_SYSTEM.md',
 'help.hierarchy': 'Help is hierarchical and progressive disclosure: kaizen.py <family> --help, kaizen.py '
                   '<family> <area> --help,\n'
                   'kaizen.py <family> <area> <verb> --help.',
 'help.input_body': '{flag_input_json} body: a JSON object.',
 'help.input_empty': '{flag_input_json} body: a JSON object; no field is read.',
 'help.optional_heading': 'optional:',
 'help.required_heading': 'required:',
 'help.usage_area': 'usage: kaizen.py {family} {area} <verb> [leaf-specific flags]',
 'help.usage_family': 'usage: kaizen.py {family} <area> <verb> [leaf-specific flags]',
 'help.usage_leaf': 'usage: kaizen.py {family} {area} {verb} [flags]',
 'help.usage_root': 'usage: kaizen.py <family> <area> <verb> [leaf-specific flags]',
 'help.verbs_heading': 'Verbs:',
 'identifier.annotation': 'ann_...',
 'identifier.blocker': 'blk_...',
 'identifier.goal': 'g_...',
 'identifier.gotcha': 'got_...',
 'identifier.none': '',
 'identifier.plan': 'p_...',
 'identifier.program': 'prg_...',
 'identifier.research': 'p_...',
 'identifier.skill': '<skill-name>',
 'identifier.source': 's_...',
 'identifier.task': 't_...',
 'language_pack.action.collision': 'Give the named keys distinct spellings within the reported command '
                                   'domain, including the help flag; consider untranslated English '
                                   'fallback when choosing the replacement.',
 'language_pack.action.duplicate_key': 'Retain exactly one declaration of the named key across this '
                                       "language's component PARTS mappings, then retry.",
 'language_pack.action.key_type': 'Use canonical string keys from the English reference in the named PARTS '
                                  'entry, then retry.',
 'language_pack.action.mapping': 'Replace the named PARTS entry with a mapping of canonical string keys to '
                                 'translated strings, then retry.',
 'language_pack.action.missing_key': 'Restore the named reference key through the English fallback mapping '
                                     'before publishing the language pack.',
 'language_pack.action.name': 'Set cli.language_pack to a package name such as english or spanish, using a '
                              'lowercase letter followed by lowercase letters, digits or underscores.',
 'language_pack.action.parts': 'Correct the named component package to export PARTS = (PACK,) or a tuple '
                               'of its text mappings, then retry.',
 'language_pack.action.template': "Match the named key's English placeholder names exactly, such as "
                                  '{family}; preserve literal braces by doubling them only in formatted '
                                  'templates. Raw help examples remain literal.',
 'language_pack.action.token': 'Use a letter followed by letters, combining marks, numbers, underscores or '
                               "hyphens; retain the canonical flag's one- or two-dash prefix and omit "
                               'spaces, equals signs and path separators.',
 'language_pack.action.unknown_key': 'Correct the named key to its canonical English-reference key; add '
                                     'new product wording to the reference declaration before translating '
                                     'it.',
 'language_pack.action.value_type': "Replace the named key's value with translated text; keep numeric "
                                    'values and collections outside the text mapping.',
 'language_pack.reason.collision': 'Two admitted command tokens have the same spelling after Unicode '
                                   'normalization and case folding.',
 'language_pack.reason.duplicate_key': 'The translation declares the same canonical key more than once.',
 'language_pack.reason.key_type': 'A translation key is not a string.',
 'language_pack.reason.mapping': 'An entry in PARTS is not a mapping.',
 'language_pack.reason.missing_key': 'The resolved language mapping is missing an English-reference key.',
 'language_pack.reason.name': 'The language package name is not a lowercase ASCII identifier.',
 'language_pack.reason.parts': 'The package must export PARTS as a tuple of text mappings.',
 'language_pack.reason.template': "A formatted translation does not preserve the English template's named "
                                  'placeholders.',
 'language_pack.reason.token': 'An executable selector or flag has unusable token syntax.',
 'language_pack.reason.unknown_key': 'The translation declares a key absent from the English reference.',
 'language_pack.reason.value_type': 'A translation value is not a string.',
 'remedy.resubmit': 'run `kaizen.py {family} {area} {verb} {flag_help}` and resubmit',
'runtime.savmi.batch.empty': 'write at least one request line in the batch file and resubmit',
 'runtime.savmi.batch.lines_invalid': 'fix every listed line and resubmit; no line was applied',
 'runtime.savmi.batch.line_json': 'not one strict JSON object: {reason}',
 'runtime.savmi.batch.line_id': 'names no {field}',
 'runtime.savmi.batch.line_fields': 'holds fields this request does not take: {fields}',
 'runtime.savmi.batch.line_required': 'lacks required fields: {fields}',
 'runtime.savmi.batch.done': '{written} written and {unchanged} unchanged, of {lines} lines',
 'runtime.savmi.batch.stopped': '{written} written and {unchanged} unchanged, refused at line {line}, '
                                '{not_attempted} not attempted',
 'runtime.savmi.batch.stopped_action': 'the lines before line {line} are written; fix line {line} as its refusal '
                                       'says, then send it and the lines not attempted as a new batch',
'runtime.savmi.request.field_required': 'supply a nonblank {field} in {flag_input_json}',
 'runtime.savmi.request.id_required': 'resubmit with {flag_id} <record id>',
 'runtime.savmi.request.limit_positive': 'resubmit with a positive integer {flag_limit}',
 'runtime.savmi.request.unknown_fields': 'remove the unknown fields and resubmit',
 'runtime.savmi.service.deferred': 'this leaf is recorded as an owner decision gate; no alternate route '
                                   'exists',
 'runtime.savmi.service.no_records': 'this area exposes no records by ID; use its effect verbs',
'core.shared_residual.annotation_layer': 'each family writes its own layer; use `{command_layer} {area}` '
                                          'to record a {annotation_layer} annotation',
 'core.shared_residual.annotation_search': 'lexical {query} cannot combine with a position; use {identity} '
                                           'and/or {match} for positional retrieval',
 'core.shared_residual.filter_report': 'this read answers with a report rather than a row list; drop the '
                                       'filter flags'
}
