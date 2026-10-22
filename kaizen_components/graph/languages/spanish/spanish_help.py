# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish help, diagnostic and recovery sentences for kaizen_components/graph/knowledge."""

PACK = {
'runtime.manage.adapters.graph.chooser_failed': 'el selector no se volvió a generar después de la '
                                                 'publicación: {value}',
 'runtime.manage.adapters.graph.id_required': 'vuelve a enviar la solicitud con {flag_id} <id de nodo>',
 'runtime.manage.adapters.graph.mode': 'vuelve a enviar la solicitud con {flag_mode} {mode_neighbourhood} '
                                       'o {flag_mode} {mode_impact}',
 'runtime.manage.adapters.graph.node_missing': 'indica un id de nodo que exista en el almacén; '
                                               '`{command_manage_graph_search}{value} {flag_query} '
                                               '<texto>` enumera los candidatos',
 'runtime.manage.adapters.graph.positive_integer': 'vuelve a enviar la solicitud con un entero positivo '
                                                   'para {flag}{bound}',
 'runtime.manage.adapters.graph.publication_retry': 'resuelve la falla indicada y vuelve a ejecutar '
                                                    '`{command_manage_graph_rebuild}{value}`',
 'runtime.manage.adapters.graph.rebuild': 'ejecuta `{command_manage_graph_rebuild}{value}` para '
                                          'reconstruir el grafo de esta copia de trabajo',
 'runtime.manage.adapters.graph.reconcile': 'ejecuta `{command_manage_graph_reconcile}{value}` para '
                                            'generar el grafo de código fuente de esta copia de trabajo',
 'runtime.manage.adapters.graph.recovery_copies': 'conserva las copias de recuperación indicadas para '
                                                  'inspeccionarlas, ya que el almacén, la página y el '
                                                  'registro pueden describir compilaciones distintas; '
                                                  '{action}',
 'runtime.manage.adapters.graph.refresh': 'kaizen.py {command_manage_graph_reconcile}{value}',
 'runtime.manage.adapters.graph.registration_missing': 'no hay un registro para esta copia de trabajo',
 'runtime.manage.adapters.graph.revision_missing': 'vuelve a enviar la solicitud con un número de revisión '
                                                   'que exista en el almacén, u omite {flag_revision} para '
                                                   'usar la más reciente',
 'runtime.manage.adapters.graph.seed_conflict': 'indica una sola semilla: {flag_query} <texto> o {flag_id} '
                                                '<id de nodo>, nunca ambos',
 'runtime.manage.adapters.graph.seed_missing': 'la búsqueda recorre el grafo desde una semilla y no se '
                                               'indicó ninguna',
 'runtime.manage.adapters.graph.seed_required': 'vuelve a enviar la solicitud con {flag_query} <texto> o '
                                                '{flag_id} <id de nodo>',
 'runtime.manage.adapters.graph.select': 'ejecuta `{command_manage_graph_select}{value}` para crear el '
                                         'grafo de esta copia de trabajo',
 'runtime.manage.adapters.graph.store_missing': 'el archivo del almacén registrado {store_path} no existe',
 'runtime.manage.adapters.graph.upper_bound': ' como máximo {upper} ({upper_name})',
 'runtime.manage.adapters.graph.verbs': 'usa {verb_select}, {verb_rebuild}, {verb_reconcile}, '
                                        '{verb_search}, {verb_return} o {verb_wiki}',
'graph.invariant.child_order': 'Cada nodo hijo debe aparecer una sola vez en el orden',
 'graph.invariant.dangling_edges': 'Aristas sin extremos válidos: {edges}',
 'graph.invariant.edge_endpoints': 'Los extremos de la arista deben estar presentes en la revisión',
 'graph.invariant.edge_union': 'Extremo de arista fuera de la unión: {source} {target}',
 'graph.invariant.placement': 'Todos los nodos deben estar ubicados',
 'graph.invariant.symbol_parent': 'Falta el nodo padre del símbolo: {parent}',
 'graph.invariant.unknown_reason': 'Motivo desconocido: {reason}',
 'graph.invariant.unresolved_owner': 'Sitio sin resolver en un nodo desconocido: {owner}',
'runtime.manage.graph.build.busy': 'cierra todos los procesos que estén leyendo el almacén y vuelve a '
                                    'intentar; el almacén anterior permanece en su lugar',
 'runtime.manage.graph.build.checkout': 'el almacén conservado pertenece a otra copia de trabajo',
 'runtime.manage.graph.build.lock': 'espera a que termine la construcción en curso y vuelve a intentar',
 'runtime.manage.graph.build.reload': 'al volver a cargar el almacén candidato, el contenido no coincide '
                                      'con el que se utilizó para escribirlo',
 'runtime.manage.graph.build.restore': 'restaura el almacén de grafos de la carpeta seleccionada antes de '
                                       'reconstruir',
 'runtime.manage.graph.build.source': 'restablece el acceso a la fuente indicada o espera a que terminen '
                                      'los cambios del sistema de archivos y vuelve a intentar; el grafo '
                                      'anterior permanece en su lugar',
 'runtime.manage.graph.build.unstable': 'restablece el acceso a los archivos fuente indicados y espera a '
                                        'que terminen las escrituras; luego vuelve a intentar; el grafo '
                                        'anterior permanece en su lugar',
 'runtime.manage.graph.configuration.bound': 'declara `{target}` con un valor menor o igual que `{limit}` '
                                             'en {filename}',
 'runtime.manage.graph.configuration.names': 'nombres literales de componentes',
 'runtime.manage.graph.configuration.paths': 'rutas canónicas relativas a la raíz con separadores /',
 'runtime.manage.graph.configuration.policy': 'declara `{setting}` como una cadena de {expected}, con una '
                                              'entrada por línea no vacía y sin espacios al principio ni '
                                              'al final',
 'runtime.manage.graph.contract.accounting': 'el registro de relaciones debe describir llamadas',
 'runtime.manage.graph.contract.kinds': 'el registro de nodos debe describir tipos de fuente',
 'runtime.manage.graph.contract.node': 'el tipo o la contención del nodo fuente no coincide',
 'runtime.manage.graph.contract.relationships': 'las relaciones deben ser llamadas estáticas entre nodos '
                                                'fuente',
 'runtime.manage.graph.contract.sites': 'los sitios de evidencia de llamadas deben estar resueltos o ser '
                                        'candidatos',
 'runtime.manage.graph.contract.unresolved': 'los sitios sin resolver deben describir llamadas',
 'runtime.manage.graph.contract.variants': 'las variantes históricas de los nodos deben describir tipos de '
                                           'fuente',
 'runtime.manage.graph.contract.version': 'la versión de las relaciones no coincide',
 'runtime.manage.graph.error.prefix': '{kind}: {reason}',
 'runtime.manage.graph.page.element': 'la página generada no tiene su elemento de datos o su etiqueta de '
                                      'cierre',
 'runtime.manage.graph.page.markers': 'la plantilla debe contener cada marcador exactamente una vez y en '
                                      'orden',
 'runtime.manage.graph.page.payload': 'la página generada no incluye el contenido a partir del cual se '
                                      'generó',
 'runtime.manage.graph.page.views': 'los archivos de vista {present} difieren de los declarados {declared}',
 'runtime.manage.graph.project.directory': 'indica un directorio de proyecto existente',
 'runtime.manage.graph.project.empty': 'la ruta del repositorio está vacía',
 'runtime.manage.graph.project.missing': 'no hay un directorio en la ruta',
 'runtime.manage.graph.project.outside': 'el repositorio no está dentro de ninguna raíz declarada',
 'runtime.manage.graph.project.repository': 'indica un directorio de proyecto existente después de {flag}',
 'runtime.manage.graph.project.roots': 'mueve el repositorio a una de las raíces indicadas o declara una '
                                       'raíz que lo contenga',
 'runtime.manage.graph.publish.copy_cleanup': 'no se eliminó la copia de recuperación {path}: {reason}',
 'runtime.manage.graph.publish.digest': 'el resumen de «{label}» en uso difiere del que tenía cuando se '
                                        'publicó',
 'runtime.manage.graph.publish.directory_cleanup': 'no se eliminó el directorio de recuperación {path}: '
                                                   '{reason}',
 'runtime.manage.graph.publish.join': '{left}; {right}',
 'runtime.manage.graph.publish.label_page': 'página',
 'runtime.manage.graph.publish.label_store': 'almacén',
 'runtime.manage.graph.publish.recovery': 'no hay un directorio de recuperación disponible dentro de '
                                          '{root}',
 'runtime.manage.graph.reads.revision': 'no se conserva la revisión {revision}; el almacén contiene las '
                                        'revisiones 1 a {count}',
 'runtime.manage.graph.store.integrity': 'el almacén candidato no superó la comprobación de integridad: '
                                         '{verdict}',
 'runtime.manage.graph.store.sidecar': 'hay un archivo auxiliar {name}',
 'runtime.manage.graph.typescript.exchange': 'el archivo de intercambio sigue presente: {path}'
}
