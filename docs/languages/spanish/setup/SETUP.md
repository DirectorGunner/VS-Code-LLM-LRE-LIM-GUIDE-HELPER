<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
> Traducción de consulta al español sudamericano. El documento original y las instrucciones vigentes conservan su autoridad; esta copia no constituye una fuente ejecutable de gobernanza.
>
> Fuente: [setup/SETUP.md](../../../../setup/SETUP.md) · SHA-256: `28164328fba031630c5156c18d898eb97a183f43c79df8176d1619400d7806b8` · [Índice en español](../INDEX.md)

<a id="setupmd---agent-operating-manual-for-agent-kaizen"></a>

# SETUP.md - Manual operativo para agentes de Agent Kaizen

El manual operativo de instalación: procedimientos, ubicaciones de trabajo y contrato del instalador. Los modelos siguen archivos generados desde `docs/BOOTSTRAP.md`, como AGENTS.md, que rigen cada sesión mediante la carga progresiva de especificaciones de diseño y reglas, y consultan el estado del arnés con `manage harness status`, en lugar de cargar este manual o los demás documentos definitorios como contexto habitual.

El marco de este arnés Kaizen y de los demás proyectos que modifica es [`KAIZEN_SYSTEM.md`](../KAIZEN_SYSTEM.md)

Los comandos de la interfaz de línea de comandos de Kaizen tienen referencias generadas de consulta progresiva que comienzan en [`docs/CLI/CLI_KAIZEN.md`](../../../CLI/languages/spanish/CLI_KAIZEN.md).

Las fuentes del diseño del sistema son los documentos definitorios bajo [`docs/`](../INDEX.md); las reglas operativas están en [`docs/KAIZEN_governance.md`](../KAIZEN_governance.md); el recorrido para personas está en [`README.md`](../README.md).

<a id="normative-installation-controls"></a>

## Controles normativos de instalación

Las entradas INS-## de esta sección son los controles normativos a cargo de SETUP. Toda la demás prosa, tablas, comandos y ejemplos de este archivo son orientación operativa no normativa que desarrolla las reglas doctrinales numeradas sin crear una segunda regla; si la orientación contradice una regla numerada, prevalece la regla numerada.

<a name="setup_observation_capture"></a>

### INS\-01

La captura de puesta al día por observación de proveedores de servicios, como OpenAI o Anthropic, DEBE realizarse únicamente después de la instalación y NO DEBE persistir JSONL de transcripciones sin procesar; el JSONL de transcripciones contiene los datos y se importa únicamente al descomponerlo en registros normalizados de componentes.

<a name="setup_schema_repair"></a>

### INS\-02

La instalación DEBE inicializar la base de datos de control mediante `manage database reconcile` y DEBE informar el resultado de `verify database check` antes de declarar que la instalación está en buen estado.

<a name="setup_git_clients"></a>

### INS\-03

La instalación de Windows DEBE proporcionar Git; `gh` DEBE seguir siendo un cliente de GitHub seleccionable por separado. Git y `gh` administrados son los valores predeterminados incluso cuando puede encontrarse otra copia; reutilizar un ejecutable externo DEBE requerir un modo explícito y una ruta exacta, y la detección por sí sola NO DEBE seleccionarlo.

<a name="setup_component_explanations"></a>

### INS\-04

Antes de la primera pregunta y de cada elección del instalador, la instalación DEBE explicar Agent Kaizen, DEVROOT, el propósito del componente, si es obligatorio, su valor predeterminado y destino, quién administra sus actualizaciones, cualquier efecto sobre el PATH del usuario y las consecuencias de seleccionarlo u omitirlo. La instalación DEBE mostrar el plan de instalación resuelto antes de realizar cambios, comprobar previamente cada paso, omitir el trabajo válido, escribir contenido generado únicamente cuando cambie y volver a validar después de una reparación.

<a name="setup_development_root"></a>

### INS\-05

La instalación DEBE elegir o validar DEVROOT antes de inicializar herramientas y NO DEBE recurrir silenciosamente a una raíz de desarrollo en la unidad del sistema. Git administrado bajo `DEVROOT/Git` y `gh` administrado bajo `DEVROOT/GitHubCLI` DEBEN ser los valores predeterminados; una nueva ejecución DEBE validar la versión fijada y reparar únicamente las entradas declaradas del entorno administrado, y un reemplazo fallido DEBE revertirse conservando la raíz anterior inválida para diagnóstico.

<a name="setup_external_executables"></a>

### INS\-06

Reutilizar Git o `gh` externos DEBE requerir su modo externo explícito y la ruta absoluta del ejecutable. La instalación DEBE validar y usar ese ejecutable sin asumir su propiedad, moverlo, actualizarlo, desinstalarlo ni agregarlo al PATH persistente del usuario; el modo no interactivo NO DEBE inferir una ruta externa ausente.

<a name="setup_skipped_steps"></a>

### INS\-07

Un paso del instalador omitido por el usuario DEBE informar `SKIPPED` de manera diferenciada y NO DEBE informar `OK`.

<a name="setup_failure_reporting"></a>

### INS\-08

Un fallo obligatorio o del núcleo del instalador DEBE informar `FAILED` y terminar con un código distinto de cero. El fallo de una herramienta opcional seleccionada DEBE permitir que continúen los pasos opcionales independientes, mientras que el resumen final DEBE separar la preparación del núcleo, informar `PARTIAL`, enumerar todas las opciones fallidas y omitidas, y terminar con un código distinto de cero. Los componentes de progreso y ejecución de comandos nativos DEBEN mostrar estado actual acotado y registros, y DEBEN adaptarse limpiamente cuando las funciones de cursor no estén disponibles.

<a name="setup_noninteractive_mode"></a>

### INS\-09

`-NoPrompt` y su equivalente POSIX DEBEN ser el modo no interactivo canónico: usan parámetros explícitos y valores predeterminados documentados, nunca preguntan y fallan antes de realizar trabajo efectivo cuando una elección requerida no tiene un parámetro o valor predeterminado válido. Los modos de seguridad sin ejecución efectiva NO DEBEN realizar descargas, ejecutar administradores de paquetes o herramientas externas, abrir interfaces gráficas ni escribir el entorno del usuario.

<a name="setup_sandbox_mappings"></a>

### INS\-10

Las asignaciones de carpetas de Windows Sandbox DEBEN permanecer mínimas: asigna únicamente las pequeñas carpetas necesarias de preparación o exportación de registros, nunca un repositorio completo, y usa un DEVROOT explícito con escritura. Las fuentes del instalador o del repositorio pueden ser de solo lectura, pero todas las escrituras DEBEN permanecer bajo DEVROOT; la preparación de seguridad de Sandbox y la exportación de registros DEBEN seguir el procedimiento documentado del arnés.

