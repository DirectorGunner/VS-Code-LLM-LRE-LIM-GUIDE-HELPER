# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Propósitos en español de los verbos de kaizen_components/manage: qué hace cada verbo y cuándo usarlo."""

PACK: dict[str, str] = {
    'help.leaf.manage.annotation.add.purpose': (
        'Registra una anotación: una observación, hecha durante la gestión, sobre un registro como un objetivo, plan, tarea o PRECAUCIÓN, o sobre un archivo de código o un intervalo de líneas, que queda fuera '
        'del registro que se administra y se conserva para una revisión posterior. Úselo cuando el trabajo de gestión revele algo digno de recordar que el registro en curso no cubre.'
    ),
    'help.leaf.manage.annotation.purge.purpose': 'Elimina las anotaciones indicadas, dadas como una lista de ids; es la única forma de eliminar una nota. Úselo solo cuando el propietario pida eliminar esas notas.',
    'help.leaf.manage.annotation.return.purpose': (
        'Devuelve una anotación por id con su destino, su nota, su capa propietaria y sus líneas de código. Úselo cuando una fila de búsqueda, un informe u otro registro mencione una anotación y se necesite '
        'su nota completa.'
    ),
    'help.leaf.manage.annotation.revise.purpose': (
        'Registra una nota corregida que reemplaza una anotación anterior sobre el mismo registro o archivo, que queda archivada. Úselo cuando una observación de gestión registrada resulte errónea o '
        'incompleta; una observación sobre otro registro u otro archivo es una anotación nueva.'
    ),
    'help.leaf.manage.annotation.search.purpose': 'Busca anotaciones por texto o enumera todas en orden. Úselo antes de administrar un registro o un archivo, para ver qué se observó allí antes.',
    'help.leaf.manage.bootstrap.check.purpose': (
        'Comprueba los documentos fuente publicados, docs/BOOTSTRAP.md y las salidas gestionadas frente a sus generaciones registradas; excluye los archivos locales AGENTS.md y CLAUDE.md y no escribe nada. '
        'Úselo tras cambios en las fuentes o la plantilla para revisar diferencias y recuperaciones de publicación pendientes.'
    ),
    'help.leaf.manage.bootstrap.render.purpose': (
        'Escribe AGENTS.md y CLAUDE.md a partir de las secciones de la generación de arranque más reciente, el texto de las reglas de la generación de doctrina más reciente y la lista de divulgación '
        'progresiva, y se rechaza nombrando la diferencia cuando las reglas citadas y las reglas aprobadas marcadas para cada sesión no coinciden. Úselo después de registrar una nueva generación de arranque o '
        'de doctrina, para actualizar los archivos de instrucciones.'
    ),
    'help.leaf.manage.bootstrap.return.purpose': 'Devuelve una generación de arranque registrada por id con sus secciones de plantilla y las salidas en las que se genera cada una. Úselo al inspeccionar lo que registró una sincronización de arranque.',
    'help.leaf.manage.bootstrap.search.purpose': 'Busca generaciones de arranque registradas por texto o las enumera en orden. Úselo al buscar la generación que usó `gestionar arranque generar` o una versión anterior de docs/BOOTSTRAP.md.',
    'help.leaf.manage.bootstrap.sync.purpose': (
        'Registra docs/BOOTSTRAP.md como una generación inmutable de secciones de plantilla, cada una identificando las salidas en las que se genera: por defecto un plan, que se aplica con --aplicar sobre el '
        'hash --confirmar_plan del plan o sobre una respuesta del propietario en Alcance que contenga el bloque de selección del plan. Úselo después de editar docs/BOOTSTRAP.md, antes de generar los archivos '
        'de instrucciones.'
    ),
    'help.leaf.manage.cli.commands.purpose': (
        'Regenera o comprueba la referencia de comandos generada del idioma activo contra las declaraciones de comandos: docs/CLI/ para inglés y docs/CLI/languages/<language>/ para los demás idiomas. Úselo '
        'después de que cambien un comando, sus argumentos o su texto de ayuda, o para confirmar que las páginas están al día.'
    ),
    'help.leaf.manage.cli.help.purpose': (
        'Imprime cada página de ayuda de la CLI en orden jerárquico: la raíz, las familias, las áreas y los verbos. Úselo cuando deba leerse toda la superficie de comandos a la vez, por ejemplo para buscar en '
        'ella desde una terminal.'
    ),
    'help.leaf.manage.configuration.prune.purpose': 'Elimina todas las generaciones de configuración registradas salvo la más reciente, con sus ajustes. Úselo cuando el historial registrado de configuration.toml ya no se necesite.',
    'help.leaf.manage.configuration.return.purpose': (
        'Devuelve una generación de configuración registrada por id con cada valor que contenía o, dada una clave de ajuste, el valor de esa clave en cada generación. Úselo al comprobar cuál era antes el '
        'valor de un ajuste.'
    ),
    'help.leaf.manage.configuration.search.purpose': 'Enumera las generaciones de configuración registradas, primero la más reciente. Úselo al elegir una generación para leer o comparar.',
    'help.leaf.manage.configuration.sync.purpose': (
        'Registra lo que contiene ahora configuration.toml como una nueva generación; el archivo sigue siendo la única autoridad. Úselo después de editar configuration.toml, cuando `verificar configuración '
        'comprobar` informe que el archivo difiere de la generación más reciente.'
    ),
    'help.leaf.manage.database.backup.purpose': (
        'Crea una copia de seguridad recuperable de la base de datos de control en su carpeta de copias de seguridad, con un manifiesto de hashes. Úselo cuando el propietario pida una copia de '
        'seguridad.'
    ),
    'help.leaf.manage.database.prune.purpose': (
        'Elimina las asignaciones de trabajo registradas cuyas carpetas no contienen ningún archivo, borrando cada fila y su carpeta vacía; las carpetas que contienen algún archivo y las carpetas que ninguna '
        'asignación registra se conservan. Úselo cuando `gestionar arnés estatus` cuente asignaciones de trabajo sin vincular que nunca se usaron.'
    ),
    'help.leaf.manage.database.purge.purpose': (
        'Planifica la eliminación de los registros raíz indicados, o aplica exactamente ese plan guardado una vez confirmado su plan_sha256. Úselo cuando el propietario pida eliminar registros concretos '
        'de la base de datos de control.'
    ),
    'help.leaf.manage.database.reconcile.purpose': (
        'Inicializa la base de datos de control y sus carpetas administradas, o lleva una base de datos existente a las declaraciones actuales. Úselo en la primera instalación, después de una actualización o '
        'cuando un comando se rechace por el estado del esquema.'
    ),
    'help.leaf.manage.database.restore.purpose': (
        'Planifica la restauración de la base de datos de control desde una carpeta de copia de seguridad, que es la opción por defecto, o aplica exactamente ese plan una vez confirmado su hash, tomando antes '
        'una instantánea de rescate de la base de datos actual. Úselo cuando la base de datos deba volver a un estado respaldado.'
    ),
    'help.leaf.manage.database.schema.purpose': (
        'Regenera o comprueba docs/DB_SCHEMA_KAIZEN.md contra las declaraciones del esquema sin cambiar la base de datos activa; con --proyectos, ejecutado desde Kaizen, también lleva la base de datos de '
        'control de cada proyecto registrado al esquema actual y escribe sus páginas de esquema. Úselo después de que cambie una declaración del esquema.'
    ),
    'help.leaf.manage.definitions.create.purpose': (
        'Guarda el contenido exacto redactado de una definición como borrador para su revisión mediante Alcance, o con --aplicar publica las revisiones aprobadas de elementos y documentos. Úselo al agregar un '
        'término a un documento de definiciones.'
    ),
    'help.leaf.manage.definitions.edit.purpose': (
        'Guarda como borrador para su revisión mediante Alcance una revisión de una definición que conserva sus campos, o una asignación de número, orden o traslado, o con --aplicar publica la selección '
        'aprobada. Úselo cuando deban cambiar la redacción, el número o la posición de una definición publicada.'
    ),
    'help.leaf.manage.definitions.hash.purpose': (
        'Comprueba sin escribir los hashes de redacción, de revisión, de linaje y de archivo publicado de las definiciones; con --aplicar, ejecuta una aplicación aprobada o los modos de recuperación y '
        'reparación. Úselo cuando un documento de definiciones pueda haberse desviado de sus revisiones publicadas.'
    ),
    'help.leaf.manage.definitions.return.purpose': (
        'Devuelve el texto exacto, los hashes, el linaje y los metadatos de una revisión guardada de una definición, por id de entidad, de revisión o visible, o la revisión publicada de un documento con '
        '--id_de_documento. Úselo cuando se necesite el texto exacto redactado de una definición, por ejemplo antes de editarla.'
    ),
    'help.leaf.manage.definitions.search.purpose': (
        'Busca definiciones publicadas por palabra clave, frase, id, archivo o categoría, o borradores e historial con --estado. Úselo al consultar qué significa un término en este proyecto o al localizar una '
        'definición que cambiar.'
    ),
    'help.leaf.manage.definitions.sync.purpose': (
        'Conserva un archivo de definiciones suministrado y redacta como borrador cada uno de sus elementos por separado para su revisión mediante Alcance, o con --aplicar reconstruye los documentos a partir '
        'de los elementos aprobados. Úselo cuando un documento de definiciones se haya editado fuera de la CLI o se importe por primera vez.'
    ),
    'help.leaf.manage.engines.reprose.purpose': (
        'Reformula y adapta documentación para modelos de inferencia: los manuales técnicos pasan a ser referencia de '
        'habilidades, y la documentación se adecua a los modelos cuando la recuperación y las relaciones del grafo '
        'eligen qué archivo cargan en su contexto. Crea, renombra, elimina, enumera, busca y ejecuta campañas de '
        'Reprose, cuyos trabajadores de Codex o Claude Code bajo un controlador de IA reescriben una carpeta de '
        'documentos Markdown y la adaptan en una habilidad cuyos nombres de carpeta y archivo dicen qué contiene cada '
        'archivo; apaga, detiene y recupera sus lanzamientos, y previsualiza y activa sus plantillas de contenido. '
        'Úselo para reformular o adaptar documentación o controlar campañas en curso.'
    ),
    'help.leaf.manage.evidence.return.purpose': 'Devuelve un comprobante, caso o ejecución de evidencia conservada por su id, con su procedencia original sin cambios. Úselo cuando un registro cite evidencia por id y se necesite su contenido.',
    'help.leaf.manage.evidence.search.purpose': (
        'Enumera la evidencia conservada, primero la más reciente: comprobantes, casos y ejecuciones, opcionalmente de una sola clase o que coincida con un texto. Úselo al buscar la evidencia detrás de una '
        'comprobación, una revisión o una investigación.'
    ),
    'help.leaf.manage.fleet.reconcile.purpose': (
        'Obtiene los registros de flota del concentrador y los concilia con los de esta máquina, o con acción depurar determina qué nodos quedaron obsoletos por la antigüedad de su latido, o con acción estado '
        'informa el estado de la flota sin escribir. Úselo después de que cambie el concentrador o cuando una máquina deje de responder.'
    ),
    'help.leaf.manage.fleet.register.purpose': (
        'Registra esta máquina como nodo de la flota con su rol, su nombre visible y sus capacidades. Úselo cuando una máquina se una a la flota como coordinador, trabajador, concentrador o '
        'servidor_de_modelos.'
    ),
    'help.leaf.manage.fleet.return.purpose': 'Devuelve un nodo de la lista de la flota por id de nodo. Úselo cuando se necesiten el rol, las capacidades o el último latido de un nodo.',
    'help.leaf.manage.fleet.search.purpose': 'Enumera la lista de nodos de la flota, o los nodos que coinciden con un texto. Úselo al buscar un id de nodo o comprobar qué máquinas están registradas.',
    'help.leaf.manage.gotcha.create.purpose': (
        'Promueve una LECCIÓN a una PRECAUCIÓN con un título, un resumen, un cuerpo y un plan de corrección opcional, solo después de que el propietario confirme el permiso ante una pregunta. Úselo cuando el '
        'propietario decida que una lección validada debe proteger el trabajo futuro.'
    ),
    'help.leaf.manage.gotcha.purge.purpose': 'Elimina las PRECAUCIONES indicadas con sus revisiones y sus vínculos con sesiones, sin copia de seguridad. Úselo solo cuando el propietario pida eliminar esas PRECAUCIONES.',
    'help.leaf.manage.gotcha.return.purpose': 'Devuelve una PRECAUCIÓN por id con su lección y su estatus. Úselo cuando una fila de búsqueda o un informe mencione una PRECAUCIÓN y se necesite su texto completo.',
    'help.leaf.manage.gotcha.revise.purpose': (
        'Cambia el estatus, el resumen, el cuerpo o el plan de corrección de una PRECAUCIÓN, solo después de que el propietario confirme el permiso ante una pregunta. Úselo cuando el propietario resuelva, '
        'sustituya o reformule una PRECAUCIÓN.'
    ),
    'help.leaf.manage.gotcha.search.purpose': 'Busca PRECAUCIONES por texto o estado exacto, o enumera todas en orden. Úselo al revisar las lecciones que protegen el trabajo o al buscar una que revisar.',
    'help.leaf.manage.graph.rebuild.purpose': (
        'Construye el grafo de fuentes de una carpeta de proyecto a partir de sus archivos actuales y, cuando está disponible, de su historial de Git: paquetes, archivos, clases, funciones y secciones de '
        'documentos, con contención y llamadas respaldadas por evidencia, y verifica el nuevo almacén antes de que reemplace al anterior. Úselo cuando falte un grafo, se rechace por no coincidir o deba '
        'construirse de nuevo desde cero.'
    ),
    'help.leaf.manage.graph.reconcile.purpose': (
        'Actualiza el grafo de fuentes almacenado de una carpeta de proyecto: vuelve a extraer los archivos actuales y, con Git, agrega los commits que faltan de la ventana configurada. Úselo después de '
        'cambios en el código, cuando `gestionar grafo seleccionar` o `gestionar grafo buscar` informen que el grafo está desactualizado.'
    ),
    'help.leaf.manage.graph.return.purpose': (
        'Lee un nodo del grafo de fuentes por id en la revisión más reciente o en una revisión dada: su texto, sus llamadas con su evidencia, los sitios de llamada sin resolver y su vigencia respecto del '
        'árbol de fuentes. Úselo al inspeccionar una función, clase o archivo que encontró `gestionar grafo buscar`.'
    ),
    'help.leaf.manage.graph.search.purpose': (
        'Recorre el grafo de fuentes desde un nodo semilla, siguiendo las llamadas en ambos sentidos en modo vecindad o las llamadas entrantes en modo impacto, y enumera los nodos y las aristas con cada '
        'límite y omisión. Úselo al explorar cómo se conecta el código o qué podría afectar un cambio.'
    ),
    'help.leaf.manage.graph.select.purpose': (
        'Abre el grafo de fuentes de la copia de trabajo seleccionada, cargando su almacén registrado o construyéndolo, e informa su identidad, su cobertura, su vigencia y el comando de conciliación que lo '
        'actualiza. Úselo antes de `gestionar grafo buscar` o `gestionar grafo devolver` en un proyecto, para cargar su grafo.'
    ),
    'help.leaf.manage.graph.wiki.purpose': (
        'Regenera o comprueba la wiki del código: una página por cada carpeta que contiene código, a partir del grafo de fuentes registrado de la copia de trabajo seleccionada, bajo docs/codebase_wiki/ '
        'de la raíz de datos del proyecto, desde una página raíz hacia abajo por el árbol de carpetas. Úselo después de `gestionar grafo conciliar` para dar a los lectores un mapa del código, o para '
        'confirmar que las páginas están al día.'
    ),
    'help.leaf.manage.gui.explorer.purpose': (
        'Abre la ventana del explorador de la base de datos de control, en solo lectura, con su catálogo, sus filas, sus registros y su esquema. Úselo cuando el propietario pida examinar registros en una '
        'ventana.'
    ),
    'help.leaf.manage.gui.monitor.purpose': (
        'Abre una ventana de monitor: con --reprose, el avance de una campaña, sus reservas activas y sus controles; con --modelo, el estado de la GPU, los modelos en ejecución, las llamadas recientes a '
        'modelos y una parada de emergencia. Úselo cuando el propietario pida vigilar una campaña o los modelos locales.'
    ),
    'help.leaf.manage.harness.reconcile.purpose': (
        'Sondea cada interfaz de control conocida capaz de administrar un ciclo de conversación, como Kaizen, Claude Code y Codex, y registra sus datos medidos; es el único escritor del registro de arneses. '
        'Úselo después de instalar o actualizar un arnés.'
    ),
    'help.leaf.manage.harness.return.purpose': 'Devuelve un arnés registrado por id con sus datos medidos. Úselo cuando se necesiten la versión o las capacidades registradas de un arnés.',
    'help.leaf.manage.harness.search.purpose': 'Busca arneses registrados por texto o los enumera en orden. Úselo al consultar qué arneses están registrados.',
    'help.leaf.manage.harness.status.purpose': (
        'Informa las desviaciones de doctrina, los documentos definitorios cuyos bytes ya no coinciden con la doctrina servida, los archivos de paquete de idioma cuyos textos recurren al inglés o a sus '
        'nombres canónicos y las claves que ningún archivo de paquete declara, y el trabajo pendiente como cantidades de objetivos, programas y planes ready, '
        'lecciones activas e impedimentos abiertos, en una sola lectura que no escribe ningún registro; una opción de sección enumera los registros de esa sección. Úselo al comenzar una sesión y siempre que deba decidir '
        'en qué trabajar a continuación.'
    ),
    'help.leaf.manage.intake.admit.purpose': (
        'Admite un paquete de origen exacto en un almacén de síntesis tras un comprobante de conformidad de fuente aceptable, y persiste unidades estructuradas y el linaje de admisión mientras conserva las '
        'rutas originales de los recursos. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT.'
    ),
    'help.leaf.manage.intake.reconcile.purpose': (
        'Compara los vínculos de paquetes registrados con el contenido almacenado y los recursos de origen actuales, y devuelve las desviaciones y las identidades de las solicitudes pendientes. En desarrollo: '
        'cada invocación responde DENIED_UNDER_DEVELOPMENT.'
    ),
    'help.leaf.manage.intake.register.purpose': (
        'Registra un almacén de contenido: la incorporación de YouTube usa youtube-ingest/v1 en db/ingest.db y la síntesis usa youtube-digest/v1 en db/digest.db. En desarrollo: cada invocación responde '
        'DENIED_UNDER_DEVELOPMENT.'
    ),
    'help.leaf.manage.intake.return.purpose': 'Devuelve un almacén de contenido registrado. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT.',
    'help.leaf.manage.intake.search.purpose': 'Busca almacenes de contenido registrados. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT.',
    'help.leaf.manage.intake.stage.purpose': (
        'Importa unidades exactas de subtítulos y referencias opcionales a fotogramas desde una carpeta de video de YouTube a un almacenamiento estructurado, y devuelve la identidad y los hashes del paquete '
        'para su selección y verificación posteriores. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT.'
    ),
    'help.leaf.manage.kaizen_session.check.purpose': (
        'Lee sesiones de conversación dirigidas por Kaizen sin iniciar ningún proceso: una o varias por id, las vinculadas a una tarea, la más reciente, solo cantidades o la cronología de una sesión, '
        'opcionalmente por estado. Úselo al revisar el estado, los registros o el orden de una sesión.'
    ),
    'help.leaf.manage.kaizen_session.mutate.purpose': 'Establece las columnas de una sesión de Kaizen que el propietario puede fijar: su estado en cerrado o cancelado, o su calificación. Úselo cuando el propietario cierre, cancele o califique una sesión.',
    'help.leaf.manage.kaizen_session.search.purpose': (
        'Busca sesiones de Kaizen cuyo texto de mensajes coincida, primero las más recientes, o enumera las más recientes, opcionalmente por estado o arnés. Úselo al buscar la sesión en la que se dijo o hizo '
        'algo.'
    ),
    'help.leaf.manage.languages.map.purpose': (
        'Genera el índice de mantenimiento de cada carpeta de idioma a partir de los metadatos de idioma de los paquetes: docs/LANGUAGE_MAP.md para inglés y docs/languages/<language>/LANGUAGE_MAP.md para cada '
        'otro idioma con un paquete. Úselo después de agregar, mover o dividir un paquete de idioma.'
    ),
    'help.leaf.manage.model.probe.purpose': (
        'Sondea la disponibilidad de modelos y guarda la salud y los modelos anunciados de cada punto de conexión: uno con --id o, si no, los backends locales configurados, cargando pesos donde haga falta, y '
        'cada punto de conexión habilitado. Úselo después de registrar un punto de conexión o cuando falle un carril de modelo.'
    ),
    'help.leaf.manage.model.purge.purpose': 'Elimina por id un punto de conexión remoto de modelo registrado. Úselo cuando se retire un punto de conexión.',
    'help.leaf.manage.model.reconcile.purpose': (
        'Comprueba el catálogo local de modelos del espacio de trabajo, o con acción volver_a_vincular o eliminar cambia la entrada de un modelo local. Úselo cuando los archivos de modelos locales se hayan '
        'movido o una llamada a un modelo no encuentre sus pesos.'
    ),
    'help.leaf.manage.model.register.purpose': (
        'Vuelve a vincular un modelo local en el catálogo del espacio de trabajo o, dados campos de punto de conexión, registra un punto de conexión remoto compatible con OpenAI con los carriles que sirve y '
        'una prioridad de conmutación por fallo. Úselo al agregar una fuente de modelos.'
    ),
    'help.leaf.manage.model.return.purpose': (
        'Devuelve un punto de conexión de modelo registrado por id con sus carriles, su modelo, su prioridad, su salud y su último sondeo. Úselo al comprobar la configuración o la salud de un punto de '
        'conexión.'
    ),
    'help.leaf.manage.model.search.purpose': 'Enumera los puntos de conexión de modelos registrados, o los que coinciden con un texto. Úselo al buscar un id de punto de conexión o revisar qué puntos de conexión sirven cada carril.',
    'help.leaf.manage.profile.create.purpose': (
        'Ejecuta la acción del cuerpo sobre los perfiles de modo del propietario: establecer guarda el modo de permisos de un perfil, sus raíces de escritura bajo la raíz de datos, nunca db/, y su resumen, '
        'mientras listar y mostrar leen perfiles; `gestionar perfil revisar` y `gestionar perfil seleccionar` hacen lo mismo. Úselo cuando el propietario defina un nuevo perfil de modo.'
    ),
    'help.leaf.manage.profile.return.purpose': 'Devuelve un perfil de modo del propietario por nombre con su modo de permisos, sus raíces de escritura y su resumen. Úselo al comprobar lo que permite un perfil.',
    'help.leaf.manage.profile.revise.purpose': (
        'Ejecuta la acción del cuerpo sobre los perfiles de modo del propietario: establecer cambia el modo de permisos de un perfil, sus raíces de escritura bajo la raíz de datos, nunca db/, o su resumen, '
        'mientras listar y mostrar leen perfiles; `gestionar perfil crear` y `gestionar perfil seleccionar` hacen lo mismo. Úselo cuando el propietario cambie un perfil existente.'
    ),
    'help.leaf.manage.profile.search.purpose': 'Enumera los perfiles de modo del propietario con sus modos de permisos y sus raíces de escritura, o los que coinciden con un texto. Úselo al elegir o revisar perfiles.',
    'help.leaf.manage.profile.select.purpose': (
        'Ejecuta la acción del cuerpo sobre los perfiles de modo del propietario: enumerarlos, mostrar uno o establecer uno, exactamente como `gestionar perfil crear` y `gestionar perfil revisar`. Úselo al '
        'leer o establecer el perfil que indique el propietario.'
    ),
    'help.leaf.manage.projects.initialize.purpose': (
        'Ejecutado desde dentro de una carpeta de proyecto en DEVROOT: crea o repara la carpeta de Kaizen del proyecto en DEVROOT/PROJECTS con sus carpetas, la configuración básica de Claude Code y Codex, los '
        'documentos iniciales y una nueva base de datos de control, la registra y vincula una carpeta de proyecto reemplazada con la carpeta de Kaizen existente. Úselo al comenzar a usar Kaizen en un '
        'proyecto, después de que su carpeta de Kaizen haya perdido partes o cuando un comando se rechace porque la carpeta del proyecto fue reemplazada.'
    ),
    'help.leaf.manage.provider_session.check.purpose': (
        'Informa las transcripciones de proveedores importadas y las sesiones lógicas de campaña: una o varias por id, la más reciente, totales, desviaciones entre la base de datos de control y las '
        'transcripciones, o la cronología de una sesión. Úselo al revisar lo que registró una sesión de Claude Code o Codex.'
    ),
    'help.leaf.manage.provider_session.group.purpose': (
        'Previsualiza, o con aplicar true escribe en una sola transacción, una sesión lógica de campaña que agrupa transcripciones ya importadas, incluidos los reinicios, bajo una campaña como evidencia '
        'exclusiva de campañas. Úselo cuando varias transcripciones pertenezcan a la ejecución de una campaña.'
    ),
    'help.leaf.manage.provider_session.reconcile.purpose': (
        'Importa los bytes agregados a una transcripción registrada, o a cada una de las registradas, opcionalmente de un solo proveedor. Úselo después de que una sesión registrada haya continuado, para '
        'actualizar su registro.'
    ),
    'help.leaf.manage.provider_session.register.purpose': (
        'Importa un archivo de transcripción de Claude Code o Codex, la única forma en que una transcripción entra en los registros, opcionalmente en un grupo de campaña existente. Úselo cuando una sesión de '
        'un proveedor deba conservarse como evidencia.'
    ),
    'help.leaf.manage.provider_session.search.purpose': (
        'Busca sesiones de proveedores importadas cuyos registros contengan un texto, o enumera las sesiones lógicas más recientes, opcionalmente por estado o proveedor. Úselo al buscar la sesión en la que '
        'ocurrió algo.'
    ),
    'help.leaf.manage.provider_session.separate.purpose': (
        'Previsualiza o, con aplicar true y el hash de la vista previa, aplica la reubicación de las pertenencias existentes a campañas en evidencia de campaña separada. Úselo cuando transcripciones de '
        'campaña registradas como sesiones ordinarias deban pasar a evidencia exclusiva de campañas.'
    ),
    'help.leaf.manage.report.create.purpose': (
        'Genera un informe a partir del trabajo registrado: un inventario de tareas, el libro de registro, lecciones, evidencia, casos del laboratorio, fuentes o antipatrones, un período semanal, mensual o '
        'anual, o un tema, y guarda su ruta y su hash. Úselo cuando el propietario pida un resumen del trabajo registrado.'
    ),
    'help.leaf.manage.report.return.purpose': 'Devuelve el id, la clase, el alcance, la ruta, el resumen y el hash de un informe guardado; su contenido está en el archivo de esa ruta. Úselo cuando se cite un informe por id.',
    'help.leaf.manage.report.search.purpose': (
        'Busca informes guardados por clase o texto, primero los más recientes, con el id, la ruta, el resumen y el hash de cada informe, sin generar ninguno. Úselo antes de crear un informe, para encontrar '
        'uno existente.'
    ),
    'help.leaf.manage.rules.create.purpose': (
        'Guarda el contenido exacto redactado de una regla como borrador para su revisión mediante Alcance, o con --aplicar publica las revisiones aprobadas de elementos y documentos. Úselo al agregar una '
        'regla a un documento de reglas.'
    ),
    'help.leaf.manage.rules.edit.purpose': (
        'Guarda como borrador para su revisión mediante Alcance una revisión de una regla que conserva sus campos, o una asignación de número, orden o traslado, o con --aplicar publica la selección aprobada. '
        'Úselo cuando deban cambiar la redacción, el número o la posición de una regla publicada.'
    ),
    'help.leaf.manage.rules.hash.purpose': (
        'Comprueba sin escribir los hashes de redacción, de revisión, de linaje y de archivo publicado de las reglas; con --aplicar, ejecuta una aplicación aprobada o los modos de recuperación y reparación. '
        'Úselo cuando un documento de reglas pueda haberse desviado de sus revisiones publicadas.'
    ),
    'help.leaf.manage.rules.return.purpose': (
        'Devuelve el texto exacto, los hashes, el linaje y los metadatos de una revisión guardada de una regla, por id de entidad, de revisión o visible, o la revisión publicada de un documento con '
        '--id_de_documento. Úselo cuando se necesite el texto exacto de una regla, por ejemplo antes de editarla o citarla.'
    ),
    'help.leaf.manage.rules.search.purpose': 'Busca reglas publicadas por palabra clave, frase, id, archivo o categoría, o borradores e historial con --estado. Úselo al comprobar qué reglas rigen un cambio o al localizar una regla que editar.',
    'help.leaf.manage.rules.sync.purpose': (
        'Conserva un archivo de reglas suministrado y redacta como borrador cada uno de sus elementos por separado para su revisión mediante Alcance, o con --aplicar reconstruye los documentos a partir de los '
        'elementos aprobados. Úselo cuando un documento de reglas se haya editado fuera de la CLI o se importe por primera vez.'
    ),
    'help.leaf.manage.runtime.reconcile.purpose': (
        'Informa la instalación y el proceso del entorno de ejecución local administrado de ComfyUI y si responde su punto de conexión de bucle local, sin cambiar nada. Úselo antes de ejecutar un flujo de '
        'trabajo de ComfyUI o cuando falle una llamada de generación.'
    ),
    'help.leaf.manage.runtime.start.purpose': (
        'Inicia el entorno de ejecución local administrado de ComfyUI como un único proceso desacoplado de bucle local, registra su id de proceso y su archivo de registro, y espera hasta el tiempo límite a '
        'que responda; se rechaza un entorno que ya está en ejecución. Úselo antes de ejecutar un flujo de trabajo de ComfyUI cuando el entorno no esté activo.'
    ),
    'help.leaf.manage.runtime.stop.purpose': (
        'Detiene el entorno de ejecución local administrado de ComfyUI e informa que se detuvo solo cuando su proceso ha desaparecido. Úselo cuando termine el trabajo de generación y deba liberarse la memoria '
        'del entorno.'
    ),
    'help.leaf.manage.skills.rebuild.purpose': (
        'Planifica, o aplica sobre el hash del plan confirmado, el INDEX.md del almacén de habilidades para una habilidad o para todas; nunca escribe una ruta del anfitrión. Úselo después de agregar, '
        'renombrar o quitar una habilidad del almacén.'
    ),
    'help.leaf.manage.skills.reconcile.purpose': (
        'Planifica, o aplica sobre el hash del plan confirmado, la instantánea validada del contexto de habilidades del almacén en la base de datos de control, e informa si cada interfaz de anfitrión contiene '
        'el mismo conjunto de enlaces. Úselo después de que cambien las habilidades, cuando `verificar habilidad comprobar` informe que la instantánea no está vigente.'
    ),
    'help.leaf.manage.skills.register.purpose': (
        'Planifica, o aplica sobre el hash del plan confirmado, los enlaces que exponen las habilidades del almacén a Codex, a Claude Code o a ambos, para una habilidad o para todas, o con acción estado '
        'informa los enlaces actuales. Úselo cuando una habilidad deba quedar disponible para un anfitrión.'
    ),
    'help.leaf.manage.skills.search.purpose': 'Informa el estado de validación y de enlaces de cada habilidad del almacén en los anfitriones, o solo de las habilidades indicadas. Úselo al comprobar qué habilidades son válidas y están enlazadas.',
    'help.leaf.manage.vector.activate.purpose': (
        'Sondea y activa una revisión exacta del modelo reordenador para la búsqueda de vectores de código, la revisión configurada cuando no se indica ninguna. Úselo después de instalar una nueva revisión '
        'del reordenador.'
    ),
    'help.leaf.manage.vector.prune.purpose': 'Elimina las filas de incrustación y de estado de un perfil vectorial inactivo; se rechaza el perfil activo. Úselo cuando los vectores de un perfil de incrustación sustituido ya no se necesiten.',
    'help.leaf.manage.vector.rebuild.purpose': (
        'Incrusta los archivos del proyecto como vectores de archivos completos y de fragmentos de fuentes en contenido consultable, opcionalmente acotado por un prefijo de ruta o un límite de archivos, y '
        'reanuda la cobertura parcial. Úselo después de cambios en el código, cuando `gestionar vector buscar` informe cobertura faltante o desactualizada.'
    ),
    'help.leaf.manage.vector.reconcile.purpose': (
        'Hace converger la partición vectorial con el inventario de control: elimina el contenido y las filas de estado de los archivos que salieron de él, agrega las filas de estado que faltan y borra un '
        'marcador obsoleto de interrupción de construcción. Úselo cuando `gestionar vector buscar` informe desviaciones entre la partición y el inventario.'
    ),
    'help.leaf.manage.vector.search.purpose': (
        'Informa el estado de construcción, perfil y capacidad del almacén de vectores de código con sus advertencias, o las filas que coinciden con un texto; no busca en el código. Úselo al comprobar la '
        'cobertura vectorial antes de confiar en la búsqueda de vectores de código.'
    ),
    'help.leaf.manage.workflow.reconcile.purpose': (
        'Sondea el punto de conexión de ComfyUI y valida cada grafo de flujo de trabajo registrado contra su inventario de nodos activo, e informa cada grafo que el servidor rechaza. Úselo después de '
        'actualizar ComfyUI o sus nodos personalizados.'
    ),
    'help.leaf.manage.workflow.register.purpose': (
        'Registra un archivo JSON de grafo de prompt de ComfyUI como artefacto de flujo de trabajo con hash después de comprobar que se analiza correctamente, opcionalmente vinculado a una tarea. Úselo cuando '
        'un nuevo flujo de trabajo de imagen o de medios deba poder ejecutarse.'
    ),
    'help.leaf.manage.workflow.return.purpose': 'Devuelve un flujo de trabajo registrado por id con su ruta, su hash y sus notas. Úselo al inspeccionar un flujo de trabajo antes de ejecutarlo.',
    'help.leaf.manage.workflow.search.purpose': 'Enumera los flujos de trabajo registrados, o los que coinciden con un texto. Úselo al buscar un id de flujo de trabajo para ejecutar o inspeccionar.',
}
