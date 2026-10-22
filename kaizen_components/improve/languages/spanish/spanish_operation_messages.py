# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Operational runtime guidance owned by improve."""

PACK = {'operation.improve.lab.advisory': 'solo orientativo; una persona promueve la propuesta elegida mediante '
                                   '`{command_verify_learned_create}` y `{command_manage_gotcha_create}`.',
 'operation.improve.lab.backend': 'establece KAIZEN_LLM_MODEL (o KAIZEN_TEXT_BACKEND=transformers); consulta '
                                  'setup/OLLAMA.md',
 'operation.improve.lab.body_text': 'body debe ser texto',
 'operation.improve.lab.choice': 'vuelve a enviar {field} con uno de los valores permitidos',
 'operation.improve.lab.contract_required': 'indica el contrato de tarea (la firma) al que sirve este trabajo',
 'operation.improve.lab.no_proposals': 'no hay propuestas para este contrato; registra una con '
                                       '`{command_improve_lab_propose}`.',
 'operation.improve.retrospective.current_version': 'revisa la versión actual de la retrospectiva',
 'operation.improve.retrospective.purge_successor': 'indica también la versión que la reemplaza, o excluye de la '
                                                    'lista la versión reemplazada',
 'operation.improve.retrospective.record_unknown': 'indica un ID de retrospectiva que exista en este almacén',
 'operation.improve.retrospective.statements': 'proporciona {field} como una lista de enunciados no vacíos, u '
                                               'omítelo'}