<a id="1-session-start"></a>

## 1. Inicio de sesión

Para trabajo no trivial, comprueba la base de datos y carga el estado del arnés:

```powershell
python kaizen.py verify database check --output_json
python kaizen.py manage harness status --output_json
```

Gestiona reglas y definiciones mediante borradores individuales en la base de datos con `manage rules` y `manage definitions`. Cada entidad ofrece búsqueda, devolución, hash, creación, edición y sincronización. Scope registra la autorización de revisiones exactas; `--apply` publica esa selección y actualiza la carga progresiva. `manage harness status` informa los elementos que requieren atención actualmente. Vuelve a cargar el estado del arnés después de compactar una conversación.

Un proyecto consume una habilidad únicamente mediante su enlace de carpeta bajo `.agents/skills` o `.claude/skills`. Ningún comando final introduce la prosa de una habilidad en el contexto del modelo.

Los archivos de instrucciones contienen la doctrina que rige cada sesión, y cada documento definitorio restante indica la condición que requiere cargarlo; vuelve a abrir una fuente original únicamente para editarla, auditar su ingesta o diagnosticar una desviación informada. Las personas y los modelos pueden abrir la referencia generada de comandos bajo `docs/CLI/`, comenzando en `docs/CLI/CLI_KAIZEN.md` y descendiendo por las páginas de familias hasta las carpetas de áreas, cada una con un índice de área y una página completa por verbo, mientras se compone un comando a partir del `--help` de su comando final.

<a id="2-kaizen-cli"></a>

## 2. CLI de Kaizen

Usa el entorno virtual compartido en `$DEVROOT/Python/venvs/kaizen`, creado por la instalación; las versiones de dependencias fijadas están en `requirements-kaizen.txt`; un `.venv` local al repositorio es una alternativa que rara vez está presente:

```powershell
python kaizen.py <family> <area> <verb> --output_json
```

<a id="json-payloads"></a>

### Cargas JSON

Una carga estructurada se transporta como un archivo JSON UTF-8 estricto indicado por `--input_json <file>`, de modo que no cruza el shell ningún JSON en línea ni se necesita entrecomillado. Los comandos finales cuya carga solo contiene campos de cadena también enumeran `--set` en su ayuda y aceptan pares repetidos `--set key=value` en lugar del archivo. Una invocación usa `--set` o `--input_json`, nunca ambos.

<a id="3-work-locations"></a>

## 3. Ubicaciones de trabajo

Propiedad del sistema de archivos:

- Entregables duraderos dirigidos a personas: `user/`.
- Entregables generados: `generation/`.
- Datos de prueba: `tests/`.
- Trabajo habitual asignado: `work/<yyyyMMddHHmm>_<subject>`.
- Estado de procesos del motor completo, como el estado del servidor ComfyUI administrado y el límite de trabajadores de reprose para toda la máquina: `$KAIZEN/runtime/`.
- Estado de procesos del proyecto seleccionado, como el de su embudo vectorial: `$DEVROOT/PROJECTS/Kaizen_<project folder name>/runtime/`, o `$KAIZEN/runtime/` cuando Kaizen trabaja sobre sí mismo.
- Datos duraderos de control, flota, vectores, copias de respaldo y recuperación: `db/`. Conserva su contenido privado y local en repositorios públicos, salvo que se haya saneado explícitamente.

El nombre de un directorio de trabajo contiene el minuto gregoriano UTC exacto de asignación, un guion bajo y un tema de tres o cuatro sustantivos en ASCII minúsculo unidos por guiones bajos simples; el nombre completo tiene como máximo 48 caracteres y ninguna palabra es un nombre de dispositivo de Windows. Los nombres inválidos se rechazan y nunca se normalizan. La asignación crea el directorio de forma exclusiva y avanza el minuto si hay una colisión.

Los scripts auxiliares asignan espacio bajo $KAIZEN/work/ o $DEVROOT/PROJECTS/Kaizen_<project>/work/ y nunca escriben en otra raíz temporal. $KAIZEN/runtime/ y cada $DEVROOT/PROJECTS/Kaizen_<project>/runtime/ conservan estado de procesos y nunca son espacios de trabajo que un agente pueda designar. Las importaciones, la construcción de analizadores, la ayuda, la versión, el manejo de comandos inválidos, el sondeo y las lecturas declaradas no crean nada ni modifican el entorno padre. Los documentos de contrato `docs/KAIZEN_*.md` definen las reglas de especificación del diseño y los procedimientos del resto del árbol.

<a id="4-savmi-in-the-harness"></a>

## 4. SAVMI en el arnés

El método se define en `KAIZEN_SYSTEM.md`; esta sección lo relaciona con las operaciones del arnés. Toda implementación comienza con un registro de plan: `scope plan create` crea el plan y sus tareas, y `scope task create` agrega una tarea a un plan existente. `adapt blocker create` registra un problema del código que detiene el trabajo, e `improve blocker_eval create` registra su investigación. `verify delegation record`, `verify source record` y `verify research record` son responsables de la evidencia de sus dominios, y cada uno cita sus archivos de evidencia mediante sus rutas en el repositorio. `adapt learning create`, `verify learned create` y `manage gotcha create` ejecutan el ciclo LEARNING -> LEARNED -> GOTCHA; el último requiere permiso explícito del propietario. `manage intake` prepara y admite evidencia externa; `improve lab_case create` e `improve lab propose` gestionan casos y propuestas de laboratorio. Consulta los registros con `manage harness status` —desviaciones de doctrina y trabajo pendiente—, `verify learned trace` —una lección LEARNED y su cadena—, `improve blocker_eval search --id` —investigaciones— y `manage evidence search` —evidencia retenida—.

<a id="record-selection"></a>

### Selección de registros

| Situación | Acción |
| --- | --- |
| Cambia el alcance, el riesgo, los criterios de aceptación o una decisión | `scope task create` / `scope task revise` |
| Un problema observado o informado de desempeño de un modelo de IA | `adapt learning create`, con el comando que lo reveló, código de salida, extracto del error y reproducción como evidencia de escritura única |
| Un problema del código que detiene el trabajo | `adapt blocker create` sobre la revisión de tarea del plan propietario |
| Un LEARNING cuya causa raíz queda establecida por la evidencia | `verify learned create`, indicando la causa raíz, la explicación descartada y las rutas del repositorio de los archivos que lo demuestran |
| Un error corregible, sospecha, fallo de prueba esperado o ruido transitorio de herramientas | Corregir o investigar; no registrar |
| Un LEARNED que el propietario del proyecto autoriza explícitamente | `manage gotcha create`, respondiendo afirmativamente a su pregunta |
| Investigar un bloqueo del código con hallazgos y evidencia | `improve blocker_eval create` |
| Mecánica menor, errores tipográficos o intercambios de chat | Solo chat, sin registro |

