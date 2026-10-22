# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish help, denial and recovery sentences for kaizen_components/reprose_engine."""

PACK = {'deny.engine_delete_not_confirmed': 'responda {affirmative} para eliminar la campaña {identifier}; '
                                     'cualquier otra respuesta la conserva',
 'prompt.engine.delete_campaign': '¿Eliminar la campaña {identifier} ({name})? Esto elimina {folder} y sus '
                                  '{files} archivo(s). La carpeta de trabajo {work} y los documentos de '
                                  'origen permanecen. {affirmative} o {negative}',
'campaign.helper.lock.access': 'no se puede acceder al bloqueo {path}: {error}',
 'campaign.helper.lock.acquire': 'no se puede adquirir el bloqueo {path}: {error}',
 'campaign.helper.lock.directory': 'no se puede preparar el directorio de bloqueo para {path}: {error}',
 'campaign.helper.lock.reentered': 'no se puede entrar dos veces en la misma instancia de bloqueo: {path}',
 'campaign.helper.lock.registry': 'el registro de bloqueos de hilos cambió de forma inesperada para '
                                  '{identity}',
 'campaign.helper.lock.release': 'no se puede liberar el bloqueo {path}: {error}',
 'campaign.helper.lock.timeout': 'se agotó el tiempo de espera para adquirir el bloqueo {path}',
 'campaign.helper.lock.timing': 'timeout debe ser no negativo y poll_interval debe ser positivo',
 'campaign.helper.marker.exclude': 'manifest_exclude del marcador de origen debe contener cadenas: {path}',
 'campaign.helper.marker.keys': 'el marcador de origen contiene claves desconocidas {fields}: {path}',
 'campaign.helper.marker.kind': 'el marcador de origen declara kind {actual}, se esperaba {expected}: '
                                '{path}',
 'campaign.helper.marker.load': 'no se puede cargar el marcador de origen desde {path}: {error}',
 'campaign.helper.marker.object': 'el marcador de origen debe ser un objeto JSON: {path}',
 'campaign.helper.marker.schema': 'el marcador de origen declara schema_version {actual}, se esperaba '
                                  '{expected}: {path}',
 'campaign.helper.marker.skill': 'skill del marcador de origen debe ser un solo componente de ruta: {path}',
 'campaign.helper.root.refused': 'se rechazó la raíz de la campaña: {error}',
 'campaign.helper.root.undeclared': 'no se declaró ninguna raíz de campaña: llama a bind(root) o establece '
                                    '{variable} en el directorio de la campaña',
'campaign.validation.forward': '{detail}',
 'campaign.validation.init.config_version': 'schema_version de la configuración de la campaña debe ser 1: '
                                            '{path}',
 'campaign.validation.init.deal_integrity': 'la distribución perdió o duplicó una fila',
 'campaign.validation.init.entry_plain': 'la entrada de origen debe ser un archivo regular: {path}',
 'campaign.validation.init.entry_unavailable': 'la entrada de origen sale de la raíz o no está disponible: '
                                               '{path}: {reason}',
 'campaign.validation.init.folder_pair': 'la carpeta de archivos de la campaña y la carpeta de trabajo '
                                         'nombran campañas distintas: {campaign}, {work}',
 'campaign.validation.init.lock': 'no se puede bloquear la autoridad de la campaña: {error}',
 'campaign.validation.init.markdown_duplicate': 'ruta Markdown duplicada o coincidente al ignorar '
                                                'mayúsculas: {path}',
 'campaign.validation.init.markdown_empty': 'la raíz de origen no contiene archivos Markdown: {path}',
 'campaign.validation.init.mode': 'el modo de autoría debe ser uno de {choices}, no {value}',
 'campaign.validation.init.name': 'se rechazó el nombre de la campaña: {error}',
 'campaign.validation.init.no_clobber': 'se rechaza reemplazar un archivo existente: {path}',
 'campaign.validation.init.occupied': 'campaign.json o manifest.json ya existe en {folder}; inicializa '
                                      'otra campaña en una carpeta de archivos de campaña vacía',
 'campaign.validation.init.policy_missing': 'falta la política predeterminada del motor: {path}',
 'campaign.validation.init.registry': 'la base de datos de campañas rechazó la campaña {campaign}, así '
                                      'que se eliminaron sus carpetas: {error}',
 'campaign.validation.init.repin_classification': 'Usa kaizen.py {manage} {engines} {reprose} {preview} '
                                                  '"{path}" {output} y su comando de activación para '
                                                  'actualizar la clasificación fijada.',
 'campaign.validation.init.repin_load': 'la campaña con hashes fijados actualizados no se carga: {error}',
 'campaign.validation.init.replace': 'no se puede reemplazar {path}: {error}',
 'campaign.validation.init.retained_folders': '{error}; se conservaron las carpetas asignadas porque '
                                              'contienen archivos: {folders}',
 'campaign.validation.init.root_refused': 'se rechazó la raíz de la campaña: {error}',
 'campaign.validation.init.shard_empty': '{files} archivo(s) markdown no pueden llenar {shards} '
                                         'particiones; cada partición debe recibir al menos un archivo',
 'campaign.validation.init.shard_load': 'la partición escrita no se carga: {error}',
 'campaign.validation.init.shard_positive': 'la cantidad de particiones debe ser un entero positivo, no '
                                            '{value}',
 'campaign.validation.init.skill': 'skill debe ser un solo componente de ruta no vacío',
 'campaign.validation.init.source_declared': 'la raíz de origen está fuera de todas las raíces declaradas: '
                                             '{path}',
 'campaign.validation.init.source_directory': 'la raíz de origen debe ser un directorio: {path}',
 'campaign.validation.init.source_unavailable': 'la raíz de origen no está disponible: {path}: {reason}',
 'campaign.validation.init.source_volume': 'la raíz de origen está en otro volumen que la raíz de la '
                                           'herramienta, fuera de la raíz del proyecto seleccionado: '
                                           '{path}',
 'campaign.validation.label.config': 'configuración de la campaña',
 'campaign.validation.layout.exhausted': 'no quedó ningún ID de campaña libre en la ventana limitada de '
                                         'asignación por minutos',
 'campaign.validation.layout.identifier': 'no es un ID de campaña: {value}',
 'campaign.validation.layout.outside': 'la ubicación de la campaña está fuera de todas las carpetas '
                                       'asignadas de {campaigns} y de {work}: {location}',
 'campaign.validation.layout.timezone': 'la fecha y hora de asignación deben incluir la zona horaria'
}
