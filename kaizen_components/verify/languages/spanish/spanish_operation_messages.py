# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish operation diagnostics and recovery messages for kaizen_components/verify."""

PACK = {'operation.verify.contract.advisory': 'revisión determinista de densidad del contrato; registra el '
                                       'resultado para la investigación de bloqueo o el comprobante del '
                                       'dominio correspondiente; la decisión que lo utiliza se mantiene '
                                       'por separado.',
 'operation.verify.contract.text_required': 'indica body o path en la carga {flag_input_json}, con el '
                                            'texto del contrato que se debe revisar',
 'operation.verify.pii.advisory': 'solo orientativo; el control de ocultamiento mediante expresiones '
                                  'regulares sigue siendo la única comprobación obligatoria.',
 'operation.verify.pii.stable_file': 'proporciona un archivo regular estable',
 'operation.verify.pii.text_required': 'indica prompt, body o path en la carga {flag_input_json}, con el '
                                       'texto que se debe analizar',
 'operation.verify.pii.utf8_required': 'vuelve a codificar el archivo como UTF-8'}