Que el usuario indique que algo es un problema de desempeño de un modelo de IA constituye la instrucción de registrarlo como LEARNING con `adapt learning create`. Un problema del código no es un LEARNING: es un bloqueo, registrado con `adapt blocker create`. Si no hay un informe del usuario, un síntoma observado por el modelo inicia una clasificación e investigación autónoma, no un registro inmediato: corrige un error real dentro del alcance cuando se conozca la solución y registra un LEARNING cuando permanezca sin resolver un problema real de desempeño de un modelo de IA. No se registran una mera sospecha, un fallo de prueba esperado, ruido transitorio de herramientas ni un error ya corregido. Un modelo nunca escribe un GOTCHA por cuenta propia: `manage gotcha create` y `manage gotcha revise` preguntan en la terminal si el propietario del proyecto dio permiso explícito para ese registro exacto y solo continúan ante una respuesta afirmativa. Los scripts sin supervisión y las comprobaciones de diagnóstico nunca escriben filas GOTCHA reales.

La promoción sigue LEARNING -> LEARNED -> GOTCHA. `verify learned create` promueve un LEARNING que identifica su causa raíz, la explicación que la evidencia descarta y los archivos que lo demuestran, cada uno nombrado por su ruta en el repositorio. En la promoción se lee cada archivo citado, se calcula su hash y se registra con él; se rechaza una ruta que no resuelva a un archivo legible. Un LEARNING admite un LEARNED. `manage gotcha create` promueve un LEARNED a GOTCHA con permiso explícito del propietario del proyecto, confirmado en la solicitud, y `fix_plan_id` puede identificar el plan que contiene la corrección. `verify learned trace` devuelve la cadena completa.

<a id="evidence-ingestion-walkthrough"></a>

### Recorrido de ingesta de evidencia

Ingesta administrada, en lugar de pegar texto sin procesar en el contexto, mediante el ciclo de conformidad de `manage intake`:

```text
python kaizen.py manage intake register --input_json store.json --output_json
python kaizen.py manage intake stage --input_json object.json --output_json
python kaizen.py manage intake admit --input_json admit.json --output_json
```

`register` declara el almacén de contenido, `stage` coloca el objeto en aislamiento y `admit` requiere un comprobante de Verify antes de que algo se incorpore al corpus. Bloquea primero las fuentes externas con `scope source assess` cuando importe la procedencia.

<a id="rules-and-definitions-walkthrough"></a>

### Recorrido de reglas y definiciones

Usa `manage rules search --query "literal phrase"` para palabras clave o frases sin distinguir mayúsculas y minúsculas; agrega `--case_sensitive` para distinguirlas exactamente. Usa `manage definitions` para entradas del diccionario. Guarda un elemento creado con `create --input_json item.json`, inspecciona la revisión guardada con `return --id revision_id --state draft` y usa `edit --apply --input_json application.json` después de que Scope autorice esa revisión exacta.

`sync --input_json sync.json` conserva una fuente proporcionada manualmente y crea borradores individuales de sus elementos. Recupera cada borrador antes de aplicar la selección aprobada. `hash` comprueba la integridad sin escribir; al guardar borradores se calculan automáticamente hashes exactos. Las aplicaciones interrumpidas usan `hash --apply` con su identificador de solicitud y la entrada documentada de reanudación o restauración. La [referencia de comandos](../../../CLI/languages/spanish/GESTIONAR/reglas/CLI_GESTIONAR_reglas.md) explica los campos de carga, las correspondencias de numeración y la recuperación.

Las reglas de máquina usan `manage rules --help` y la opción `--scope machine` del comando final. Los archivos residen bajo `user/files/machine_rules/`, ignorado por git, con `machine_rules.md` como archivo predeterminado. Otra instalación del sistema operativo produce una discrepancia visible de identidad para que el usuario la resuelva; los archivos no se reasignan automáticamente. Las sesiones de modelos locales reciben contexto de máquina. Los archivos públicos de instrucciones no lo reciben.

<a id="5-conversations-daemon-and-extension"></a>

## 5. Conversaciones, demonio y extensión

El diseño de procesos y ciclo de vida —motor bajo demanda, límite del demonio de flota, captura e identidad de sesión— pertenece a los contratos `docs/EXTENSION_protocols.md` y `docs/KAIZEN_records.md`. Procedimientos operativos:

El trabajo de flota inicia el demonio visible en una terminal dedicada que el usuario puede detener, o mediante la acción Flota y motores de la extensión, que abre exactamente esa terminal; nada se inicia automáticamente ni se ejecuta como servicio oculto. Un demonio principal se vincula a un espacio de trabajo configurado a la vez; después de cambiar de espacio de trabajo, detén el demonio anterior e inícialo para la nueva raíz:

```powershell
python kaizen.py daemon run --workspace-root <canonical-project-root>
```

Inspecciona el límite del motor antes de intentar una sesión:

```powershell
python kaizen.py daemon session capabilities --output_json
python kaizen.py daemon session list --output_json
```

Solo pueden iniciarse motores con `drivable: true`. Una opción de proveedor visible pero deshabilitada es un resultado de seguridad, no un error de instalación: la versión instalada falló o aún no superó sus comprobaciones de aislamiento, aprobación, credenciales y perfil. Nunca eludas el control ni sustituyas silenciosamente otro modo de permisos.

Compilación, pruebas e instalación de desarrollo de la extensión:

```powershell
cd extension
npm test
npm run compile
python build_vsix.py
code --install-extension kaizen-controller-0.1.0.vsix --force
```

`--force` reemplaza una compilación de desarrollo instalada con la misma versión para evitar confundir código empaquetado desactualizado con la fuente actual. El grupo Node/VSIX de la extensión es una selección manual explícita de desarrollo en GitHub Actions público y no constituye un control de aprobación de la versión actual.

<a id="what-crosses-the-boundary-and-by-which-mechanism"></a>

### Qué cruza el límite y mediante qué mecanismo

