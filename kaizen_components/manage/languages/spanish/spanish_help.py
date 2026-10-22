# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish help, denial and recovery sentences for kaizen_components/manage."""

PACK = {
    'field.repair_empty_planning': 'reparar_planificacion_vacia',
    'runtime.manage.database.empty_planning_records': 'conserve los registros de planificación y use una migración revisada que los preserve; la reparación vacía no elimina columnas mientras existan registros',
    'runtime.manage.database.empty_planning_boolean': 'establezca repair_empty_planning en true o false',
    'deny.gotcha_permission_not_confirmed': 'obtenga el permiso explícito del propietario del proyecto para {action} esta PRECAUCIÓN exacta; luego vuelva a ejecutar y responda {affirmative} a la pregunta',
    'help.input.manage.definitions.create': 'Combinaciones obligatorias:\n1. Guardar un borrador: id_de_solicitud, destino=elemento, elemento, ruta y documento.\n2. Publicar con --aplicar: id_de_solicitud y aplicación. No se aceptan campos de borrador.',
    'help.input.manage.definitions.edit': 'Combinaciones obligatorias:\n1. Editar un elemento: id_de_solicitud, destino=elemento, elemento, ruta y documento. Elemento requiere entity_id, expected_revision_id y los campos que se cambiarán. Se conservan los campos redactados que se omitan.\n2. Cambiar numeración, orden o ubicación: id_de_solicitud, destino=número/orden/mover, asignaciones y documentos.\n3. Publicar con --aplicar: id_de_solicitud y aplicación.',
    'help.input.manage.definitions.hash': 'Combinaciones obligatorias:\n1. Comprobar: omita --entrada_json y --aplicar; los selectores eligen la fuente y el estado.\n2. Publicar con --aplicar: id_de_solicitud y aplicación.\n3. Recuperar con --aplicar: id_de_solicitud y recuperación=reanudar/restaurar.\n4. Restaurar bytes publicados con --aplicar: id_de_solicitud y reparación.\nAplicación, recuperación y reparación son modos de contenido separados.',
    'help.input.manage.definitions.sync': (
        'Combinaciones obligatorias:\n1. Crear borradores de elementos Markdown proporcionados: id_de_solicitud, ruta_de_fuente, ruta y documento; primer_orden '
        'es opcional (valor predeterminado 1).\n2. Registrar el corpus publicado existente: id_de_solicitud y instantánea_publicada=true, sin --aplicar.\n3. '
        'Preparar la conversión de fuentes del proyecto: id_de_solicitud y migrar_fuentes, sin --aplicar.\n4. Publicar elementos aprobados con --aplicar: '
        'id_de_solicitud y aplicación.'
    ),
    'help.input.manage.rules.create': 'Combinaciones obligatorias:\n1. Guardar un borrador: id_de_solicitud, destino=elemento, elemento, ruta y documento.\n2. Publicar con --aplicar: id_de_solicitud y aplicación. No se aceptan campos de borrador.',
    'help.input.manage.rules.edit': (
        'Combinaciones obligatorias:\n1. Editar un elemento: id_de_solicitud, destino=elemento, elemento, ruta y documento. Elemento requiere entity_id, '
        'expected_revision_id y los campos que se cambiarán. Se conservan los campos redactados que se omitan.\n2. Cambiar numeración, orden o ubicación: '
        'id_de_solicitud, destino=número/orden/mover, asignaciones y documentos.\n3. Publicar con --aplicar: id_de_solicitud y aplicación.\n4. Conversión de '
        'proyecto con --aplicar: id_de_solicitud y migración.\n5. Retirar un archivo convertido de instrucciones de máquina con --aplicar: id_de_solicitud, '
        'id_del_archivo_a_retirar, id_del_archivo_de_conversión y disposiciones; se requiere --alcance máquina.'
    ),
    'help.input.manage.rules.hash': 'Combinaciones obligatorias:\n1. Comprobar: omita --entrada_json y --aplicar; los selectores eligen la fuente y el estado.\n2. Publicar con --aplicar: id_de_solicitud y aplicación.\n3. Recuperar con --aplicar: id_de_solicitud y recuperación=reanudar/restaurar.\n4. Restaurar bytes publicados con --aplicar: id_de_solicitud y reparación.\nAplicación, recuperación y reparación son modos de contenido separados.',
    'help.input.manage.rules.sync': (
        'Combinaciones obligatorias:\n1. Crear borradores de elementos Markdown proporcionados: id_de_solicitud, ruta_de_fuente, ruta y documento; primer_orden '
        'es opcional (valor predeterminado 1).\n2. Registrar el corpus publicado existente: id_de_solicitud y instantánea_publicada=true, sin --aplicar.\n3. '
        'Preparar la conversión de fuentes del proyecto: id_de_solicitud y migrar_fuentes, sin --aplicar.\n4. Publicar elementos aprobados con --aplicar: '
        'id_de_solicitud y aplicación.\n5. Aplicar HTML de diseño: --aplicar con id_de_solicitud, ruta_de_fuente y aplicación.\n6. Conservar evidencia de '
        'instrucciones de máquina: --alcance máquina con id_de_solicitud y conservar_instrucciones_almacenadas=true, sin --aplicar.\n7. Crear borradores de '
        'instrucciones de máquina conservadas: --alcance máquina con id_de_solicitud y id_del_archivo_a_convertir, sin --aplicar.\n8. Registrar los fragmentos '
        'actuales de una fuente configurada como borradores encadenados a la cabecera de cada elemento: solo id_de_solicitud y ruta, sin --aplicar.'
    ),
    'help.leaf.manage.cli.commands': (
        'La referencia contiene la raíz, las páginas de familias y las carpetas de áreas que contienen un índice del área y una página completa por verbo. La regeneración elimina archivos ajenos a la '
        'generación solo del árbol seleccionado y conserva los árboles de otros idiomas y sus carpetas vacías. Se rechazan rutas inseguras y colisiones de nombres de archivo antes de cualquier escritura.\n'
        '\n'
        'Seleccione una acción: --regenerar o --comprobar. Sin acción se muestra esta ayuda. Las dos acciones no pueden combinarse.'
    ),
    'help.leaf.manage.database.prune': 'Seleccione una acción: --trabajo_abandonado. Sin acción se muestra esta ayuda.',
    'help.leaf.manage.database.schema': 'Seleccione una acción: --regenerar o --comprobar. Sin acción se muestra esta ayuda. Las dos acciones no pueden combinarse.',
    'help.leaf.manage.definitions.edit': 'Los cambios de elementos requieren entity_id y id_de_revisión_esperada. --aplicar acepta id_de_solicitud y aplicación; las ediciones de documentos son operaciones aprobadas en Alcance.',
    'help.leaf.manage.definitions.hash': '--aplicar requiere una aplicación aprobada exacta, o id_de_solicitud más recuperación reanudar o restaurar. Las escrituras de borradores calculan los hashes automáticamente.',
    'help.leaf.manage.definitions.return': (
        'Utilice --id con una entidad, revisión o ID visible calificado por documento; --estado borrador o historial selecciona revisiones no publicadas o históricas. --id_de_documento por sí solo devuelve la '
        'revisión publicada de ese documento: ruta, metadatos, estructura envolvente, file_sha256 y miembros ordenados.'
    ),
    'help.leaf.manage.definitions.search': 'Utilice --distinguir_mayúsculas para respetar exactamente mayúsculas y minúsculas. Los resultados permiten navegación acotada; `gestionar definiciones devolver` recupera el texto exacto.',
    'help.leaf.manage.engines.reprose': (
        'Inicio rápido: campaña existente, prueba de Codex con un archivo. Windows PowerShell desde $KAIZEN, la raíz '
        'de la herramienta:\n    $env:PYTHONIOENCODING = "utf-8"\n    $reprosePython = '
        '"$env:DEVROOT/Python/venvs/kaizen/Scripts/python.exe"\n    & $reprosePython kaizen.py gestionar motores '
        'reprose --buscar_campañas "cpp api" --salida_json\n    $reproseCampaign = "work/<campaign ID>"\nEstablece '
        '$reproseCampaign con el campaigns[].work_folder seleccionado del resultado de búsqueda. Omite la creación si '
        'la campaña ya existe. La búsqueda recibe UNA cadena entre comillas; todos sus términos separados por espacios '
        'deben coincidir. --listar_campañas --salida_json enumera todas las campañas conocidas sin preguntas '
        'interactivas.\n    & $reprosePython kaizen.py gestionar motores reprose --campaña "$reproseCampaign" '
        '--proveedor codex --segundo_plano --trabajadores 1 --máximo_de_archivos 1 --simular --salida_json\n    '
        '$reproseLaunch = & $reprosePython kaizen.py gestionar motores reprose --campaña "$reproseCampaign" '
        '--proveedor codex --segundo_plano --trabajadores 1 --máximo_de_archivos 1 --salida_json | '
        'ConvertFrom-Json\nLa vista previa devuelve PREVIEW sin llamadas a modelos, asignaciones de trabajo, '
        'controladores ni escrituras en la base de datos de campañas; el descubrimiento de Claude puede ejecutar '
        'comprobaciones locales --version. Quita solo --simular para iniciar. La vista previa también comprueba la '
        'propiedad retenida del inicio; un inicio real concilia automáticamente las transferencias demostradas de '
        'controladores y conserva su evidencia bajo process/controllers/launcher-receipts. Para Claude, usa '
        '--proveedor claude en ambos comandos. Comprueba $LASTEXITCODE inmediatamente después de cada comando; ante un '
        'resultado distinto de cero, inspecciona code, message y required_action antes de reintentar.\n\nObserva el '
        'controlador y el trabajo:\n    & $reprosePython kaizen.py gestionar interfaz_gráfica monitorear --reprose '
        '--raíz-de-campaña "$reproseCampaign"\n    Get-Content -LiteralPath $reproseLaunch.controllers[0].log -Tail 30 '
        '-Wait\nSTARTED y un PID significan que se inició el proceso en segundo plano; no demuestran que la IA esté '
        'lista ni que el trabajo haya terminado. El arreglo controllers devuelto contiene cada PID, comando y ruta de '
        'registro; inspecciona todos los registros cuando haya varios controladores. El evento controller-ready '
        'registra la admisión correcta de la IA; controller-end registra el stop_reason terminal. Un evento histórico '
        'de preparación no demuestra actividad actual: la línea de controladores de IA de la GUI muestra el modelo '
        'actual verificado y su estado working/standby. Abrir la GUI solo observa; no inicia controladores de IA ni '
        'trabajadores. Ctrl+C termina la observación del registro con Get-Content, no la campaña en segundo '
        'plano.\n\nCrea una campaña solo cuando no exista:\n    & $reprosePython kaizen.py gestionar motores reprose '
        '--crear_campaña "<campaign name>" --directorio_de_entrada "work/<source>" --modo fragmento --salida_json\nEl '
        'nombre de campaña contiene de 3 a 4 sustantivos en minúsculas unidos por guiones bajos, como '
        'cpp_api_docs. El comando crea generation/reprose/campaigns/<yyyyMMddHHmm>_<name>/ para los archivos de '
        'campaña y work/<yyyyMMddHHmm>_<name>/ para su trabajo, y devuelve el identificador de campaña que reciben '
        '--renombrar_campaña y --eliminar_campaña. Reemplaza los marcadores entre ángulos por valores reales; coloca '
        'entre comillas las rutas con espacios. La entrada es un directorio existente y legible de documentos Markdown '
        'y nunca se modifica. El modo archivo redacta documentos completos; el modo fragmento conserva el trabajo por '
        'tramo entre interrupciones. Con --fragmentos N, incorpora por separado cada carpeta de partición devuelta, '
        'work/<campaign ID>/shard-N.\n\nCambia el nombre o elimina una campaña:\n    & $reprosePython kaizen.py '
        'gestionar motores reprose --renombrar_campaña "<campaign ID>" "<campaign name>" --salida_json\n    & '
        '$reprosePython kaizen.py gestionar motores reprose --eliminar_campaña "<campaign ID>" --salida_json\nEl '
        'cambio de nombre modifica únicamente el nombre de campaña: conserva el identificador, ambas carpetas y todos '
        'sus archivos; el listado, la búsqueda, el inicio, la detención, la recuperación, el supervisor y el monitor '
        'muestran el nombre nuevo. La eliminación escribe su pregunta en stderr y lee una línea de stdin: sí o yes '
        'elimina generation/reprose/campaigns/<campaign ID>/ y luego la fila y las tareas de la campaña en la base de '
        'datos de campañas; cualquier otra respuesta conserva la campaña. La carpeta de trabajo y los documentos '
        'fuente permanecen. La eliminación se rechaza mientras haya un controlador activo en la campaña.\n\nTrabajo '
        'continuo y ambos proveedores:\n    & $reprosePython kaizen.py gestionar motores reprose --campaña '
        '"$reproseCampaign" --proveedor codex --segundo_plano --trabajadores 2 --salida_json\n    & $reprosePython '
        'kaizen.py gestionar motores reprose --campaña "$reproseCampaign" --proveedor claude --segundo_plano '
        '--trabajadores 2 --salida_json\nEjecuta un comando solo o uno de cada proveedor a la vez sobre la misma '
        'campaña. No dupliques un inicio activo. Los proveedores comparten asignaciones de archivos disjuntas y el '
        'límite de trabajadores de la máquina. Omite --máximo_de_archivos para trabajo continuo; un controlador espera '
        'mientras otros tienen archivos de su partición y termina cuando allí no queda nada listo ni asignado. Agrega '
        '--controladores N solo con --segundo_plano; N está entre 1..64 y --trabajadores se aplica a CADA controlador. '
        '--máximo_de_archivos también se aplica por controlador, cuenta las asignaciones fallidas y permite las '
        'reparaciones configuradas dentro de cada archivo. Omite --segundo_plano para un controlador en primer plano; '
        'entonces --salida_json calla hasta el resultado final.\n\nConfiguración y requisitos previos:\nUsa una CLI '
        'instalada y autenticada de '
        'Codex o Claude Code para el proveedor elegido. Cualquiera de los arneses invocadores puede seleccionar '
        'explícitamente cualquiera de los proveedores. En Windows, el descubrimiento de Claude compara la instalación '
        'nativa del usuario, el PATH guardado actual y el PATH heredado, y selecciona la CLI verificada más reciente. '
        'provider_executable en el resultado informa su ruta, versión y origen del descubrimiento; tanto el '
        'controlador como los ejecutores usan ese ejecutable. Un PATH desactualizado de la terminal no requiere '
        'ajustes manuales temporales. REPROSE_CLAUDE_EXECUTABLE permite fijar explícitamente una ruta absoluta '
        'existente de ejecutable. El descubrimiento no instala software, modifica PATH ni verifica acceso a cuentas o '
        'modelos.\n\nEn configuration.toml, [reprose_engine.codex] y [reprose_engine.claude] establecen por separado '
        'enabled, runner_model, runner_effort, controller_model, controller_effort y max_workers_per_controller. El '
        'controlador de IA debe autorizar la preparación antes de que comiencen los ejecutores y permanece en espera '
        'entre llamadas de supervisión. Omitir --trabajadores utiliza el límite configurado del proveedor, acotado por '
        '[reprose_engine].max_total_workers; los controladores existentes consumen esa capacidad compartida. Las '
        'opciones no pueden habilitar un proveedor desactivado ni superar ninguno de los límites. Los cambios de '
        'configuración se aplican a controladores nuevos.\n\nDetener, archivos apartados y purga:\n    & '
        '$reprosePython kaizen.py gestionar motores reprose --apagar "$reproseCampaign" --salida_json\nEl apagado '
        'solicita a todos los controladores activos de esta campaña, incluidos ambos proveedores, que dejen de asignar '
        'trabajo y terminen lo que está en curso. Devuelve el control antes de que finalice ese vaciado; espera los '
        'registros terminales y la ausencia de controladores activos en la GUI antes de reiniciar. Para una '
        'terminación inmediata con controles:\n    & $reprosePython kaizen.py gestionar motores reprose --detener '
        '"$reproseCampaign" --salida_json\nInspecciona absence_proven, ownership_retained y termination_failures en el '
        'resultado; una solicitud por sí sola no demuestra limpieza. Después de una terminación correcta, repite el '
        'inicio elegido con --campaña: los archivos que tenía un controlador detenido vuelven a listo cuando termina '
        'su fila o caducan sus concesiones, así que no hace falta un comando independiente de recuperación. Si una '
        'ejecución termina bloqueada, inspecciona last_result y required_action antes de reintentar.\nUn archivo cuya '
        'salida se rechaza dos veces queda apartado con sus hallazgos mientras los demás archivos continúan; una '
        'ejecución cuyo trabajo restante son solo archivos apartados termina con set-aside. El estado enumera los '
        'archivos apartados con el valor de --ruta-relativa que acepta reprocesar, y reprocesar inspecciona uno:\n    '
        '& $reprosePython -m kaizen_components.reprose_engine.campaign.campaign_commands --campaña '
        '"$reproseCampaign/campaign.json" estado\n    & $reprosePython -m '
        'kaizen_components.reprose_engine.campaign.campaign_commands --campaña "$reproseCampaign/campaign.json" '
        'reprocesar --ruta-relativa "<archivo apartado>"\nDespués de corregir la causa, repite reprocesar con '
        '--aplicar para devolver el archivo a listo y luego repite el inicio elegido. Este asistente recibe --campaña '
        'ANTES del subcomando, y reprocesar no inicia trabajadores. Cuando todas las tareas están terminadas u '
        'omitidas y ningún controlador está activo, purgar elimina las filas de la campaña de la base de datos de '
        'campañas; ambas carpetas de la campaña permanecen:\n    & $reprosePython -m '
        'kaizen_components.reprose_engine.campaign.campaign_commands --campaña "$reproseCampaign/campaign.json" '
        'purgar\nAnte controller-paused, proveedores no disponibles, cambios en herramientas, bloqueos de propiedad o '
        'limpieza no demostrada, sigue el required_action devuelto; no reintentes a ciegas ni elimines evidencia de '
        'campaña.\nCon DENIED_ENGINE_LAUNCH, recovery_findings identifica cada diario pendiente, sus PID y la '
        'evidencia faltante. La antigüedad de un diario o la ausencia de un PID por sí solas no demuestran la limpieza '
        'de procesos descendientes. Las transferencias demostradas y los rechazos de inicio se concilian en el '
        'siguiente inicio sin editar diarios manualmente.\n\nLos controladores de Windows en segundo plano esperan la '
        'confirmación del inicio antes de trabajar en la campaña. Si el lanzador se interrumpe antes de confirmar, el '
        'siguiente inicio resuelve automáticamente sus trabajos exactos de inicio bajo propiedad y conserva los '
        'comprobantes de recuperación. Esta recuperación nunca cancela un controlador en ejecución cuyo inicio ya fue '
        'confirmado. Para comprobar y reparar registros de inicio sin consumir uso del proveedor ni empezar trabajo:\n '
        '   & $reprosePython kaizen.py gestionar motores reprose --recuperar_inicios "$reproseCampaign" --simular '
        '--salida_json\n    & $reprosePython kaizen.py gestionar motores reprose --recuperar_inicios '
        '"$reproseCampaign" --salida_json\nPREVIEW no cambia nada; RECOVERED significa que la recuperación del inicio '
        'fue correcta, y retired_receipts identifica la evidencia conservada. La recuperación no inicia controladores '
        'ni ejecutores, no asigna archivos y no requiere seleccionar proveedor. No elimina solicitudes de detención. '
        'Si la evidencia está incompleta, la denegación identifica los hallazgos restantes.\n\nReglas de '
        'argumentos:\nSelecciona exactamente UNA acción: --crear_campaña, --renombrar_campaña, --eliminar_campaña, '
        '--listar_campañas, --buscar_campañas, --campaña, --recuperar_inicios, --apagar, --detener, '
        '--listar_plantillas, --validar_plantillas, --explicar_contenido, --previsualizar_plantillas o '
        '--activar_plantillas. Usa --flag VALUE o --flag=VALUE para opciones con valor; los interruptores no reciben '
        'valor. No repitas opciones.\n--renombrar_campaña recibe dos valores como dos argumentos, <campaign ID> '
        '<campaign name>, y no admite la forma con =. --directorio_de_entrada/--modo/--fragmentos corresponden a '
        '--crear_campaña; --límite, al listado o la búsqueda; las opciones de proveedor, trabajadores e inicio, a '
        '--campaña. --simular acompaña a --campaña o --recuperar_inicios. El listado puede estar incompleto: '
        'complete=false y warnings identifican directorios excluidos, mientras los resultados legibles siguen siendo '
        'utilizables. Ejecuta esta ayuda como kaizen.py gestionar motores reprose --ayuda, sin opciones de acción '
        'previas.\n\nPlantillas de contenido: inspecciona la clasificación antes de consumir uso del modelo. Todas las '
        'acciones de diagnóstico funcionan sin credenciales ni CLI de proveedores.\n    & $reprosePython kaizen.py '
        'gestionar motores reprose --listar_plantillas --salida_json\n    & $reprosePython kaizen.py gestionar motores '
        'reprose --validar_plantillas --salida_json\n    & $reprosePython kaizen.py gestionar motores reprose '
        '--explicar_contenido "$reproseCampaign" --ruta_relativa "library-api/references/encoding.md" --salida_json\n  '
        '  & $reprosePython kaizen.py gestionar motores reprose --previsualizar_plantillas "$reproseCampaign" '
        '--salida_json\nLas definiciones residen en kaizen_components/reprose_engine/content_templates/. profiles.toml '
        'selecciona el perfil predeterminado y los paquetes habilitados; los archivos nuevos de esos paquetes se '
        'descubren automáticamente.\n\nAgrega casos de prueba positivos, negativos y mixtos, valida, inspecciona la '
        'propiedad y luego genera una vista previa. La explicación usa las definiciones actuales del repositorio; una '
        'campaña activa conserva su instantánea retenida. Las plantillas también controlan la elegibilidad de unidades '
        'de prosa, los fragmentos breves y la presentación de solicitudes y reparaciones al ejecutor. La explicación '
        'incluye partes editables e inmutables ordenadas y decisiones de política.\n\nLa vista previa enumera '
        'intervalos protegidos y reescribibles modificados y assignment_changes (incluida la agrupación), informa '
        'lecturas incompletas y devuelve next_command para la activación exacta. Inspecciona esos cambios antes de '
        'ejecutar next_command. La activación requiere controladores en estado resuelto y no inicia trabajo. Para una '
        'migración inicial del catálogo, proporciona --informe_de_referencia <ownership.jsonl.gz> de la captura previa '
        'a la migración tanto en la vista previa como en la activación; las activaciones posteriores usan '
        'automáticamente la base retenida.\n\nPara revertir definiciones, genera una vista previa con '
        '--sha256_del_catálogo <retained-digest>, inspecciona los cambios de propiedad y luego ejecuta el comando de '
        'activación devuelto. Los algoritmos de coincidencia siguen correspondiendo a la versión instalada del '
        'motor.\n\nSon opciones de acción independientes: no agregues --campaña, --proveedor, --trabajadores, '
        '--segundo_plano ni --simular a una acción de plantillas. --listar_plantillas y --validar_plantillas son '
        'interruptores; las demás acciones de plantillas reciben una ruta de campaña. Usa --salida_json para salida no '
        'interactiva y comprueba $LASTEXITCODE. Un diagnóstico exitoso no equivale a un documento terminado.\n'
    ),
    'help.leaf.manage.graph.rebuild': (
        'Lee las fuentes sin ejecutarlas ni instalarlas, toma los commits más recientes según knowledge_graph.history_commits cuando el historial de Git está disponible y escribe el almacén en la carpeta de '
        'Kaizen del proyecto en el que se ejecuta kaizen.py ($KAIZEN para Kaizen mismo, o $DEVROOT/PROJECTS/Kaizen_<project folder name> en los demás casos), en db/graph/knowledge.db para la carpeta propia de '
        'ese proyecto y en db/graph/<checkout id>/knowledge.db para cualquier otra, con su registro y la página bajo graph/knowledge/<checkout id> en la misma carpeta.\n'
        '\n'
        'Los archivos actuales siguen knowledge_graph.source_policy, incluidos los archivos .gitignore locales y las exclusiones explícitas. Git es opcional. Cuando no está disponible, la carpeta actual '
        'igualmente se construye; los cuadros de commits almacenados previamente se conservan y se marcan como no verificados contra el Git actual. El informe indica el motivo de indisponibilidad del '
        'historial y la cobertura de lenguajes y configuración TypeScript de cada revisión.\n'
        '\n'
        'Los commits disponibles siguen el orden de ascendencia, nunca la marca de tiempo de registro del commit: una fusión sigue a sus padres y HEAD es el commit más reciente. El cuadro de la carpeta actual '
        'sigue al historial conservado.\n'
        '\n'
        'El almacén y la página nuevos se verifican antes del primer cambio activo, y cada paso activo se comprueba; un paso fallido restaura el almacén, la página y el registro anteriores desde copias de '
        'recuperación y los verifica, o informa la inconsistencia e identifica las copias que no pudieron restaurarse. La publicación no es resistente a fallos abruptos ni protege a lectores simultáneos.'
    ),
    'help.leaf.manage.graph.reconcile': (
        'Los archivos actuales siempre se vuelven a extraer bajo la política de fuentes configurada. Cuando Git está disponible, se conservan los commits almacenados aún presentes, se agregan los commits '
        'faltantes de la ventana configurada y ese historial combinado se ordena por ascendencia: un commit cuyo cuadro almacenado hizo el mismo extractor se lee del almacén, y cada otro commit se extrae. '
        'Cuando Git o un objeto de commit conservado no están disponibles, se preservan los cuadros de commits '
        'almacenados y su historial se marca como no verificado. La conciliación también aplica el contrato de relaciones entre fuentes y llamadas a los cuadros conservados, y el informe indica el intervalo '
        'conservado y los límites.'
    ),
    'help.leaf.manage.graph.return': (
        'La respuesta también indica la instantánea leída con su cobertura de lenguajes y vacíos de extracción. Se rechaza una copia de trabajo sin grafo, indicando `gestionar grafo seleccionar` como acción '
        'obligatoria, y se rechaza un almacén cuyos datos de construcción no coinciden con su registro, indicando cada comprobación fallida y `gestionar grafo reconstruir`. Una discrepancia del contrato de '
        'relaciones requiere `gestionar grafo conciliar` antes de leer.'
    ),
    'help.leaf.manage.graph.search': (
        'El recorrido comienza en la revisión más reciente o en --revisión. --consulta resuelve según la regla de selección inicial y --id identifica un ID exacto de nodo del grafo de fuentes.\n'
        '\n'
        'El modo de vecindad sigue las llamadas hasta la profundidad configurada y omite nodos centrales solo cuando knowledge_graph.skip_hubs está habilitado, indicando cada omisión; el modo de impacto sigue '
        'las llamadas entrantes, nunca omite y marca cada ruta como resuelta o candidata: efectos posibles, sin garantía de exhaustividad.\n'
        '\n'
        'La respuesta enumera una fila por nodo y por arista, todos los límites y omisiones, la instantánea leída con su cobertura de lenguajes y vacíos de extracción, y su vigencia frente al árbol de fuentes '
        'de la copia de trabajo.\n'
        '\n'
        'Se rechaza una copia de trabajo sin grafo, indicando `gestionar grafo seleccionar` como acción obligatoria, y se rechaza un almacén cuyos datos de construcción no coinciden con su registro, indicando '
        'cada comprobación fallida y `gestionar grafo reconstruir`. Una discrepancia del contrato de relaciones requiere `gestionar grafo conciliar` antes de leer.'
    ),
    'help.leaf.manage.graph.select': (
        'El informe también indica la identidad del proyecto y del árbol de trabajo, la ruta de la página y la página de selección que enumera cada copia de trabajo registrada cuya página comparte su carpeta '
        'graph/knowledge.\n'
        '\n'
        'La vigencia compara el manifiesto de archivos actuales seleccionado y los hashes de las fuentes analizadas independientemente de Git. La disponibilidad de Git y el historial se informan por separado, '
        'con estado de cabecera y modificaciones desconocido cuando no está disponible. No se inicia nada. La carpeta seleccionada es --repositorio o, en su defecto, el proyecto activo al que sirve el arnés.\n'
        '\n'
        'Un grafo registrado se carga solo cuando su registro identifica esa carpeta y su propia ruta de almacén, y el almacén coincide con el registro por proyecto de construcción, marca de construcción, '
        'cabecera, indicador de modificaciones, sha256 de entrada y sha256 del almacén; de lo contrario se rechaza la selección, indicando cada comprobación fallida y gestionar grafo reconstruir. Un grafo '
        'almacenado que requiere actualizar el contrato de relaciones se rechaza con gestionar grafo conciliar como acción obligatoria. La vigencia de la huella de fuentes se comprueba por separado.\n'
        '\n'
        'Una página cuya ubicación registrada difiere, que falta o que no coincide con su sha256 registrado se genera de nuevo a partir del almacén verificado y se publica en la misma llamada, restaurando la '
        'página de estado. Una carpeta en otra unidad se muestra bajo la raíz declarada que la contiene; los comandos sugeridos entrecomillan su ruta de repositorio como una sola palabra de la terminal.'
    ),
    'help.leaf.manage.graph.wiki': (
        'Cada página indica para qué sirve su carpeta según el docstring del paquete, enlaza la página de cada subcarpeta con la primera oración de su docstring, lista los archivos de la carpeta con '
        'la primera oración de cada docstring, nombra las áreas de comandos cuyo manejador alcanza la carpeta mediante llamadas resueltas y cuenta las llamadas que hace a otras carpetas y las que '
        'recibe de ellas, todo según la revisión más reciente del grafo. Solo las carpetas cuyo árbol contiene código tienen página, y la página raíz CODEBASE_WIKI.md lleva a las carpetas superiores. '
        'Una construcción deja la carpeta de la wiki fuera del grafo, de modo que el grafo nunca la vuelve a leer.\n'
        '\n'
        'Un grafo que falta o que no coincide con su registro se rechaza como lo rechaza gestionar grafo buscar; la respuesta da la vigencia del grafo junto a las páginas, así que ejecuta '
        'gestionar grafo conciliar primero cuando está desactualizado. La comprobación nombra las páginas desviadas, faltantes y ajenas.\n'
        '\n'
        'Seleccione una acción: --regenerar o --comprobar. Sin acción se muestra esta ayuda. Las dos acciones no pueden combinarse.'
    ),
    'help.leaf.manage.model.probe': (
        'Con --id, sondea únicamente ese punto de conexión, aunque esté deshabilitado. Sin --id, sondea los backends locales configurados, cargando los pesos '
        'cuando corresponda, y luego todos los puntos de conexión habilitados.\n\nEl resultado de cada punto de conexión incluye en advertised_models los ids de '
        'modelos que enumera en <base_url>/models. model_advertised informa si su modelo registrado figura en esa lista. La fila del punto de conexión guarda '
        'ambos campos junto con health y last_probe.\n\nUna lista de modelos no disponible o malformada establece advertised_models y model_advertised en null; '
        'no reemplaza el estado de salud medido de forma independiente. Inspeccione los resultados de los carriles y la configuración del punto de conexión '
        'cuando falle un sondeo.'
    ),
    'help.leaf.manage.projects.initialize': (
        'La carpeta de Kaizen contiene db, work, docs, generation, user, runtime, lint y graph. Al volver a ejecutarse, crea solo lo que falta; tras un rechazo por discrepancia, vincula esta carpeta con la '
        'carpeta de Kaizen existente. No se escribe nada en la carpeta del proyecto.'
    ),
    'help.leaf.manage.rules.edit': 'Los cambios de elementos requieren entity_id y id_de_revisión_esperada. --aplicar acepta id_de_solicitud y aplicación; las ediciones de documentos son operaciones aprobadas en Alcance.',
    'help.leaf.manage.rules.hash': '--aplicar requiere una aplicación aprobada exacta, o id_de_solicitud más recuperación reanudar o restaurar. Las escrituras de borradores calculan los hashes automáticamente.',
    'help.leaf.manage.rules.return': (
        'Utilice --id con una entidad, revisión o ID visible calificado por documento; --estado borrador o historial selecciona revisiones no publicadas o históricas. --id_de_documento por sí solo devuelve la '
        'revisión publicada de ese documento: ruta, metadatos, estructura envolvente, file_sha256 y miembros ordenados.'
    ),
    'help.leaf.manage.rules.search': 'Utilice --distinguir_mayúsculas para respetar exactamente mayúsculas y minúsculas. Los resultados permiten navegación acotada; `gestionar reglas devolver` recupera el texto exacto.',
    'help.leaf.manage.rules.sync': 'El HTML de diseño marcado utiliza una aplicación de documento aprobada.',
    'help.mode_fields_heading': 'campos dependientes del modo (combinaciones obligatorias indicadas arriba):',
    'identifier.authored_item': 'ENTITY_OR_REVISION_ID',
    'identifier.configuration': '<cfs_... o una clave de configuración>',
    'identifier.content_store': 'cs_...',
    'identifier.default': 'ID',
    'identifier.evidence': '<qv_..., qe_... o qr_...>',
    'identifier.generative_run': 'gen_...',
    'identifier.harness': 'codex',
    'identifier.model': 'be_...',
    'identifier.node': '<id-de-nodo>',
    'identifier.report': '<id-de-informe-generado>',
    'prompt.gotcha.create': '¿El propietario del proyecto dio permiso explícito para crear esta PRECAUCIÓN? {affirmative} o {negative} (también se acepta yes)',
    'prompt.gotcha.revise': '¿El propietario del proyecto dio permiso explícito para revisar esta PRECAUCIÓN? {affirmative} o {negative} (también se acepta yes)',
    'reference.action.collision': 'Asigne a los selectores rutas distintas bajo normalización Unicode NFC y comparación sin distinción de mayúsculas, o resuelva la ruta existente en conflicto; luego vuelva a intentar. El directorio languages está reservado para traducciones.',
    'reference.action.language': 'Utilice un nombre de paquete de idioma que comience con una letra ASCII minúscula y contenga solo letras ASCII minúsculas, dígitos o guiones bajos; evite nombres de dispositivos reservados de Windows.',
    'reference.action.path': 'Corrija el selector afectado o restaure la ruta afectada como un directorio o archivo común; luego vuelva a intentar la generación de referencias y conserve intactos los árboles de otros idiomas.',
    'reference.error.collision': 'Las rutas de referencia de {language}, {path} y {other_path}, entran en conflicto.',
    'reference.error.language': 'El nombre de idioma {language} no puede seleccionar un directorio de referencia: {path}.',
    'reference.error.path': 'No se puede generar la referencia de {language} en {path}: {reason}.',
    'reference.reason.directory': 'se requiere un directorio en esta ruta',
    'reference.reason.file': 'se requiere un archivo común en esta ruta',
    'reference.reason.redirect': 'la ruta es un enlace o se redirige a otra ubicación',
    'reference.reason.selector': 'el selector no es un componente portable de nombre de archivo',
    'reference.required_action': 'seleccione exactamente una opción entre {regenerate} y {check}; omita ambas para ver la ayuda',
    'runtime.manage.adapters.gui.campaign_root': 'indica {flag_campaign_root} <ruta>, o establece REPROSE_CAMPAIGN_ROOT, y vuelve a enviar la solicitud',
    'runtime.manage.adapters.gui.log_recovery': 'lee la última línea del registro, corrige lo que indica y vuelve a enviar la solicitud',
    'runtime.manage.adapters.gui.multiple_selection': '{value} opciones de interfaz',
    'runtime.manage.adapters.gui.no_selection': 'ninguna opción de interfaz',
    'runtime.manage.adapters.gui.one_window': 'una sola opción de interfaz abre una ventana, y se indicó {chosen}',
    'runtime.manage.adapters.gui.required_selection': 'indica exactamente una de {flags}',
    'runtime.manage.adapters.gui.root_conflict': 'indica {flag_campaign_root} solo con {flag_reprose}, la ventana que lee una raíz de campaña, u omite esa opción para abrir la ventana {name}',
    'runtime.manage.adapters.gui.root_directory': 'la raíz de campaña no es un directorio: {value}',
    'runtime.manage.adapters.gui.root_location': 'indica una {flag_campaign_root} dentro de una carpeta asignada {campaigns}/<id de campaña>/ o {work}/<id de campaña>/ y vuelve a enviar la solicitud',
    'runtime.manage.adapters.gui.root_outside': 'la raíz de campaña está fuera de todas las raíces declaradas: {value}',
    'runtime.manage.adapters.gui.running': 'la ventana {name} se ejecuta de forma independiente con pid {pid}; salida en {value}',
    'runtime.manage.adapters.gui.startup_exit': 'la ventana {name} terminó con el estado {status} durante el inicio; su salida está en {value}',
    'runtime.manage.records.annotation_purge_ids': 'indica los ids de las anotaciones que se eliminarán en una lista de ids no vacía',
    'runtime.manage.records.gotcha_existing': 'revisa la precaución existente para esta lección',
    'runtime.manage.records.gotcha_plan_existing': 'indica un plan existente u omite fix_plan_id',
    'runtime.manage.records.gotcha_plan_id': 'indica fix_plan_id como un id de plan no vacío u omítelo',
    'runtime.manage.records.gotcha_plan_missing': 'indica un plan existente u omite fix_plan_id hasta que exista uno',
    'runtime.manage.records.learned_promoted': 'lección desde la que se promueve la precaución',
    'runtime.manage.area.unavailable': 'esta área está en desarrollo; no se atienden invocaciones hasta que la función esté diseñada',
    'runtime.manage.purge.action_invalid': 'usa --action plan o --action apply',
    'runtime.manage.purge.action_required': 'vuelve a enviar la solicitud con --action plan|apply',
    'runtime.manage.purge.confirmation_required': 'vuelve a enviar la solicitud con --confirm-plan igual al plan_sha256 guardado',
    'runtime.manage.purge.current_plan_changed': 'vuelve a ejecutar `{command_manage_database_purge}` con action plan y luego aplica el plan nuevo y confirma su plan_sha256',
    'runtime.manage.purge.derived_state': 'reconstruye el estado derivado o vectorial mediante el ciclo de vida tipado que lo administra',
    'runtime.manage.purge.owning_root': 'selecciona el registro raíz ordinario del que dependen los registros; `{command_manage_database_purge}` incluye todos sus descendientes estructurales',
    'runtime.manage.purge.payload_file': 'proporciona la especificación de destinos o el plan guardado mediante --payload-json-file',
    'runtime.manage.purge.payload_invalid': 'escribe un único objeto JSON válido en el archivo de entrada',
    'runtime.manage.purge.payload_object': 'escribe un único objeto JSON en el archivo de entrada',
    'runtime.manage.purge.payload_root': 'la raíz de los datos de entrada no es un objeto',
    'runtime.manage.purge.plan_invalidated': 'vuelve a ejecutar `{command_manage_database_purge}` con action plan sobre la base de datos actual',
    'runtime.manage.purge.plan_stale': 'vuelve a ejecutar `{command_manage_database_purge}` con action plan y confirma el nuevo hash exacto',
    'runtime.manage.purge.plan_version': 'aplica únicamente un plan completo emitido por esta versión de `{command_manage_database_purge}`',
    'runtime.manage.purge.primary_key': 'elimina registros solo de tablas con una clave primaria declarada',
    'runtime.manage.purge.record_id_type': 'los ids de registros deben ser cadenas de texto no vacías o enteros',
    'runtime.manage.purge.record_ids_empty': 'proporciona una lista record_ids no vacía',
    'runtime.manage.purge.record_missing': 'inspecciona la tabla actual y vuelve a generar el plan con ids de registros existentes',
    'runtime.manage.purge.references_cycle': 'repara el manifiesto REFERENCES antes de eliminar registros',
    'runtime.manage.purge.retained_rows': 'las filas conservadas de tests/temp son inmutables y no se pueden eliminar',
    'runtime.manage.purge.stable_root': 'selecciona un registro ordinario propietario con un único id de registro estable',
    'runtime.manage.purge.table_missing': 'ejecuta `{command_manage_database_reconcile}` y vuelve a generar el plan con el esquema declarado',
    'runtime.manage.purge.target_shape': 'cada destino debe ser un objeto con table y record_ids',
    'runtime.manage.purge.target_table': 'selecciona únicamente una tabla raíz ordinaria del manifiesto del esquema actual',
    'runtime.manage.purge.targets_example': 'proporciona --payload-json-file con {"targets":[{"table":"plans","record_ids":["PLAN_ID"]}]}',
    'runtime.manage.purge.timestamp_missing': 'falta la marca de tiempo',
    'runtime.manage.purge.timestamp_timezone': 'la marca de tiempo no tiene zona horaria',
    'runtime.manage.purge.transaction_rolled_back': 'la transacción se revirtió; vuelve a ejecutar `{command_manage_database_purge}` con action plan',
    'runtime.manage.purge.transaction_unchanged': 'la transacción no cambió nada: vuelve a ejecutar `{command_manage_database_purge}` con action plan y luego aplica el plan que devuelva',
    'help.leaf.manage.languages.map': (
        'Usa --generar para descubrir paquetes por sus metadatos de idioma. Cada archivo fuente debe declarar su idioma y función. Sin opciones, o con --help inmediatamente después del verbo, muestra ayuda sin escribir. Genera docs/LANGUAGE_MAP.md para el '
        'inglés y docs/languages/<idioma>/LANGUAGE_MAP.md para cada otro idioma con paquete, cada uno en su propio idioma. Excluye cachés, estado y enlaces. Un error identifica archivo, campo, ejemplo y acción; conserva el mapa anterior.\n\n'
        'La respuesta incluye translation_drift: cuenta los documentos que fija el SOURCES.json del idioma y enumera los que tienen la fuente o la traducción modificada desde su registro, cuyo encabezado nombra otro resumen de la fuente o que faltan, además de los documentos en inglés junto a una fuente registrada que no tienen traducción; el mapa también los enumera.'
    ),
    'language_map.error': 'No se pudo generar el mapa en {path}: {reason}.',
    'language_map.success': 'Mapa de idiomas: {path}; carpetas: {folders}.',
    'language_map.drift': 'Desviación de las traducciones: {current} de {documents} documentos vigentes; fuente modificada: {source_changed}; traducción modificada: {translation_changed}; encabezado desactualizado: {header_stale}; faltantes: {missing}; sin traducir: {untranslated}.',
    'language_map.reason.permission': 'falló el acceso al archivo o su reemplazo',
    'language_map.action.permission': 'Comprueba la ruta indicada y sus permisos; vuelve a intentarlo.',
    'language_map.reason.encoding': 'texto UTF-8 inválido',
    'language_map.action.encoding': 'Guarda el archivo indicado como UTF-8 válido y vuelve a intentarlo.',
    'language_map.reason.data': 'datos estáticos de idioma inválidos',
    'language_map.action.data': 'Corrige la declaración PACK o TSV indicada y vuelve a intentarlo.',
    'language_map.reason.duplicate': 'clave o entrada de manifiesto duplicada',
    'language_map.action.duplicate': 'Elimina la declaración duplicada del paquete indicado.',
    'language_map.reason.manifest': 'miembro del manifiesto inválido o ausente',
    'language_map.action.manifest': 'Repara el manifiesto PARTS indicado y sus referencias PACK.',
    'language_map.reason.path': 'ruta o tipo de archivo no seguro',
    'language_map.action.path': 'Usa directorios y archivos normales dentro de la raíz de instalación.',
    'language_map.reason.collision': 'las rutas coinciden al comparar nombres portables',
    'language_map.action.collision': 'Asigna nombres distintos a las rutas en conflicto y vuelve a intentarlo.',
    'language_map.reason.reference': 'faltan los datos de referencia en inglés',
    'language_map.action.reference': 'Proporciona la referencia en inglés del componente antes de comparar traducciones con claves.',
    'language_map.reason.filesystem': 'el área temporal y el destino están en sistemas de archivos distintos',
    'language_map.action.filesystem': 'Mantén work y el destino en el mismo sistema de archivos para el reemplazo atómico.',
    'language_map.reason.cleanup': 'falló la limpieza del archivo temporal',
    'language_map.action.cleanup': 'Inspecciona la ruta de trabajo indicada y elimina solo el archivo temporal del mapa después de resolver el acceso.',
    'language_map.metadata_error': 'Metadatos de idioma inválidos en {path}, campo {field}.',
    'language_map.metadata_action': 'Corrige el encabezado indicado según el ejemplo y usa el idioma de la carpeta; vuelve a generar el mapa.',
}
