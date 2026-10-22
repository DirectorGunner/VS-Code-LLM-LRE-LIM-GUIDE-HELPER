# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish specification recovery instructions for kaizen_components/design_specs."""

PACK = {'core.scope.specification.integrity': 'inspecciona la especificación de diseño registrada y restaura sus '
                                       'bytes administrados exactos; no la sustituyas por una '
                                       'especificación más reciente',
 'core.scope.specification.invalid': 'corrige el manifiesto de la especificación de diseño y sus archivos '
                                     'declarados; luego vuelve a intentar',
 'core.scope.specification.missing': 'establece el diseño acordado y vincula su manifiesto con '
                                     '{command_plan} o {command_research}',
 'core.scope.specification.recovery': 'ejecuta {command_reconcile} e inspecciona el comprobante de '
                                      'importación de la especificación de diseño; conserva los archivos '
                                      'cuya propiedad no esté demostrada',
 'core.scope.specification.referenced': 'conserva el artefacto de la especificación mientras una revisión '
                                        'del plan o una delegación haga referencia a él',
 'core.scope.specification.source': 'lee la pregunta citada y registra su identidad actual exacta; las '
                                    'fuentes vinculantes requieren una respuesta del propietario o '
                                    'conjunta'}