| Mecanismo | Lado de la extensión | Lado de Python | Qué transporta |
| --- | --- | --- | --- |
| Canal de control JSON-Lines por loopback | `vscode_ext/src/protocol.ts` | Servidor `orchestration/loopback.py` iniciado en `supervision/boot_control.py:476-488` | Toda modificación y operación de control en vivo: `session/start`, `session/turn`, `session/close`, `session/rating`, `session/prune`, `session/steer`, `session/interrupt`, `workflow/*`, `fleet/*`, `steer`, `approve`, `cancel`, además de `status` y `ping`. Tabla de operaciones en `supervision/boot_control.py:527-636`. |
| Vía de lectura de CLI | `vscode_ext/src/kaizenCli.ts:73` | `kaizen.py` y luego `savmi/entrypoint.py::main` | Lecturas breves que no inician procesos y funcionan con el motor detenido: `verify database check` (`schemaWarnings.ts:36`) y `manage vector search` (`vectorDataWarnings.ts:47`) para la proyección de estado del espacio de trabajo, que lee cuando se conecta su primer consumidor, cuando cambia la huella de sus entradas y mediante un temporizador alternativo de 60 segundos mientras haya un consumidor conectado (`healthProjection.ts:23`, `:155-171`, `:233-240`); y el subcomando por stdin `capability-snapshot` (`kaizenCli.ts:118`, `savmi/entrypoint.py::main`) para la instantánea de capacidades persistida después de una solicitud en vivo fallida a `session/capabilities` (`sessionReadClient.ts:89-99`). Las listas de sesiones, páginas de eventos y entrada/salida del modelo se leen únicamente mediante loopback (`sessionReadClient.ts:32-42`, `:113-124`). |
| Creación de procesos | `vscode_ext/src/engineSupervisor.ts:255` y `vscode_ext/src/startDaemon.ts:45` | `orchestration/daemon_cli.py` | Iniciar el motor bajo demanda como proceso hijo o el demonio de terminal visible que el usuario puede detener. Argv es `kaizen.py daemon run --workspace-root <root>`, y el proceso hijo del motor agrega `--parent-watch`, con el pid del host de extensión propietario cuando se conoce. |
| Puente de stdin | `vscode_ext/src/kaizenCli.ts` `kaizenStdinCommand`, llamado desde `composerProfileStoreClient.ts:3` | `composer_profile_store.py` mediante `savmi/entrypoint.py::main` | Un objeto JSON acotado por stdin, para que las frases de contraseña de transferencia de perfiles nunca aparezcan en argv, el entorno ni un archivo temporal. |

Hay dos cosas que **no** cruzan, y los diagramas lo muestran por omisión.

La extensión no puede acceder al embudo vectorial. `vector_store.py` es la única interfaz cliente hacia un fragmento (`vector_store.py:1-7`), reside en el proceso Python y la fila de vectores derivados de la extensión lee el bloque `derived_vectors` de la carga de estado del demonio. `vectorPlane.ts:10-14` establece que hacer responsable de la verdad del plano derivado a la lectura de estado vectorial de cada sondeo iniciaría o prolongaría un embudo, algo que prohíbe la regla de pureza de lectura del embudo. La lectura separada `manage vector search` de `vectorDataWarnings.ts:47` es la vía de advertencia de la campana, y `code_vectors/status.py:85-89` documenta que esta lectura llega únicamente a la base de datos de control.

La webview nunca cruza el límite del proceso. No tiene Node ni API de VS Code; `webview/main.ts:28` obtiene el identificador postMessage y cada dato que representa llegó mediante `chatRenderer.ts:32` y `chatRenderer.ts:166`.

<a id="6-skills"></a>

## 6. Habilidades

Las habilidades residen en el almacén externo; `.agents/skills` y `.claude/skills` son interfaces opcionales nativas de los hosts. La autoridad canónica de los paquetes y los ejes independientes de publicación y validación de interfaces se rigen por la regla del plano de habilidades situada en `generation/PENDING_RULES.md` hasta que se incorpore la refactorización de habilidades; los comandos siguientes son su orientación operativa.

Un proyecto consume una habilidad únicamente mediante su enlace de carpeta bajo `.agents/skills` o `.claude/skills`. Ningún comando final introduce la prosa de una habilidad en el contexto del modelo. La interfaz de gestión siguiente informa el estado del almacén, los enlaces y la instantánea, y antes de la inicialización `verify skill check` informa que no hay una instantánea aplicada.

Secuencia de inicialización: `manage skills register` planifica los enlaces de carpetas del proyecto y los aplica mediante `apply` con el hash `confirm_plan` informado; `manage skills rebuild` planifica y aplica el índice del almacén de la misma forma; `manage skills reconcile` planifica la instantánea de contexto de habilidades y la aplica cuando `confirm_plan` contiene el hash de plan informado; luego `verify skill check` indica si la instantánea registrada coincide con las interfaces actuales. El instalador inicializa la base de datos de control antes de todo esto, así que ningún paso de habilidades ejecuta `manage database reconcile`.

La interfaz de gestión:

- `manage skills search` informa los hashes del paquete de cada habilidad del almacén y el estado del enlace de carpeta en cada host, sin escribir.
- `manage skills register` inspecciona, planifica o aplica la reconciliación de enlaces del proyecto.
- `manage skills rebuild` inspecciona, planifica o aplica el índice de habilidades expuestas.
- `manage skills reconcile` planifica o aplica la instantánea de contexto de habilidades; `apply` escribe únicamente después de que el plan recalculado coincida con el campo `confirm_plan`.
- `verify skill check` informa la vigencia de la base de datos frente al estado actual por separado de la salud de los paquetes.

Las acciones de estado y planificación solo emiten datos. Las modificaciones del sistema de archivos y de la base de datos requieren una acción `apply` explícita, aprobación del propietario y el `plan_sha256` coincidente. La base de datos de control almacena metadatos de enrutamiento y observaciones validadas; las herramientas Python siguen siendo la autoridad para paquetes, clasificación de remotos Git, enlaces e índices.

<a id="7-verification-before-success"></a>

## 7. Verificación antes de declarar éxito

- Vuelve a leer la solicitud del usuario y el Scope activo; comprueba cada criterio de aceptación.
- Ejecuta las pruebas, formateadores, analizadores, validadores o comandos de comprobación rápida pertinentes; registra artefactos de prueba y hashes cuando sea práctico.
- Indica qué pasó, qué falló y qué no se ejecutó.
- Precaución: un formateador para todo el repositorio puede alcanzar trabajo temporal local no relacionado; prefiere comprobaciones dirigidas al Markdown que modificaste.

<a id="8-public-surfaces"></a>

## 8. Interfaces públicas

Los documentos públicos bajo control de versiones explican el sistema portátil y el arnés local. Las reglas de máquina permanecen en `user/files/machine_rules/`, ignorado por git, y se sirven únicamente a sesiones de modelos locales dirigidas por Kaizen. Antes de preparar una salida pública, inspecciona archivos bajo control de versiones, archivos ignorados o generados destinados a exportación, exportaciones e informes de la base de datos local, rutas personales, identificadores de máquina generados y cadenas que parezcan secretos.

<a id="9-first-time-setup-and-installer-contract"></a>

## 9. Primera instalación y contrato del instalador

**Idioma de instalación**

