# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish rule and definition authoring vocabulary for kaizen_components/doctrine."""

PACK = {'rules.reason.application': '--aplicar requiere una aplicación con revisiones seleccionadas exactas y '
                             'autorización de Alcance',
 'rules.reason.apply_required': 'calcular_hash con --entrada_json requiere --aplicar; una comprobación '
                                'acepta solo selectores',
 'rules.reason.apply_state': '--aplicar selecciona revisiones exactas de aplicación y no puede seleccionar '
                             'también un estado de lectura',
 'rules.reason.archive_scope': 'la conservación de instrucciones y la recuperación de archivos privados '
                               'requieren reglas con alcance máquina y sin selectores de aplicación ni de '
                               'estado de lectura',
 'rules.reason.design_sync': 'el HTML de diseño utiliza reglas sincronizar --aplicar con una operación de '
                             'documento aprobada; definiciones acepta elementos Markdown',
 'rules.reason.destination': 'ruta y los metadatos de documento deben identificar el destino',
 'rules.reason.fields': 'los campos del contenido no corresponden a la operación seleccionada',
 'rules.reason.io': 'la publicación encontró un fallo de E/S; inspeccione su request_id y reanúdelo o '
                    'restáurelo',
 'rules.reason.item': 'elemento debe ser un objeto sin request_id anidado',
 'rules.reason.machine_location': 'las reglas de máquina pertenecen al repositorio instalado; no se '
                                  'aplican opciones de ubicación del proyecto',
 'rules.reason.machine_project': 'las reglas de máquina solo se establecen desde la instalación de Kaizen, y '
                                 'todos los proyectos trabajan bajo ellas',
 'rules.reason.migration': 'la conversión de fuentes requiere reglas editar --aplicar con alcance proyecto',
 'rules.reason.recovery': 'la recuperación mediante calcular_hash --aplicar es reanudar o restaurar con '
                          'id_de_solicitud y sin aplicación',
 'rules.reason.repair': 'la reparación mediante calcular_hash --aplicar requiere únicamente '
                        'id_de_solicitud y selecciones exactas de documentos publicados',
 'rules.reason.repository': 'el directorio del repositorio seleccionado no existe',
 'rules.reason.request': 'id_de_solicitud debe ser un identificador de solicitud estable y no vacío',
 'rules.reason.scope': 'el alcance es proyecto o máquina; solo reglas acepta el alcance máquina',
 'rules.reason.snapshot': 'la sincronización publicada inicial utiliza id_de_solicitud y '
                          'instantánea_publicada=true sin --aplicar; registra la procedencia de fuentes y '
                          'nunca inventa una revisión del propietario',
 'rules.reason.source': 'ruta_de_fuente debe identificar un archivo proporcionado existente',
 'rules.reason.source_sync': 'la sincronización de fuentes utiliza reglas con alcance proyecto, solo '
                             'id_de_solicitud y ruta, sin --aplicar; la fuente configurada se lee mediante '
                             'su adaptador y nunca se escribe',
 'rules.reason.target': 'el destino de borrador es elemento; editar también acepta número, orden o mover; '
                        'las operaciones de documentos utilizan --aplicar',
 'rules.required_action': 'utilice el verbo de este sustantivo con --ayuda y envíe los selectores '
                          'documentados o el archivo de entrada estructurada',
 'rules.required_action_machine_project': 'ejecute kaizen.py gestionar reglas --alcance máquina desde '
                                          'KAIZEN',
 'rules.sync_workflow': 'Se conservan los bytes originales. Cada elemento válido es un borrador separado '
                        'en la base de datos. Recupere y apruebe cada revisión exacta mediante Alcance; '
                        'aplique los elementos seleccionados para reconstruir el documento.'}
