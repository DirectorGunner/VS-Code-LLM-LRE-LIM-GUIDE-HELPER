# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""Operational runtime guidance owned by improve."""

PACK = {'operation.improve.lab.advisory': 'advisory only; a human promotes the winner through '
                                   '`{command_verify_learned_create}` and `{command_manage_gotcha_create}`.',
 'operation.improve.lab.backend': 'set KAIZEN_LLM_MODEL (or KAIZEN_TEXT_BACKEND=transformers), see '
                                  'setup/OLLAMA.md',
 'operation.improve.lab.body_text': 'body must be text',
 'operation.improve.lab.choice': 'resubmit with {field} set to one of the allowed values',
 'operation.improve.lab.contract_required': 'name the task contract (the signature) this work serves',
 'operation.improve.lab.no_proposals': 'no proposals for this contract; record one with '
                                       '`{command_improve_lab_propose}`.',
 'operation.improve.retrospective.current_version': 'revise the current version of the retrospective',
 'operation.improve.retrospective.purge_successor': 'name the replacement too, or leave the replaced version out '
                                                    'of the list',
 'operation.improve.retrospective.record_unknown': 'name a retrospective id this store holds',
 'operation.improve.retrospective.statements': 'pass {field} as a list of nonempty statements, or omit it'}