La instalación nativa puede mostrar inglés o español sudamericano neutro antes de instalar Python. Pasa `-LanguagePack spanish` o `-Idioma spanish` a los scripts de PowerShell y a `Install-Agent-Kaizen.cmd`; pasa `--language-pack spanish` o `--idioma spanish` a los scripts de Bash. `SetDevRoot.cmd` usa `/language-pack spanish` o `/idioma spanish`. La selección se aplica a esa invocación: un selector explícito tiene prioridad sobre el valor de `AK_LANGUAGE_PACK` del proceso hijo; en su ausencia, el valor predeterminado es `english`. Esto no cambia el idioma del arnés en `configuration.toml`.

Mantén unido el paquete completo de `setup/`, incluidos `installer-language.ps1`, `installer-language.sh`, `installer-language.cmd`, las carpetas auxiliares de cada plataforma y `languages/`. Todos los idiomas tienen las mismas claves temáticas. PowerShell y Bash leen paquetes TSV en UTF-8; CMD usa un enlace de subconjunto generado por idioma. Las opciones escritas en inglés siguen siendo válidas. `-Help` / `-Ayuda`, `--help` / `--ayuda` y `/help` / `/ayuda` de SetDevRoot muestran ayuda sin efectos de instalación.

```powershell
setup\Install-Agent-Kaizen.cmd -Idioma spanish -Ayuda
setup\Install-Agent-Kaizen.cmd X:\dev -Idioma spanish -ListarPasos -SinPausa
setup\SetDevRoot.cmd /idioma spanish /ayuda
```

```sh
bash setup/install-agent-kaizen.sh --idioma spanish --ayuda
bash setup/install-agent-kaizen.sh "$HOME/dev" --idioma spanish --listar-pasos
```

El pequeño reenviador CMD usa diagnósticos de arranque bilingües antes de que PowerShell vincule sus argumentos; reenvía los argumentos originales sin cambios. Los datos de idioma ausentes o inválidos también tienen un mensaje de recuperación bilingüe. Las restricciones de la política de ejecución del host siguen vigentes. Los planes JSON, los valores almacenados de pasos, estados y motivos, las rutas, los hashes, los argumentos privados y los diagnósticos de origen conservan sus identidades canónicas. Los valores predeterminados de confirmación y las reglas de no-input/assume-yes no cambian. El soporte nativo de idiomas no amplía el alcance de plataformas de la versión admitida ni afirma que se ejecutó un instalador en una plataforma no disponible.

Los puntos de entrada del instalador y sus scripts auxiliares se encuentran en esta carpeta `setup/`:

