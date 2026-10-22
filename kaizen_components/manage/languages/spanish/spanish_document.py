# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish catalogue text for manage: document."""

from __future__ import annotations

PACK: dict[str, str] = {
    'doc.title': 'Mapa de comandos de la CLI de Kaizen',
    'doc.intro': '`kaizen.py` es la única CLI determinista mediante la cual cada anfitrión de agentes lee y escribe registros de Kaizen. Su interfaz pública es `kaizen.py <familia> <área> <verbo> [opciones del comando]`: tres selectores que coinciden por nombre sin distinguir mayúsculas de minúsculas y nunca se abrevian. La ayuda es jerárquica en todos los niveles (`kaizen.py alcance --ayuda`, `kaizen.py alcance plan crear --ayuda`).',
    'doc.family.scope.role': 'Convierte la intención y la evidencia en planes. Desarrollo iterativo de especificaciones, supuestos y criterios de aceptación.',
    'doc.family.adapt.role': 'Cambia el sistema mediante trabajo acotado. Ejecución, contratos, parches, scripts y artefactos.',
    'doc.family.verify.role': 'Decide si el resultado funciona. Decisión de continuar o detenerse, pruebas y hallazgos estructurados.',
    'doc.family.manage.role': 'Mantiene utilizables los datos del trabajo. Registros, hashes, bloqueos de fuentes, informes, políticas y motores relacionados.',
    'doc.family.improve.role': 'Decide qué mejorar a continuación. Retrospectiva, prioridades del siguiente ciclo y trabajo promovido.',
    'doc.column.family': 'Familia',
    'doc.column.purpose': 'Propósito',
    'doc.column.verb': 'Verbo',
    'doc.column.meaning': 'Significado',
    'doc.column.argument': 'Argumento',
    'doc.column.requires': 'Requiere',
    'doc.column.area': 'Área',
    'doc.column.use_for': 'Uso',
    'doc.column.open': 'Abrir',
    'doc.page.routes': 'Abra la página de una familia para consultar sus áreas, el índice de un área para elegir un verbo y leer su flujo de trabajo compartido, y luego la página del verbo para ver uso, argumentos, ejemplos y recuperación.',
    'doc.page.family_title': 'kaizen.py {family}',
    'doc.page.area_title': 'kaizen.py {family} {area}',
    'doc.page.verb_title': 'kaizen.py {family} {area} {verb}',
    'doc.page.verb_routes': 'Abra la página de un verbo para consultar su referencia completa de comandos.',
    'doc.page.area_route': '[Índice del área y verbos disponibles]({page}).',
    'doc.page.prerequisites': 'Lea el [flujo de trabajo del área y los requisitos previos compartidos]({page}) antes de utilizar este comando.',
    'doc.page.usage': 'Uso: `kaizen.py {family} {area} {verb} [opciones]`',
    'doc.page.example': 'Ejemplo: `{example}`',
    'doc.requires.flag': 'opción',
    'doc.requires.required': 'campo obligatorio',
    'doc.requires.optional': 'campo opcional',
    'doc.manage.intake.detail': (
        'Para la incorporación de YouTube, registre el almacén `youtube-ingest/v1` en `db/ingest.db` y el almacén `youtube-digest/v1` en `db/digest.db`; cada '
        'archivo contiene filas tipadas. Prepare un JSON de transcripción de `generation/transcriptor/YT_transcripts/<channel>/<video>/`, indicando opcionalmente '
        'su manifiesto de fotogramas. La clave predeterminada del paquete es `youtube/<video_id>/<track>/<language>`.\n\n`adaptar fuente adecuar` devuelve '
        'unidades acotadas con filtros opcionales de clase, texto y tiempo. Los intervalos temporales de subtítulos incluyen su inicio y excluyen su fin; los '
        'tiempos de fotogramas coinciden exactamente. `adaptar fuente presentar` registra un enunciado, una relación support/contradiction/context, una '
        'justificación y 1..100 claves de unidades distintas bajo una revisión exacta de investigación, con pertenencia opcional a una tarea o pregunta.\n\n'
        '`verificar fuente comprobar` comprueba los hashes del paquete y los recursos actuales. La admisión requiere un comprobante de conformidad de fuente '
        '`VERIFIED_ACCEPTABLE` sin hallazgos que identifique `candidate_id`, `object_sha256`, `to_store_id` y `object_key`. La admisión conserva los datos '
        'estructurados y el linaje; los recursos de origen permanecen en sus rutas originales. La superposición temporal y la fidelidad de la fuente no '
        'demuestran apoyo semántico. `gestionar incorporación conciliar` informa desviaciones y solicitudes pendientes sin reintentarlas.'
    ),
    'doc.engine.lead': 'Un argumento selecciona la acción por invocación; `--ayuda` las explica todas.',
    'doc.engine.create_campaign.requires': 'un nombre de campaña de 3 a 4 sustantivos en minúsculas unidos por guiones bajos; `--directorio_de_entrada`',
    'doc.engine.create_campaign.purpose': (
        'Crea una campaña a partir de los documentos bajo `--directorio_de_entrada`, donde nunca escribe. El ID de '
        'campaña es `<yyyyMMddHHmm>_<name>`: `generation/reprose/campaigns/<campaign ID>/` contiene `campaign.json`, '
        '`manifest.json` y `policy.json`, y `work/<campaign ID>/` contiene el trabajo de la campaña. La base de datos '
        'de campañas registra la campaña, su nombre y una tarea de redacción por archivo del manifiesto. La respuesta '
        'contiene el ID, el nombre y ambas carpetas. El supervisor de sucesión crea una campaña faltante mediante la '
        'misma ruta de creación.'
    ),
    'doc.engine.rename_campaign.requires': '`<ID de campaña> <nombre de campaña>`, dos valores',
    'doc.engine.rename_campaign.purpose': (
        'Registra un nombre nuevo para una campaña registrada en la base de datos de campañas, el único almacén de su '
        'nombre. El ID, ambas carpetas y todos los archivos de la campaña permanecen; los listados, la búsqueda, el '
        'inicio, la detención, la recuperación, el supervisor y el monitor muestran el nombre nuevo.'
    ),
    'doc.engine.delete_campaign.requires': 'un ID de campaña registrado; `sí` o `yes` en stdin',
    'doc.engine.delete_campaign.purpose': (
        'Pregunta mediante stderr, indicando el ID, el nombre, la carpeta de archivos de campaña y su cantidad de '
        'archivos, y lee una línea de stdin. `sí` o `yes` elimina `generation/reprose/campaigns/<campaign ID>/` y '
        'luego la fila y las tareas de la campaña en la base de datos de campañas; cualquier otra respuesta se rechaza '
        'con `DENIED_ENGINE_DELETE_NOT_CONFIRMED`. La carpeta de trabajo y los documentos de origen permanecen. Un '
        'controlador activo provoca el rechazo antes de la pregunta y otra vez después de la respuesta; una raíz de '
        'origen dentro de la carpeta de archivos de campaña provoca el rechazo antes de la pregunta.'
    ),
    'doc.engine.shards.requires': '`--crear_campaña`, una cantidad positiva',
    'doc.engine.shards.purpose': 'Divide la entrada en fragmentos, de `shard-0` a `shard-N-1` bajo ambas carpetas de campaña, compartiendo un ID de campaña. Los archivos se distribuyen de mayor a menor sobre el fragmento más liviano; cada fragmento recibe un archivo. Los controladores se unen a cada fragmento sujetos al límite compartido de trabajadores configurado. El monitor agrupa los fragmentos por ID de campaña.',
    'doc.engine.mode.requires': '`--crear_campaña`, `archivo` o `fragmento`',
    'doc.engine.mode.purpose': 'Establece el modo de redacción de la campaña. `archivo` reescribe documentos completos y es el valor predeterminado; `fragmento` guarda reescrituras por fragmento que sobreviven a una interrupción, adecuado para documentos demasiado extensos para completarse en una llamada.',
    'doc.engine.list_campaigns.requires': '-',
    'doc.engine.list_campaigns.purpose': (
        'Enumera las campañas legibles por páginas, cada una con su etapa y sus recuentos de tareas; N muestra la '
        'siguiente página y Q termina la paginación. Una carpeta de campaña que la base de datos de campañas no '
        'contiene se marca como no registrada, y una campaña registrada cuyo campaign.json falta se marca como no '
        'encontrada. Se excluyen los directorios inaccesibles con advertencias; complete=false en JSON marca un '
        'inventario incompleto.'
    ),
    'doc.engine.search_campaigns.requires': 'términos básicos de búsqueda',
    'doc.engine.search_campaigns.purpose': 'Busca palabras clave en el ID, el nombre y la habilidad de la campaña; todos los términos proporcionados deben coincidir, sin distinguir mayúsculas de minúsculas.',
    'doc.engine.limit.requires': '`--listar_campañas` o `--buscar_campañas`',
    'doc.engine.limit.purpose': 'Limita cuántas campañas devuelve un listado o una búsqueda. Se enumeran todas las campañas coincidentes si se omite la opción.',
    'doc.engine.campaign.requires': 'ruta a campaign.json o a su directorio',
    'doc.engine.campaign.purpose': (
        'Procesa la campaña indicada en primer plano salvo que se seleccione `--segundo_plano` o `--simular`. '
        '`--proveedor` selecciona Codex o Claude; al omitirlo se detecta el arnés que invoca. Varios proveedores y '
        'controladores reservan archivos distintos mediante la base de datos de campañas, `db/reprose.db`. Cada '
        'controlador se incorpora con sus trabajadores dentro de `reprose_engine.max_total_workers` de '
        '`configuration.toml`, que comparten los controladores activos de esa base de datos. La capacidad insuficiente '
        'se rechaza con `DENIED_ENGINE_LANE_BUDGET`, indicando los titulares y la capacidad libre. Una campaña que la '
        'base de datos no contiene se rechaza antes de que empiece el trabajo.'
    ),
    'doc.engine.workers.requires': '`--campaña`, un entero positivo dentro de los límites configurados',
    'doc.engine.workers.purpose': 'Sobrescribe la cantidad de trabajadores de este controlador. Si se omite, utiliza `max_workers_per_controller` del proveedor, limitado por `max_total_workers`. La sobrescritura no puede eludir un proveedor deshabilitado ni ninguno de los límites.',
    'doc.engine.provider.requires': '`--campaña`, `codex` o `claude`',
    'doc.engine.provider.purpose': 'Selecciona el proveedor del controlador y del ejecutor independientemente del arnés que invoca. Ejecute una invocación por proveedor contra la misma campaña para utilizar ambos simultáneamente. Al omitirlo se detecta el arnés que invoca.',
    'doc.engine.background.requires': '`--campaña`',
    'doc.engine.background.purpose': 'Inicia procesos de controladores independientes y devuelve IDs de procesos, comandos exactos y rutas de registros. El inicio no constituye admisión de trabajadores ni finalización de la campaña: inspeccione los registros devueltos para conocer la admisión de cada proceso hijo al límite compartido y su progreso.',
    'doc.engine.controllers.requires': '`--campaña --segundo_plano`, entero entre 1 y 64',
    'doc.engine.controllers.purpose': 'Establece la cantidad de controladores independientes (valor predeterminado 1). Cada controlador utiliza `--trabajadores` o el valor predeterminado de su proveedor; la suma de trabajadores solicitados debe respetar el límite total. Los controladores existentes siguen consumiendo capacidad compartida.',
    'doc.engine.max_files.requires': '`--campaña`, un entero positivo',
    'doc.engine.max_files.purpose': 'Limita los archivos recién reservados por controlador, incluidos los fallidos. Las reparaciones permanecen dentro de ese archivo. Utilice --trabajadores 1 --máximo_de_archivos 1 para un ensayo pequeño. El controlador termina al alcanzar el límite; al omitirlo trabaja continuamente.',
    'doc.engine.dry_run.requires': '`--campaña` o `--recuperar_inicios`',
    'doc.engine.dry_run.purpose': (
        'Con --campaña, valida la autoridad de la campaña, que la base de datos de campañas contenga la campaña, la '
        'configuración y la recuperación de inicio; luego muestra una vista previa del proveedor seleccionado, la '
        'configuración de modelos, las cantidades de trabajadores y los comandos. Con --recuperar_inicios, comprueba '
        'únicamente la evidencia de inicio conservada sin cambiar archivos. Ninguna forma hace llamadas a modelos, '
        'inicia procesos, reserva archivos ni escribe en la base de datos de campañas. La capacidad se admite cuando '
        'se incorporan los controladores reales.'
    ),
    'doc.engine.recover_launches.requires': 'ruta a campaign.json o a su directorio',
    'doc.engine.recover_launches.purpose': (
        'Concilia traspasos de inicio demostrados o rechazos de inicio y conserva comprobantes bajo '
        'process/controllers/launcher-receipts, sin iniciar controladores, cargar configuración de proveedores ni '
        'reservar trabajo. --simular comprueba la misma evidencia sin cambios. La propiedad no demostrada devuelve '
        'DENIED_ENGINE_LAUNCH con recovery_findings y required_action; nunca elimina evidencia sin resolver.'
    ),
    'doc.engine.shutdown.requires': 'ruta al archivo JSON de la campaña',
    'doc.engine.shutdown.purpose': (
        'Registra una solicitud de detención en la base de datos de campañas en la fila de cada controlador de la '
        'partición de la campaña que no ha terminado; cada controlador activo deja de reservar archivos nuevos, '
        'termina el trabajo en curso y luego sale. Una incorporación posterior continúa el trabajo incompleto.'
    ),
    'doc.engine.stop.requires': 'ruta al archivo JSON de la campaña',
    'doc.engine.stop.purpose': (
        'Detiene árboles de procesos solo después de validar la identidad de creación registrada del proceso y la '
        'propiedad actual. La evidencia faltante impide la terminación. Terminar la fila de un controlador, lo que '
        'devuelve a listo los archivos que tenían sus trabajadores, requiere demostrar la ausencia de descendientes; '
        'una limpieza incierta conserva la fila, y sus archivos vuelven a listo cuando caducan sus concesiones.'
    ),
    'doc.engine.configuration.heading': 'Configuración de Reprose y archivos apartados',
    'doc.engine.configuration.settings': (
        '`configuration.toml` es la autoridad de configuración. `[reprose_engine.codex]` y `[reprose_engine.claude]` declaran seis claves cada uno: `enabled`, '
        '`runner_model`, `runner_effort`, `controller_model`, `controller_effort` y `max_workers_per_controller`. La configuración del ejecutor elige las '
        'llamadas de redacción de fragmentos o archivos. La configuración del controlador elige al supervisor de IA, que debe autorizar la preparación antes de'
        ' que cualquier ejecutor se inicie o reserve trabajo. Revisa resultados y puede pausar reservas nuevas; la verificación determinista sigue decidiendo '
        'la aceptación. El supervisor trabaja durante sus llamadas al proveedor y permanece a la espera entre llamadas.\n\n`[reprose_engine]` declara '
        '`max_total_workers`, `call_timeout_seconds`, `task_timeout_seconds`, `max_repairs`, `provider_failure_limit`, '
        '`automatic_relaunch_limit`, `refresh_ms`, `history_limit`, `heartbeat_seconds` y `stale_seconds`. Las sobrescrituras explícitas de la invocación '
        'tienen precedencia donde se admiten; siguen aplicándose los límites de admisión y las comprobaciones de proveedores deshabilitados. Los controladores '
        'nuevos leen el archivo actual; una llamada activa a un proveedor no cambia silenciosamente a otro modelo.'
    ),
    'doc.engine.configuration.failure': (
        'Un archivo cuya salida rechaza el verificador vuelve a listo detrás del trabajo nuevo, y un segundo rechazo '
        'lo aparta con sus hallazgos; un archivo cuyo paquete no puede construirse se aparta de inmediato. Los demás '
        'archivos continúan. Cuando no queda nada más listo ni reservado en su partición, cada archivo apartado se '
        'ofrece una vez más con sus veredictos borrados. Un controlador sin nada que reservar espera mientras otros '
        'controladores todavía tienen archivos de su partición, y termina cuando allí no queda nada listo ni '
        'reservado: `complete`, o `set-aside` cuando solo quedan archivos apartados. `automatic_relaunch_limit` limita '
        'cuántas veces el supervisor vuelve a iniciar un controlador que terminó con `blocked`.'
    ),
    'doc.engine.configuration.resume': (
        'Inspeccione un archivo apartado con el intérprete del proyecto y `-m '
        'kaizen_components.reprose_engine.campaign.campaign_commands --campaña <campaign.json> reprocesar '
        '--ruta-relativa <exact-manifest-rel>`, que muestra su estado y su cantidad de veredictos. Después de corregir '
        'la causa, agregue `--aplicar` para devolverlo a listo para el siguiente controlador; el comando nunca inicia '
        'uno por sí mismo.'
    ),
    'doc.engine.reprocessing.heading': 'Reprocesamiento de Reprose',
    'doc.engine.reprocessing.preview': (
        'Utilice el intérprete del proyecto y `-m kaizen_components.reprose_engine.campaign.campaign_commands '
        '--campaña <campaign.json> reprocesar --ruta-relativa <exact-manifest-rel>` para inspeccionar un archivo '
        'rechazado, dañado, apartado u omitido. Un archivo terminado vuelve solo cuando su registro de finalización ya '
        'no es válido o el verificador actual rechaza sus parches aceptados, así que se rechaza una finalización sin '
        'problemas, y aplicarlo también requiere `--sha256-de-finalización <digest>`, el hash de su registro de '
        'finalización actual que muestra la inspección. Agregue `--aplicar` para devolver el archivo a listo. El '
        'comando nunca inicia un ejecutor ni cambia referencias fijadas.'
    ),
    'doc.engine.reprocessing.evidence': (
        'Aplicarlo devuelve la tarea de redacción del archivo a listo en una sola transacción de la base de datos con '
        'sus veredictos borrados, y conserva su estado anterior y su registro de finalización como un evento. Se '
        'rechazan un archivo que tiene un trabajador, un archivo que ya espera ser redactado y una relación que no es '
        'una entrada exacta del manifiesto.'
    ),
    'doc.engine.list_templates.requires': 'opción de acción',
    'doc.engine.list_templates.purpose': 'enumera los IDs de plantillas activas, definiciones, perfiles e identidad del catálogo; sin acceso a proveedores',
    'doc.engine.validate_templates.requires': 'opción de acción',
    'doc.engine.validate_templates.purpose': 'valida las definiciones y ejecuta los casos de prueba; devuelve un código distinto de cero si falla; sin escrituras en campañas ni acceso a proveedores',
    'doc.engine.explain_content.requires': '`--ruta_relativa`',
    'doc.engine.explain_content.purpose': 'explica un archivo de origen bajo el catálogo actual del repositorio; acepta un directorio de campaña o campaign.json; solo lectura',
    'doc.engine.preview_templates.requires': 'acción',
    'doc.engine.preview_templates.purpose': 'compara la propiedad completa de la campaña, las asignaciones editables y la agrupación de unidades contra su referencia conservada; sin reservas, acceso a proveedores ni cambios en campañas',
    'doc.engine.activate_templates.requires': '`--sha256_de_vista_previa`',
    'doc.engine.activate_templates.purpose': 'activa la vista previa completa exacta después de que los controladores terminen; conserva instantáneas, referencia e identidades de finalizaciones históricas',
    'doc.engine.rel.requires': '`--explicar_contenido`',
    'doc.engine.rel.purpose': 'ruta relativa exacta de origen, incluido el prefijo de habilidad, como library-api/references/encoding.md',
    'doc.engine.baseline_report.requires': '`--previsualizar_plantillas` o `--activar_plantillas`',
    'doc.engine.baseline_report.purpose': 'JSONL o JSONL.GZ opcional de propiedad capturado antes de la migración; obligatorio para una campaña sin catálogo o referencia conservados',
    'doc.engine.preview_sha256.requires': '`--activar_plantillas`',
    'doc.engine.preview_sha256.purpose': 'resumen criptográfico devuelto por una vista previa completa; los cambios en las definiciones, la fuente, la referencia o la autoridad de campaña requieren una vista previa nueva',
    'doc.engine.catalog_sha256.requires': '`--previsualizar_plantillas` o `--activar_plantillas`',
    'doc.engine.catalog_sha256.purpose': 'selecciona un catálogo de campaña conservado para revertir; si se omite, selecciona las definiciones del repositorio',
    'doc.language_map.title': 'Mapa de mantenimiento de idiomas',
    'doc.language_map.scope': 'Carpetas de idiomas identificadas por declaraciones de metadatos válidas.',
    'doc.language_map.limits': 'La validación comprueba identidad y estructura, no calidad de traducción. Los recuentos describen datos presentes. Solo se indica respaldo cuando existe evidencia del cargador. Se excluyen cachés, estado y enlaces.',
    'doc.language_map.owner': 'Componente',
    'doc.language_map.folders': 'Carpetas de idiomas',
    'doc.language_map.formats': 'Formatos de contenido',
    'doc.language_map.evidence': 'Evidencia de carga',
    'doc.language_map.empty': 'No se encontraron carpetas de idiomas',
    'doc.language_map.fallback': 'Catálogo Python registrado; respaldo en inglés para sus claves Python',
    'doc.language_map.counts': 'Claves: {keys}; referencia: {reference}; faltantes: {missing}; adicionales: {extra}',
    'doc.language_map.manifest': 'Manifiesto',
    'doc.language_map.loader': 'Cargador',
    'doc.language_map.missing': 'Claves de referencia faltantes',
    'doc.language_map.none': 'ninguno',
    'doc.language_map.extra': 'Claves adicionales',
    'doc.language_map.excluded': 'Rutas excluidas',
    'doc.language_map.link': 'Enlace o unión; no se sigue',
    'doc.language_map.format_python': 'PACK de Python',
    'doc.language_map.format_tsv': 'Datos TSV',
    'doc.language_map.format_documents': 'Documentos; solo presencia',
    'doc.language_map.validated': 'Metadatos validados',
    'doc.language_map.artifact': 'Artefacto de caché generado',
    'doc.language_map.format_manifest': 'Manifiesto validado',
    'doc.language_map.format_provenance': 'Procedencia validada',
    'doc.language_map.format_messages': 'Mensajes identificados por metadatos',
    'doc.language_map.format_documentation': 'Documentación identificada por metadatos',
    'doc.language_map.drift': 'Desviación de las traducciones',
    'doc.language_map.drift_counts': 'Documentos: {documents}; vigentes: {current}; fuente modificada: {source_changed}; traducción modificada: {translation_changed}; encabezado desactualizado: {header_stale}; faltantes: {missing}; sin traducir: {untranslated}',
    'doc.language_map.drift_source_changed': 'Fuente modificada desde la traducción',
    'doc.language_map.drift_translation_changed': 'Traducción modificada desde su registro',
    'doc.language_map.drift_missing': 'Fuente o traducción faltante',
    'doc.language_map.drift_header_stale': 'El encabezado nombra otro resumen de la fuente',
    'doc.language_map.drift_untranslated': 'Documento en inglés sin traducción',
}
