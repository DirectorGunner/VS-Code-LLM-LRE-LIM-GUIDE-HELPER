# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish catalogue text for manage: selectors_areas."""

from __future__ import annotations

PACK: dict[str, str] = {'area.rules': 'reglas',
 'area.definitions': 'definiciones',
 'area.manage.rules.short': 'Administra reglas mediante borradores individuales y publicación exacta aprobada',
 'area.manage.rules.purpose': 'Administra reglas y sus documentos de origen mediante borradores individuales. Las revisiones publicadas conservan su autoridad mientras los cambios propuestos se desarrollan mediante Alcance.',
 'area.manage.definitions.short': 'Administra definiciones mediante borradores individuales y publicación exacta aprobada',
 'area.manage.definitions.purpose': 'Administra definiciones y sus documentos de origen mediante borradores individuales. Las revisiones publicadas conservan su autoridad mientras los cambios propuestos se desarrollan mediante Alcance.',
 'area.evidence': 'evidencia',
 'area.manage.evidence.purpose': 'Lee evidencia conservada y comprobantes de dominio sin modificar su procedencia original. Las clases son receipt, case y run. La recuperación no confiere responsabilidad sobre impedimentos ni dominios protegidos.',
 'area.manage.evidence.short': 'Lee evidencia conservada y comprobantes de dominio sin modificar su procedencia original. Las clases son receipt, case y run. La recuperación no confiere responsabilidad sobre impedimentos ni dominios protegidos.',
 'area.bootstrap': 'arranque',
 'area.cli': 'cli',
 'area.report': 'informe',
 'area.engines': 'motores',
 'area.fleet': 'flota',
 'area.graph': 'grafo',
 'area.gui': 'interfaz_gráfica',
 'area.harness': 'arnés',
 'area.intake': 'incorporación',
 'area.kaizen_session': 'sesión_kaizen',
 'area.model': 'modelo',
 'area.profile': 'perfil',
 'area.projects': 'proyectos',
 'area.provider_session': 'sesión_del_proveedor',
 'area.runtime': 'entorno_de_ejecución',
 'area.skills': 'habilidades',
 'area.vector': 'vector',
 'area.workflow': 'flujo_de_trabajo',
 'area.manage.annotation.short': 'registra una observación ajena al trabajo de gestión actual para revisarla posteriormente',
 'area.manage.bootstrap.short': 'sincroniza la plantilla docs/BOOTSTRAP.md y la proyecta con las reglas publicadas en AGENTS.md y CLAUDE.md',
 'area.manage.cli.short': 'administra la interfaz de la CLI',
 'area.manage.configuration.short': 'administra la configuración y las generaciones de configuration.toml',
 'area.manage.database.short': 'administra el ciclo de vida de la base de datos de control y la referencia del esquema',
 'area.manage.report.short': 'crea, busca y recupera informes generados',
 'area.manage.engines.short': 'motores de Kaizen para realizar trabajo especializado',
 'area.manage.fleet.short': 'administra el registro de máquinas de la flota',
 'area.manage.gotcha.short': 'crea, revisa y purga lecciones de PRECAUCIÓN, cada una por decisión del propietario del proyecto',
 'area.manage.graph.short': 'selecciona, deriva, busca y recupera el grafo de conocimiento de un proyecto, y genera su wiki del código',
 'area.manage.gui.short': 'abre una interfaz gráfica de usuario de Kaizen',
 'area.manage.harness.short': 'administra datos relacionados con el arnés',
 'area.manage.intake.short': 'conserva fuentes estructuradas, referencias a recursos y linaje de admisión',
 'area.manage.kaizen_session.short': 'administra la cadena de conversación dirigida por Kaizen',
 'area.manage.model.short': 'administra modelos locales y puntos de conexión remotos de modelos',
 'area.manage.profile.short': 'administra perfiles de modo del propietario',
 'area.manage.projects.short': 'administra las carpetas de Kaizen de los proyectos',
 'area.manage.provider_session.short': 'administra transcripciones observadas de terceros y sesiones de campaña',
 'area.manage.runtime.short': 'administra el ciclo de vida del entorno de ejecución',
 'area.manage.skills.short': 'administra el ciclo de vida del almacén de habilidades',
 'area.manage.vector.short': 'administra generaciones de almacenes vectoriales',
 'area.manage.workflow.short': 'administra el registro de flujos de trabajo',
 'area.manage.annotation.purpose': 'Una observación realizada durante la gestión que queda fuera del trabajo actual: se detecta de paso, no forma parte del registro que se administra y se registra para una revisión posterior.',
 'area.manage.gui.purpose': 'Abre una interfaz gráfica de usuario. Una opción identifica la ventana que se abrirá y es obligatoria, por lo que aquí nada acepta un archivo de contenido ni selecciona un registro por ID.',
 'area.manage.engines.purpose': 'Crea, renombra, elimina y ejecuta campañas de Reprose sobre directorios de documentos. Los archivos de una campaña residen en generation/reprose/campaigns/<campaign ID>/ y su trabajo en work/<campaign ID>/. Exactamente una opción de acción selecciona lo que sucede, por lo que aquí nada acepta un archivo de contenido ni selecciona un registro por ID.',
 'area.manage.vector.purpose': 'Generaciones de almacenes vectoriales: reconstruir, activar, conciliar y depurar. Reconstruir escribe vectores de archivos completos y fragmentos de fuentes en contenido consultable, con límites opcionales de selección de archivos. La cobertura parcial puede reanudarse; la activación requiere perfiles completos y compatibles y confirmación del propietario. Depurar elimina las filas de vectores y estado de un '
                               'perfil inactivo.',
 'area.manage.bootstrap.purpose': 'La proyección de archivos de instrucciones. `sincronizar` registra docs/BOOTSTRAP.md como una generación inmutable de secciones de plantilla, cada una identificando las salidas en las que se genera: por defecto un plan, que se aplica con --aplicar sobre el hash confirm_plan informado o sobre una respuesta del propietario en Alcance que contenga el bloque kaizen-selection del plan. `generar` escribe las '
                                  'secciones de la generación más reciente, el texto de reglas de la generación de doctrina más reciente y la lista de detalle progresivo en AGENTS.md y CLAUDE.md, rechazando ante fallos en ambas direcciones. `comprobar` lee las desviaciones. `buscar` y `devolver` leen las generaciones de sincronización.',
 'area.manage.cli.purpose': 'Administra la interfaz de comandos y su documentación de comandos generada.',
 'area.manage.configuration.purpose': 'Registra lo que contiene `configuration.toml` como generaciones (`sincronizar`) y elimina todas salvo la más reciente (`depurar`). El archivo sigue siendo la única autoridad; las generaciones registradas permiten a un operador ver el valor anterior de una opción.',
 'area.manage.database.purpose': 'Administra el ciclo de vida de la base de datos de control y la documentación generada de su esquema.',
 'area.manage.report.purpose': 'Crea y recupera informes generados sobre el trabajo registrado, por clase de registro, período o tema.',
 'area.manage.fleet.purpose': 'Registro de flota: registra y concilia máquinas. Las concesiones, los latidos y las épocas del coordinador permanecen internos. Cada verbo de flota se ejecuta solo cuando la variable de entorno KAIZEN_DIST_MODE vale observe o active. Con el valor predeterminado, off, cada uno responde DENIED_DIST_MODE_OFF.',
 'area.manage.gotcha.purpose': 'Registros de PRECAUCIÓN, el último paso del proceso de lecciones: `crear` promueve una LECCIÓN, y tanto `crear` como `revisar` proceden únicamente con permiso explícito del propietario del proyecto, confirmado mediante una pregunta. `purgar` elimina por instrucción del propietario.',
 'area.manage.graph.purpose': 'El grafo de fuentes de una carpeta de proyecto local: paquetes, archivos, clases, funciones y secciones de documentos, con contención jerárquica y llamadas respaldadas por evidencia. Git es opcional y agrega historial conservado de commits. Una carpeta común o un repositorio sin commits puede construir un grafo de archivos actuales.\n'
                              '\n'
                              'Los archivos actuales se seleccionan mediante knowledge_graph.source_policy: archivos .gitignore locales y excluded_names/excluded_paths explícitos. Nunca se invoca Git para seleccionar archivos. Las reglas de exclusión se aplican por igual a archivos seguidos y no seguidos; las exclusiones globales de Git y el índice no las anulan. Se identifican las entradas de enlaces, pero nunca se siguen.\n'
                              '\n'
                              'Cada verbo actúa sobre --repositorio o, en su defecto, sobre la carpeta del proyecto en el que se ejecuta kaizen.py. Cada grafo se conserva en la carpeta de Kaizen de ese proyecto ($KAIZEN para Kaizen mismo, o $DEVROOT/PROJECTS/Kaizen_<project folder name> en los demás casos): su almacén en db/graph/knowledge.db para la carpeta propia del '
                              'proyecto y en db/graph/<checkout id>/knowledge.db para cualquier otra, su página bajo graph/knowledge/<checkout id> y su registro. seleccionar, reconstruir y conciliar también eliminan las carpetas de almacén, página y preparación de cualquier checkout que esa carpeta de Kaizen conserve sin registro, mientras retienen el bloqueo de construcción de ese checkout, y las informan en orphans.\n'
                              '\n'
                              'seleccionar carga o construye e informa la vigencia de las fuentes; reconstruir deriva los archivos actuales y el historial disponible; conciliar actualiza los archivos actuales y concilia los commits disponibles. Cuando Git no está disponible, el historial almacenado se conserva y se marca como no verificado. buscar recorre desde un punto inicial y devolver lee un nodo con su evidencia. Los almacenes que '
                              'requieren actualizar el contrato de relaciones deben conciliarse antes de leer o restaurar su página.',
 'area.manage.harness.purpose': 'El registro duradero de interfaces de control capaces de administrar un ciclo de conversación. `conciliar` es el único escritor del registro. `estatus` devuelve el estado del arnés: desviaciones de doctrina, los documentos definitorios cuyos bytes ya no coinciden con la sincronización de doctrina servida y el trabajo pendiente como cantidades de objetivos, programas y planes ready, registros activos de '
                                'APRENDIZAJE, LECCIÓN y PRECAUCIÓN e impedimentos abiertos, en una sola lectura sin escrituras. Una opción de sección amplía su cantidad a los registros pendientes como id y título, y las opciones pueden combinarse.',
 'area.manage.intake.purpose': 'Registra almacenes de contenido, prepara subtítulos estructurados de YouTube y referencias a fotogramas y admite paquetes verificados con linaje de origen. Los originales permanecen en generation/transcriptor/YT_transcripts. Vuelva a intentar la misma solicitud completa después de una interrupción. Esta área está en desarrollo. Hasta que se diseñe la función, cada invocación responde DENIED_UNDER_DEVELOPMENT.',
 'area.manage.kaizen_session.purpose': 'La cadena de conversación dirigida por Kaizen: `comprobar` lee estados, cronologías y cantidades sin procesos; `modificar` establece únicamente los estados y calificaciones que controla quien invoca el comando.',
 'area.manage.model.purpose': 'Modelos locales y puntos de conexión remotos de modelos. `inscribir` vuelve a vincular un modelo local en el catálogo del espacio de trabajo o registra un punto de conexión remoto con los carriles que sirve y una prioridad de conmutación por fallo. `buscar` y `devolver` leen puntos de conexión, `sondear` mide backends locales y puntos de conexión, `purgar` elimina un punto de conexión y `conciliar` comprueba el '
                              'catálogo. La identidad del modelo se mide mediante sondeo y nunca se acepta solo por declaración de quien invoca.',
 'area.manage.profile.purpose': 'Perfiles de modo del propietario: crear, revisar y seleccionar.',
 'area.manage.projects.purpose': 'La carpeta de Kaizen de cada proyecto dentro de DEVROOT/PROJECTS: inicializar la crea desde la carpeta del proyecto, repara las carpetas y los archivos que falten cuando se vuelve a ejecutar y vincula una carpeta de proyecto reemplazada con la carpeta de Kaizen existente.',
 'area.manage.provider_session.purpose': 'Transcripciones observadas de terceros y sesiones lógicas de campaña. `inscribir` importa una transcripción, `agrupar` traslada transcripciones verificadas a evidencia exclusiva de campañas bajo una campaña, incluidos los reinicios, `separar` previsualiza o aplica la reubicación de pertenencias existentes a campañas, `comprobar` informa totales lógicos, transcript_totals, desviaciones y cronologías, y '
                                         '`conciliar` importa los bytes agregados a las fuentes.',
 'area.manage.runtime.purpose': 'Ciclo de vida del entorno de ejecución local administrado de ComfyUI: iniciar, detener y conciliar.',
 'area.manage.skills.purpose': 'Ciclo de vida del almacén de habilidades: inscribir, reconstruir y conciliar. `reconstruir` planifica el INDEX.md del almacén y nunca una ruta del anfitrión. `conciliar` planifica la instantánea validada del contexto de habilidades del almacén, informa si cada interfaz de anfitrión contiene el mismo conjunto de enlaces y aplica la instantánea a la base de datos de control una vez confirmado el hash del plan. '
                               'Editar fuentes de habilidades es trabajo de ADAPTAR perteneciente a un plan.',
 'area.manage.workflow.purpose': 'Registro de flujos de trabajo: inscribir y conciliar. Ejecutar un flujo de trabajo corresponde a ADAPTAR.',
    'area.languages': 'idiomas',
    'area.manage.languages.purpose': 'Descubre y documenta las carpetas de idiomas del código fuente.',
    'area.manage.languages.short': 'generar el mapa de idiomas',
}