- Windows: `setup/Install-Agent-Kaizen.cmd`, un lanzador mínimo que siempre entrega una ejecución interactiva normal a una **ventana dedicada de Windows PowerShell 5.1 con privilegios elevados**, claramente titulada, mediante UAC; las opciones de automatización como `-SelfTest` / `-PlanOnly` / `-ListSteps` / `-NoPrompt` se ejecutan en la terminal actual.
- Antes de pedir una decisión sobre una carpeta o herramienta, esa ventana de PowerShell explica que Agent Kaizen es una implementación local del sistema Kaizen para mejorar el trabajo de agentes de programación con IA y que `DEVROOT` es la carpeta principal de sus herramientas administradas, entornos, proyectos y registros de instalación.
- Luego el instalador elige `DEVROOT`, aprovisiona Git y GitHub CLI (`gh`) administrados según las elecciones de propiedad descritas más abajo, instala Python en `DEVROOT\Python\Python312`, ofrece el menú de herramientas de desarrollo, clona el repositorio en `DEVROOT\agent-kaizen`, crea el entorno virtual compartido, instala dependencias, genera el espacio de trabajo y el lanzador de VS Code, crea un almacén hermano `SKILLS` vacío e inicializa la base de datos.
- Herramientas Git/GitHub de Windows: Git es el programa obligatorio de control de versiones; `gh` es el cliente de línea de comandos de GitHub seleccionable por separado para autenticación, solicitudes de incorporación de cambios, incidencias, Actions, versiones y llamadas a la API; GitHub Desktop es una aplicación gráfica independiente cuyo Git incluido no satisface ninguna de las dos elecciones de herramientas administradas. El valor predeterminado es Git administrado por el instalador bajo `DEVROOT\Git` y `gh` administrado por el instalador bajo `DEVROOT\GitHubCLI`, incluso cuando PATH, una instalación del sistema o GitHub Desktop expongan otra copia. Los usuarios interactivos pueden omitir `gh` explícitamente. Reutilizar Git o `gh` externos requiere seleccionar explícitamente el modo y la ruta exacta del ejecutable; la detección por sí sola nunca lo selecciona.
- Herramientas de desarrollo y Turso: `pyturso` es la distribución Python instalada por pip, mientras el código de la aplicación la verifica con `import turso`.
- Un wheel precompilado compatible de `pyturso` permite evitar Rust local: coloca `pyturso-*.whl` en `DEVROOT\wheels` o en `wheels\` del repositorio, o pasa tanto `-PyTursoWheelUrl <https-wheel-url>` como `-PyTursoWheelSha256 <64-hex-sha256>`; se rechaza cualquiera de los dos argumentos de wheel remoto si falta el otro, porque el wheel contiene código nativo ejecutable.
- El instalador verifica el hash proporcionado, comprueba las etiquetas del wheel frente al entorno virtual o al intérprete Python que reutilizará esta ejecución, usa un wheel compatible sin instalar Rust ni Visual Studio Build Tools para esta dependencia y rechaza un artefacto que no coincida.
- Sin un wheel compatible, pip compila la misma distribución `pyturso` desde el código fuente y necesita **Rust + Visual Studio Build Tools**.
- El paquete de host de Rust, el componente MSVC y la arquitectura de Developer Shell siguen la arquitectura nativa de Windows x86/x64/ARM64.
- El menú de herramientas ofrece esa cadena de compilación desde el principio, y los SDK de .NET, CMake, Node.js y VS Code como opciones que se instalan al final. El paso de VS Code también instala las extensiones de Claude Code (`anthropic.claude-code`) y Codex (`openai.chatgpt`) mediante la línea de comandos del VS Code validado o instalado, y conserva una extensión ya instalada.
- Opciones: `-WithRust -WithBuildTools -WithDotNet -WithCMake -WithNode -WithVSCode -NoDevTools`.
- Una compilación exitosa desde fuentes se almacena en caché en `DEVROOT\wheels`.
- Cuando se instalan Build Tools, se escribe en el repositorio un lanzador `open-agent-kaizen-devshell.cmd` con el entorno de desarrollo de VS y el entorno virtual.
- Linux/macOS: `setup/install-agent-kaizen.sh` instala git y Python mediante el administrador de paquetes del sistema, clona el repositorio y luego ejecuta `setup/setup.sh`, que también funciona de forma independiente en un repositorio ya clonado.
- Las habilidades son opcionales y se entregan vacías: `setup/link-skills.ps1` / `setup/link-skills.sh` clonan el almacén de habilidades que elijas y lo enlazan a `.agents/skills` + `.claude/skills`.
- `setup/SetDevRoot.cmd` establece únicamente la variable de entorno de usuario `DEVROOT`.

Los proyectos duplicados eligen la propiedad del código fuente de la extensión durante la instalación: Windows usa `-ExtensionMode link|copy` con `-ExtensionId` y `-ExtensionDisplayName` para el modo copia; POSIX usa `--extension-mode`, `--extension-id` y `--extension-display-name`.

El plan sin acciones informa el estado del proyecto —`ABSENT`, `MANAGED` o `FOREIGN`—, el estado de la extensión y la acción exacta de crear, no hacer nada, convertir o denegar; sin una ruta explícita para el JSON del plan no realiza ninguna escritura bajo `DEVROOT`.

Aplicar una duplicación en cualquiera de las plataformas muestra la topología resuelta y requiere confirmación interactiva o `-AssumeYes` / `--assume-yes` explícito; no-prompt/no-input por sí solos no pueden autorizar modificaciones.

El descubrimiento de fuentes prioriza el proyecto nombrado explícitamente; en caso contrario, acepta un único hijo directo elegible renombrado, incluido uno cuyo nombre empiece con punto, y rechaza la ambigüedad.

Una nueva ejecución administrada coincidente conserva los documentos y setup copiados, los lanzadores, la base de datos, las habilidades, los archivos del espacio de trabajo, la personalización copiada de la extensión y el enlace de recuperación retenido descrito más abajo.

La conversión de enlace a copia construye y valida una preparación hermana filtrada, renombra de forma exclusiva el enlace activo al principal hacia una cuarentena hermana aleatoria, verifica el objeto movido y solo entonces confirma la copia; si el destino está ocupado, preserva tanto el objeto competidor como la cuarentena e informa `RECOVERY REQUIRED`.

Después del éxito, el instalador retiene exactamente un enlace de recuperación inactivo al principal exacto, `.vscode_ext.ak-link-*`, cuyo nombre empieza con punto; imprime su ruta y propósito y no crea ningún artefacto adicional en una nueva ejecución `NOOP_COPY`.

La eliminación portátil vinculada a un identificador abierto no está disponible en las vías implementadas del instalador para Windows, Linux y macOS, por lo que una eliminación automática por ruta reabriría una condición de carrera por intercambio; por eso, limpiar este artefacto de recuperación inactivo es una acción explícita del propietario sobre el sistema de archivos.

Se deniega la conversión de copia a enlace.

El modo copia requiere un identificador y un nombre visible diferentes de los del principal y de cada `DEVROOT/<project>/vscode_ext/package.json` válido en hijos directos visibles o con prefijo de punto; un manifiesto presente en un proyecto hijo directo enumerado se rechaza por defecto si está malformado, es ilegible o tiene un conflicto, y también se rechaza una topología de destino ajena o con puntos de reanálisis.

Este análisis acotado de manifiestos de hijos directos es la autoridad portátil de comprobación previa: los instaladores nunca inspeccionan ni escriben perfiles de VS Code, así que confirma el `publisher.name` copiado al instalar el VSIX, porque un identificador idéntico ya instalado implica un reemplazo y no una extensión paralela.

La extensión toma su raíz de Kaizen del espacio de trabajo abierto cuando este es una raíz de Kaizen; si no, de la variable de entorno `KAIZEN`; y, si tampoco existe, de la instalación de Agent Kaizen que `Kaizen: Select Master Project` guarda en la configuración de usuario con alcance de máquina `kaizen.masterProject`. Cada candidato debe contener los archivos centinela de Kaizen. DEVROOT debe estar configurado antes de que la extensión pueda operar, y una instalación guardada debe estar dentro de DEVROOT.

La `kaizenRoot` resuelta es propietaria de las herramientas, la base de datos, el entorno de ejecución del proveedor, el protocolo y la terminal del demonio; la `workspaceRoot` abierta sigue siendo la autoridad para los destinos de fuentes, contexto y diferencias, el directorio de trabajo de procesos y las políticas del espacio de trabajo.

Contrato de experiencia de usuario del instalador:

- Explica Agent Kaizen y la función de `DEVROOT` antes de la primera pregunta. Antes de cada elección, explica qué hace el componente, si es obligatorio, su valor predeterminado, su destino, quién administra las actualizaciones, cualquier efecto sobre el `PATH` del usuario y qué implica seleccionarlo u omitirlo. Muestra el plan de instalación resuelto antes de comenzar los cambios efectivos.
- Cada paso debe validar previamente, aplicando el pilar Verify a la instalación: detectar un resultado válido ya presente y omitir su descarga o instalación, de modo que una nueva ejecución sea económica y no tenga efectos secundarios. Las descargas reutilizan un archivo válido ya descargado; las instalaciones comprueban si ya está instalado antes de ejecutarse; los archivos generados solo se escriben cuando cambia su contenido; el entorno solo se escribe cuando cambia el valor. Realiza trabajo únicamente cuando la validación falle y vuelve a validar después. Los repositorios existentes de Agent Kaizen y de las habilidades seleccionadas se validan y reutilizan sin `fetch` ni `pull` por defecto; `-UpdateExisting` habilita explícitamente fetch y actualización de avance rápido, mientras `-Ref` solicita el fetch del repositorio principal necesario para resolver esa referencia.
- Elige o valida `DEVROOT` antes de inicializar herramientas. En automatización, no recurras silenciosamente a una raíz de desarrollo en la unidad del sistema; pasa explícitamente la raíz prevista.
- Git es obligatorio y `-GitMode managed` es el valor predeterminado.
- Git administrado reside bajo `DEVROOT\Git`; `gh` administrado, bajo `DEVROOT\GitHubCLI`; `-GhMode managed` es el valor predeterminado y los usuarios interactivos pueden elegir `skip` explícitamente.
- Sus directorios de ejecutables se anteponen al `PATH` del proceso actual y, salvo que se establezca `-NoUserEnvWrites`, al `PATH` persistente del usuario.
- Las nuevas ejecuciones requieren la versión administrada fijada, reparan la entrada de PATH y reutilizan la instalación cuando se valida.
- Una raíz administrada ausente, inválida o con una versión distinta se reemplaza únicamente después de validar la descarga fijada, extraerla en preparación y comprobar el ejecutable y su versión; una promoción fallida se revierte y la raíz anterior inválida se conserva para diagnóstico.
- Agent Kaizen es propietario de estas instalaciones administradas y de sus actualizaciones a versiones fijadas.
- `-GitMode external -GitPath <git.exe>` y `-GhMode external -GhPath <gh.exe>` son contratos explícitos de reutilización. Proporcionar `-GitPath` o `-GhPath` sin su modo también selecciona el modo externo. El instalador requiere una ruta absoluta de archivo, valida el ejecutable seleccionado como la herramienta solicitada y luego lo usa sin asumir su propiedad, moverlo, actualizarlo, desinstalarlo ni agregarlo al `PATH` persistente del usuario. `-NoPrompt` nunca infiere una ruta externa: el modo externo sin su ruta falla antes de comenzar la instalación.
- Las descargas se escriben en archivos parciales únicos del mismo directorio; se comprueban frente a la longitud de respuesta cuando el servidor la proporciona y frente a la estructura esperada del paquete; se verifican contra SHA-256 siempre que exista una fijación o un hash obligatorio del invocador; y solo entonces se promueven atómicamente a la ruta canónica de caché.
- El resumen de los bytes promovidos se registra junto al artefacto y se informa, de modo que un artefacto cuyo origen no pueda fijarse conserve de todos modos una declaración después.
- Un artefacto en caché se reutiliza únicamente cuando su hash vuelve a coincidir con un resumen declarado: el valor fijado por quien lo invoca o el de ese registro. La forma y el tamaño por sí solos nunca autorizan su reutilización; una entrada de caché sin declaración se descarga nuevamente en lugar de considerarse confiable.
- Los artefactos inválidos o incompletos nunca se ejecutan; los archivos parciales rechazados y sus motivos se conservan bajo el área de trabajo de instalación para diagnóstico.
- Los registros y el estado de instalación residen en las carpetas `setup/logs/` y `setup/state/` del repositorio, ignoradas por git. Los registros de comandos nativos están bajo `setup/logs/`. Al finalizar una ejecución efectiva, `setup-state.json` registra `COMPLETE`, `PARTIAL` o `FAILED`; la selección resuelta y la intención de actualización; el modo de Git y `gh`, ruta exacta, versión informada, fuente, procedencia, arquitectura y resultado de validación; fallos opcionales; y resultados por paso. El paquete de soporte registra las mismas decisiones de proveedores y evidencias de validación necesarias para diagnosticar una nueva ejecución.
- Los comandos nativos de larga duración deben pasar por los componentes de ejecución del instalador para que el usuario vea el paso `N/M`, rangos de porcentaje total, tiempo transcurrido, salida reciente y rutas de registros de comandos.
- Los asistentes de descarga muestran bytes descargados, bytes totales y tiempo restante estimado cuando existe `Content-Length`; de lo contrario, muestran una línea de progreso con total desconocido.
- Un paso omitido por el usuario, por ejemplo una herramienta opcional deseleccionada, debe informarse de manera diferenciada como omitido, nunca como `OK`, para que la transcripción deje claro qué se instaló y qué no.
- Un fallo de un paso obligatorio o del núcleo es `FAILED` y termina con un código distinto de cero. El fallo de una herramienta opcional seleccionada no impide intentar otras herramientas opcionales independientes; el resumen final informa por separado la preparación del núcleo, marca la ejecución completa como `PARTIAL`, enumera cada opción fallida u omitida y termina con un código distinto de cero. Una nueva ejecución reutiliza el trabajo completado y validado y reintenta solo resultados ausentes o inválidos.
- Todo panel fijo de progreso debe limpiarse por sí mismo —mostrar solo la actividad actual— y no parpadear: reserva un bloque fijo, redibújalo en una pasada rellenando todo el ancho de las líneas, sin borrados parciales, limita la frecuencia de actualización y pasa limpiamente a salida de desplazamiento normal en un host sin soporte de cursor o con `-NoProgressHeader`.
- Las instalaciones de cadenas de herramientas seleccionables persisten su `PATH` de usuario y la variable de entorno raíz correspondiente tanto en la instalación nueva como cuando ya están presentes, para reparar una ejecución anterior interrumpida al volver a ejecutarlas; Node además establece un prefijo global de npm bajo `DEVROOT` y lo agrega al `PATH`.
- `-NoPrompt` es el modo no interactivo canónico: usa parámetros explícitos y valores predeterminados documentados, nunca hace preguntas y falla temprano cuando una elección requerida no tiene un parámetro o valor predeterminado válido. Los modos de seguridad sin ejecución efectiva no deben realizar descargas, ejecutar administradores de paquetes o herramientas externas, abrir interfaces gráficas ni escribir el entorno del usuario.

Opciones de Windows:

```powershell
setup\Install-Agent-Kaizen.cmd X:\dev -ListSteps -NoPause
setup\Install-Agent-Kaizen.cmd X:\dev -PlanOnly -NoNetwork -NoExternalActions -NoUserEnvWrites -EmitPlanJson X:\dev\agent-kaizen\setup\state\installer-plan.json -NoPause
setup\Install-Agent-Kaizen.cmd X:\dev -SelfTest -NoNetwork -NoExternalActions -NoUserEnvWrites -NoPause
setup\Install-Agent-Kaizen.cmd X:\dev -NoPrompt -GitMode managed -GhMode managed
setup\Install-Agent-Kaizen.cmd X:\dev -NoPrompt -GitMode managed -GhMode skip
setup\Install-Agent-Kaizen.cmd X:\dev -NoPrompt -GitMode external -GitPath X:\tools\Git\cmd\git.exe -GhMode external -GhPath X:\tools\GitHubCLI\gh.exe
setup\Install-Agent-Kaizen.cmd X:\dev -NoPrompt -UpdateExisting
setup\Install-Agent-Kaizen.cmd X:\dev -NoPrompt -PyTursoWheelUrl <https-wheel-url> -PyTursoWheelSha256 <64-hex-sha256>
```

El primer ejemplo no interactivo de propiedad expresa los valores predeterminados; `setup\Install-Agent-Kaizen.cmd X:\dev -NoPrompt` es equivalente. Git no tiene modo de omisión porque el instalador lo requiere. `gh` es independiente de Git, por lo que `-GhMode skip` lo omite sin cambiar el proveedor de Git. `-UpdateExisting` es de elección explícita: sin él, un repositorio principal válido existente y las habilidades seleccionadas existentes se reutilizan sin sincronización de red. `-NoNetwork` también trata las fuentes de repositorio UNC/SMB y `file://host/...` como red y las rechaza por defecto en lugar de leer un recurso compartido remoto.

