# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish help, diagnostic and recovery sentences for kaizen_components/fleet."""

PACK = {
'runtime.manage.adapters.fleet.node_missing': 'consulta `{command_manage_fleet_search}` y vuelve a enviar '
                                               'la solicitud con un id de nodo de la lista',
'runtime.manage.fleet_messages.dispatch.lease': 'mantenga la concesión otorgada sobre scope_key antes de '
                                                 'enviar',
 'runtime.manage.fleet_messages.dispatch.missing': 'solicite primero el envío (no hay una fila en '
                                                   'remote_dispatches)',
 'runtime.manage.fleet_messages.dispatch.terminal': 'no se puede cancelar un envío en estado terminal '
                                                    '(completed/failed/canceled)',
 'runtime.manage.fleet_messages.dispatch.transition': 'un envío en estado {state} no puede pasar a '
                                                      '{marker}',
 'runtime.manage.fleet_messages.event.ignored': 'el evento de coordinación ignorado no tiene una fila '
                                                'persistida',
 'runtime.manage.fleet_messages.event.timestamp': 'created_at del evento de coordinación debe ser una '
                                                  'fecha y hora ISO válida',
 'runtime.manage.fleet_messages.holder.exited': 'el proceso que mantiene la flota terminó entre la '
                                                'comprobación de actividad y el envío; reintente la '
                                                'operación',
 'runtime.manage.fleet_messages.holder.lock': 'envíe las operaciones de flota por el proceso que mantiene '
                                              'la conexión; reintente después de que libere fleet.db',
 'runtime.manage.fleet_messages.holder.token': 'el daemon está activo, pero no hay un token de control; '
                                               'reinicie el daemon',
 'runtime.manage.fleet_messages.identity.node': 'ejecute una operación explícita de escritura o inicio de '
                                                'flota para establecer la identidad del nodo',
 'runtime.manage.fleet_messages.identity.project': 'ejecute una operación explícita de escritura o inicio '
                                                   'de flota para establecer la identidad del proyecto',
 'runtime.manage.fleet_messages.input.action': 'vuelva a enviar `{command}` con un cuerpo {flag} que '
                                               'indique {field} como {choices}',
 'runtime.manage.fleet_messages.input.integer': '{field} debe ser un número entero',
 'runtime.manage.fleet_messages.input.role': 'vuelva a enviar `{command}` con un cuerpo {flag} que indique '
                                             '{field} como {choices}',
 'runtime.manage.fleet_messages.mode.off': 'Los verbos de flota están desactivados en esta máquina. Establezca '
                                           'KAIZEN_DIST_MODE en observe o active solo cuando el propietario pida '
                                           'una flota.',
 'runtime.manage.fleet_messages.reconcile.overlap': 'el trabajo aislado se superpone con la posesión '
                                                    'autoritativa de otro nodo; resuelva la bifurcación '
                                                    'indicada ({options}, se recomienda {recommendation}); '
                                                    'NO se fusionó el árbol',
 'runtime.manage.fleet_messages.store.held': 'un daemon supervisor activo mantiene abierto fleet.db',
 'runtime.manage.fleet_messages.store.initialize': 'No existe ninguna flota en esta máquina. Inicie una solo '
                                                   'cuando el propietario pida una flota.',
 'runtime.manage.fleet_messages.store.loopback': 'envíe la operación por la conexión local del daemon; no '
                                                 'abra una segunda conexión a fleet.db',
 'runtime.manage.fleet_messages.store.recovery': 'ejecute una operación explícita de recuperación o inicio '
                                                 'de flota antes de leer datos existentes',
 'runtime.manage.fleet_messages.store.retry': 'espere o reintente más tarde; fleet.db se puede reconstruir '
                                              'desde el concentrador',
 'runtime.manage.fleet_messages.store.schema': 'No existe ninguna flota en esta máquina. Inicie una solo '
                                               'cuando el propietario pida una flota.',
 'runtime.manage.fleet_messages.transport.empty': 'proporcione una ruta local, un remoto SSH o un remoto '
                                                  'HTTP(S) de la tailnet',
 'runtime.manage.fleet_messages.transport.fetch': 'verifique que el concentrador sea accesible por la '
                                                  'tailnet o agregue un remoto de un nodo activo',
 'runtime.manage.fleet_messages.transport.scheme': 'use una ruta local, un remoto SSH o un remoto HTTP(S) '
                                                   'de la tailnet',
 'runtime.manage.fleet_messages.transport.tailnet': 'Git por HTTP(S) se permite SOLO por la tailnet (el '
                                                    'host termina en el sufijo de la tailnet Y '
                                                    'on_tailnet() es verdadero); en otros casos use SSH o '
                                                    'una ruta local'
}