Opciones de Linux/macOS:

```sh
bash setup/install-agent-kaizen.sh "$HOME/dev" --list-steps
bash setup/install-agent-kaizen.sh "$HOME/dev" --plan-only --no-network --no-external-actions --no-user-env-writes --emit-plan-json "$HOME/dev/agent-kaizen/setup/state/installer-plan.json"
bash setup/install-agent-kaizen.sh "$HOME/dev" --self-test --no-network --no-external-actions --no-user-env-writes --no-input
bash setup/setup.sh "$HOME/dev" --pyturso-wheel-url <https-wheel-url> --pyturso-wheel-sha256 <64-hex-sha256>
```

`--pyturso-wheel-url` y `--pyturso-wheel-sha256`, con variables de entorno `AK_PYTURSO_WHEEL_URL` y `AK_PYTURSO_WHEEL_SHA256`, son los equivalentes POSIX de `-PyTursoWheelUrl` / `-PyTursoWheelSha256`: se rechaza cualquiera de los dos si falta el otro antes de ejecutar el primer paso, porque un wheel contiene código nativo ejecutable.

El resumen se verifica en un archivo temporal y el wheel llega a la caché solo después de que coincida; un wheel en caché cuyo resumen recalculado ya no coincida se pone en cuarentena y la ejecución se detiene en lugar de continuar usándolo.

`https://sh.rustup.rs` es una redirección cambiante que el repositorio no puede fijar, así que el script de rustup se verifica por estructura y tamaño y se ejecuta únicamente cuando supera esa verificación.

El resumen con el que se verificó se registra e informa después, de modo que una ejecución posterior rechace un script en caché que ya no produzca ese resumen en lugar de ejecutarlo solo por su estructura; establece `AK_RUSTUP_INIT_SHA256` para fijarlo explícitamente y lograr una instalación reproducible de la cadena de herramientas.

Los instaladores opcionales —`install-pytorch`, `install-ollama`, `install-comfyui` y `link-skills`— siguen el mismo patrón de opciones de planificación, lista, autocomprobación y seguridad. Los instaladores opcionales basados en Python deberían preferir el entorno virtual compartido en `DEVROOT/Python/venvs/kaizen`, salvo que el invocador pase una elección explícita de otro Python.

Los entornos de ejecución de modelos locales se administran bajo DEVROOT: `install-ollama` y el flujo de perfiles de llama.cpp colocan perfiles versionados bajo `DEVROOT`, con directorios por plataforma y punteros de selección `active.json`, para que el propietario controle qué bifurcación y versión de cada entorno sirve los modelos. Flota y motores descubre, selecciona e inicia el perfil activo en una terminal visible que el usuario puede detener; las instalaciones de Ollama del sistema o de PATH no se usan ni deben ejecutarse, porque ocupan `127.0.0.1:11434` y el entorno seleccionado de DEVROOT rechaza correctamente un puerto ocupado. El catálogo Modelo del chat solo se llena mientras está en ejecución el entorno seleccionado; si está detenido, el selector Modelo muestra «Runtime not running - start it in Fleet & Engines».

Notas sobre Windows Sandbox:

- Windows Sandbox es un arnés de pruebas de casos excepcionales. Hay una plantilla genérica preparada en [`tests/windows-sandbox-template.wsb`](../../../../tests/windows-sandbox-template.wsb); ejecútala o adapta su `MappedFolder` comentado para probar cambios locales del instalador o del repositorio.
- **Deshabilitar Smart App Control en el `.wsb`, mediante `LogonCommand`, es la clave** para que el instalador tenga éxito: las imágenes base recientes de Windows 11 incluyen SAC en modo Enforce, que bloquea silenciosamente el proceso hijo MSI de Python por usuario y los módulos nativos sin firma. La plantilla establece `HKLM\SYSTEM\CurrentControlSet\Control\CI\Policy\VerifiedAndReputablePolicyState=0` + `CiTool.exe -r` y deshabilita la protección en tiempo real de Defender al iniciar sesión. Si SAC sigue apareciendo habilitado, cierra y vuelve a abrir el `.wsb` una vez.
- Mantén las asignaciones del sandbox **al mínimo**: asigna solo una pequeña carpeta de preparación, nunca un repositorio Git completo, porque las uniones y el tamaño desestabilizan el sandbox. El instalador clona el repositorio desde cero, por lo que no necesita que esté asignado.
- Usa un `DEVROOT` explícito con escritura.
- Las fuentes del instalador o del repositorio pueden estar en una carpeta asignada de solo lectura; las escrituras deben ir bajo `DEVROOT`.
- La inicialización de winget se ejecuta en la sesión de PowerShell elevada del instalador, primero mediante registro: ejecuta `Add-AppxPackage -RegisterByFamilyName -MainPackage Microsoft.DesktopAppInstaller_8wekyb3d8bbwe` antes de cualquier descarga, lo que habilita winget cuando las dependencias de marcos de App Installer ya están preparadas, como en un Sandbox reutilizado.
- En un Sandbox completamente nuevo, ese registro falla con `0x80073CF9` porque los marcos del paquete —VCLibs `14.0.33519.0`, UI.Xaml y WindowsAppRuntime 1.8— no están preparados; la alternativa instala entonces el redistribuible Windows App Runtime 1.8 (`windowsappruntimeinstall`), reintenta el mismo registro y finalmente descarga Desktop VCLibs, UI.Xaml y el paquete App Installer; `Repair-WinGetPackageManager` se omite en Sandbox, donde falla con `0x80070005`.
- winget es opcional: Git administrado, `gh` administrado y Python tienen vías de descarga dirigidas a DEVROOT.
- El autoextractor de PortableGit, el instalador de Windows App Runtime, el iniciador WiX-burn de Python y Visual Studio Build Tools usan `Start-Process -Wait -PassThru`; Windows PowerShell espera todo el árbol de procesos y registra su `Process.ExitCode` real antes de continuar la validación en disco. Python se instala en `DEVROOT\Python\Python312` con `/quiet InstallAllUsers=0 TargetDir=... PrependPath=0` y `/log`; el diagnóstico `python-install-*.log` se escribe bajo la carpeta `logs/` de instalación y se replica mediante `AK_LOG_MIRROR`. A partir de él se crea el entorno virtual compartido en `DEVROOT\Python\venvs\kaizen`.
- La distribución fijada `pyturso` se importa como `turso`. Un wheel precompilado compatible evita instalar Rust y Build Tools localmente; sin uno, pip la compila desde fuentes con esa cadena de herramientas. Smart App Control Enforce puede bloquear binarios sin firma; el instalador detecta SAC y advierte sobre él en las comprobaciones previas, pero no se detiene.
- Establece `AK_LOG_MIRROR`, o asigna un `C:\ak-logs` con escritura en el `.wsb`, para copiar los registros de instalación fuera del Sandbox temporal antes de que se cierre.

Los pasos de instalación dirigidos a personas están en el [`README.md`](../README.md) del repositorio.
