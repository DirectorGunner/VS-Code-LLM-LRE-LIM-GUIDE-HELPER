<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
> Traducción de consulta al español sudamericano. El documento original y las instrucciones vigentes conservan su autoridad; esta copia no constituye una fuente ejecutable de gobernanza.
>
> Fuente: [docs/legacy_scripts/skill_package_prompt_builder.md](../../../legacy_scripts/skill_package_prompt_builder.md) · SHA-256: `50ee701ba8db5a2faa93aee3a58e7b7e03778f61555c86530607b5af6da5b64f` · [Índice en español](../INDEX.md)

# skill_package_prompt_builder.py

`skill_package_prompt_builder.py` es un generador interactivo de instrucciones para crear o actualizar paquetes de habilidades de agentes de alta calidad. Te entrevista, registra tus decisiones, verifica que las instrucciones generadas incluyan las cláusulas de seguridad y calidad requeridas, y luego imprime un texto listo para pegar en Codex o Claude.

El script no llama a un LLM, descarga páginas web, inspecciona fuentes remotas ni construye el paquete. Prepara las instrucciones que luego ejecutará un agente de VS Code.

<a id="quick-start"></a>

## Inicio rápido

Ejecuta desde la raíz del repositorio:

```powershell
python .\docs\legacy_scripts\skill_package_prompt_builder.py
```

Usa Python 3.10 o posterior. De forma predeterminada, el script solo usa la biblioteca estándar. Si activas el ciclo opcional de asistencia con LLM, puede utilizar `json-repair` para interpretar con mayor fiabilidad respuestas JSON pegadas con errores:

```powershell
pip install json-repair
```

El script intenta copiar las instrucciones generadas al portapapeles. Siempre las imprime entre marcadores claros en la terminal, por lo que puedes copiarlas manualmente si falla el acceso al portapapeles.

<a id="flag-driven-cli"></a>

## CLI controlada mediante opciones

Ejecutar el script sin argumentos sigue iniciando la entrevista interactiva. La interfaz argparse agrega ayuda explícita, versión, comandos de gestión y generación no interactiva:

```powershell
python .\docs\legacy_scripts\skill_package_prompt_builder.py --help
python .\docs\legacy_scripts\skill_package_prompt_builder.py --version
python .\docs\legacy_scripts\skill_package_prompt_builder.py run
```

Usa `generate` para construir las instrucciones a partir de opciones, sin preguntas interactivas:

```powershell
python .\docs\legacy_scripts\skill_package_prompt_builder.py generate `
  --skill-name "Demo Skill" `
  --skill-slug demo-skill `
  --purpose "give an agent focused guidance for demo workflows" `
  --triggers "when the user asks about demo workflows" `
  --source "label=Demo docs;type=url;location=https://example.com/docs;priority=high;trust=verified;use=workflow rules" `
  --source-license unknown `
  --risk high `
  --no-clipboard
```

Si se proporciona `--session`, `generate` parte del último borrador o ejecución de esa sesión. Sin `--session`, parte de los valores predeterminados incorporados. Las opciones CLI reemplazan esos valores para la ejecución. Las ejecuciones generadas se registran de forma predeterminada en las zonas de sesiones, borradores, historial y desarrollo descritas más abajo; usa `--no-log` para una ejecución aislada sin estado.

Opciones habituales de `generate`:

- `--session`: raíz de sesión o nombre exacto de la sesión que se usará como valores predeterminados.
- `--session-name`: nombre de una nueva sesión creada por CLI.
- `--skill-name`, `--skill-slug`, `--purpose`, `--target-agents` (`Codex`, `Claude` o `both`).
- `--skill-category`: identificador de la categoría principal de la taxonomía de 9 categorías: `library-api-reference`, `product-verification`, `data-fetching-analysis`, `business-process-automation`, `code-scaffolding-templates`, `code-quality-review`, `ci-cd-deployment`, `runbook` o `infrastructure-operations`.
- `--triggers`, `--example-tasks`, `--negative-triggers`.
- `--workflow`, `--files`, `--doc-depth`, `--verification`.
- `--known-gotchas`, `--quality-rubric`, `--observation-method`.
- `--privacy`, `--out-of-scope`, `--risk`.
- `--source-license`, `--build-intent`, `--parallelism`.
- `--memory-file-policy`: `assess-then-ask`, `read-only` o `edit-with-explicit-approval`.
- `--subagent-review-policy`: `nontrivial`, `high-risk-only`, `optional` o `none`.
- `--sources-file`: archivo JSON del registro de fuentes.
- `--source`: especificación de fuente separada por punto y coma; se puede repetir.
- `--raw`: imprime solo el cuerpo de las instrucciones, sin marcadores de terminal.
- `--output`: también escribe el texto emitido en un archivo.
- `--no-clipboard`: desactiva la copia al portapapeles en esta ejecución.
- `--backup-mode`: comportamiento de respaldo para una ejecución.
- `--no-log`: no agrega la ejecución al registro situado junto al script.

Las especificaciones de fuentes usan pares clave/valor:

```powershell
--source "label=Docs;type=official-docs;location=https://example.com;priority=high;trust=official;use=format rules"
```

Usa `--sources-file` cuando un valor de fuente necesite punto y coma o cuando quieras un registro que pueda revisarse:

```json
{
  "sources": [
    {
      "label": "Claude skills documentation",
      "stype": "official-docs",
      "location": "https://code.claude.com/docs/en/skills",
      "priority": "high",
      "trust": "official",
      "intended_use": "skill format and authoring rules"
    }
  ]
}
```

Las claves `type` y `use` del formato con punto y coma corresponden a `stype` e `intended_use` en JSON. Si se proporciona `--sources-file` o `--source`, ese registro reemplaza las fuentes de sesión o predeterminadas para la ejecución. Si no se proporciona ninguno, `generate` usa las fuentes de sesión cuando está presente `--session`; en caso contrario, utiliza las fuentes iniciales incorporadas.

Los comandos de gestión no son interactivos:

```powershell
python .\docs\legacy_scripts\skill_package_prompt_builder.py settings show
python .\docs\legacy_scripts\skill_package_prompt_builder.py settings set assist_mode off
python .\docs\legacy_scripts\skill_package_prompt_builder.py settings reset
python .\docs\legacy_scripts\skill_package_prompt_builder.py sessions list
python .\docs\legacy_scripts\skill_package_prompt_builder.py sessions show abc12345
python .\docs\legacy_scripts\skill_package_prompt_builder.py sources schema
python .\docs\legacy_scripts\skill_package_prompt_builder.py sources validate --sources-file .\work\sources.json
python .\docs\legacy_scripts\skill_package_prompt_builder.py sources list
python .\docs\legacy_scripts\skill_package_prompt_builder.py last --raw --no-clipboard
```

<a id="what-it-produces"></a>

## Qué produce

La salida es un único conjunto de instrucciones para un agente receptor de Codex o Claude. Le indica crear un paquete completo bajo `.agents/skills/{skill-slug}` y, cuando se solicita compatibilidad con Claude, mantener la copia correspondiente en `.claude/skills/{skill-slug}`.

Se indica al agente receptor que cree:

- `SKILL.md` con metadatos YAML y una `description` rica en condiciones de activación.
- Archivos de `references/` organizados por tema, en vez de un volcado por fuente.
- `references/INDEX.md` como mapa de entrada.
- `references/topics.json` como metadatos de temas legibles por máquina.
- `references/source-map.json` cuando la licencia de las fuentes permite sintetizar y atribuir.
- Una sección `Inspired by` en lugar de metadatos de correspondencia de fuentes cuando la licencia es restrictiva o desconocida.
- Un verificador de biblioteca estándar bajo el directorio asignado `work/<run-id>/skill_build/verify_{skill_slug}.py`; este marcador de nombre usa guiones bajos, mientras `{skill-slug}` en el directorio de la habilidad usa guiones.
- Un archivo de las instrucciones bajo el directorio local configurado para artefactos del usuario.
- Un registro de resultados bajo el directorio local configurado para artefactos del usuario.
- Un libro de construcción reanudable en el directorio `skill_build` asignado cuando las fuentes son grandes o requieren varios lotes.

Las instrucciones generadas exigen trabajar en pasadas: extraer un glosario de términos que deben conservarse, organizar temas, redactar la habilidad y sus referencias, crear el verificador, comprobar fidelidad e informar resultados.

También exigen usar la habilidad local `skill-drafting` como contrato de calidad. Eso agrega controles de colaboración por etapas, clasificación por categoría, ejemplos de activación, activadores negativos, una sección obligatoria `Gotchas`, una evaluación de resultados buenos y malos, un artefacto de observación, evaluación de archivos de memoria y revisión independiente de subagentes o una alternativa explícita si no están disponibles.

<a id="what-it-does-not-do"></a>

## Qué no hace

- No crea ni edita un paquete de habilidades.
- No llama a Claude, Codex, OpenAI, Anthropic ni a ninguna otra API de IA.
- No consulta URL ni descarga documentos fuente.
- No valida la veracidad de las fuentes registradas.
- No reemplaza la verificación final del agente receptor.

Como operador, debes dar respuestas suficientemente precisas para que el agente receptor construya el paquete correcto sin adivinar.

<a id="first-run-and-settings"></a>

## Primera ejecución y configuración

En la primera ejecución, el script crea un archivo de registro junto a él:

```text
skill_package_prompt_builder.log
```

El registro se divide en cinco zonas:

- Configuración: valores actuales, como asistencia, portapapeles, respaldos y carpetas de salida.
- Sesiones: contextos de trabajo con nombre.
- Borradores de sesión: últimas respuestas de cada sesión, guardadas mientras trabajas.
- Historial de ejecuciones: ejecuciones completadas.
- Registro de desarrollo: entradas compactas sobre decisiones y actividad de asistencia.

El texto de las instrucciones generadas no se almacena en ese registro. Cuando están habilitados, sus respaldos se guardan por separado bajo la carpeta de usuario configurada e ignorada por el control de versiones.

Al iniciar, usa:

- Enter o `1` para iniciar el generador.
- `r` para volver a imprimir las últimas instrucciones completadas de la sesión actual.
- `s` para revisar o cambiar la configuración.
- `:q` para salir correctamente.

La configuración incluye:

- `assist_mode`: si se ejecuta la asistencia opcional con LLM mediante copiar y pegar.
- `copy_to_clipboard`: si las instrucciones finales se copian automáticamente.
- `backup_mode`: `ask`, `always` o `never` para guardar respaldos Markdown.
- `backup_folder`: destino local predeterminado de respaldos.
- `prompt_archive_folder`: dónde debe guardar el agente receptor las instrucciones recibidas.
- `result_log_folder`: dónde debe guardar el agente receptor su registro de trabajo.

<a id="sessions-and-navigation"></a>

## Sesiones y navegación

El script admite sesiones con nombre para separar distintos trabajos de construcción de habilidades.

- Elige Continue para reanudar una sesión guardada.
- Elige New para iniciar una sesión con nombre y un nuevo hash raíz.
- Los borradores se guardan después de cada paso principal, incluidas las ediciones del registro de fuentes.
- Salir a mitad del proceso conserva un registro válido y permite reanudar con Continue desde las respuestas guardadas.

En la mayoría de las preguntas:

- Enter acepta el valor predeterminado mostrado.
- `:b` vuelve a la pregunta anterior cuando se admite retroceso.
- `:q` sale correctamente.
- `:m` inicia la entrada multilínea; termina con una línea que contenga solo `END`.

No pegues varias líneas sin procesar en una pregunta normal de una línea. Usa el modo multilínea para que el texto no se desborde hacia preguntas posteriores.

<a id="optional-llm-assist"></a>

## Asistencia opcional con LLM

La asistencia es opcional y funciona mediante copiar y pegar. No usa una clave de API.

Cuando está habilitada, el script imprime una solicitud de asistencia. Pégala en cualquier LLM, pega la respuesta de vuelta en el script y termina con una línea que contenga solo `<<END>>`.

El paquete opcional `json-repair` mejora la interpretación de respuestas JSON pegadas con errores; sin él, la asistencia continúa con el analizador de la biblioteca estándar y rechaza las respuestas que no puede interpretar.

La asistencia puede:

- Sugerir mejores respuestas para la entrevista.
- Evaluar un borrador antes de emitir las instrucciones finales.
- Aplicar sugerencias reconocidas de campos como valores predeterminados editables.
- Registrar decisiones compactas de asistencia en la zona de desarrollo.

Tú sigues siendo responsable de las respuestas finales. Trata la asistencia como consejo, no como autoridad.

<a id="source-registry"></a>

## Registro de fuentes

El registro de fuentes es la parte más importante de la ejecución. Registra cada fuente que el agente receptor deba estudiar.

Cada fuente tiene:

- Etiqueta: nombre corto legible para personas.
- Tipo (`type` en `--source`, `stype` en `--sources-file`): `official-docs`, `local-file`, `url`, `example`, `api`, `tutorial` o `note`.
- Ubicación: URL, ruta relativa al repositorio o ruta local.
- Prioridad: `high`, `medium` o `low`.
- Confianza: `official`, `verified`, `community` o `unverified`.
- Uso previsto: qué debe extraer el agente receptor.

Elige el tipo de fuente de forma deliberada:

- `official-docs` y `api` reciben el tratamiento de fidelidad más estricto. Nombres, opciones, firmas, etiquetas de interfaz, números y rutas deben conservarse sin cambios.
- `tutorial`, `example` y `note` admiten síntesis más libre, pero el agente receptor no debe inventar hechos.
- Las fuentes `local-file` deben existir, salvo que se agreguen deliberadamente para resolverlas después.
- El agente receptor descarga las fuentes `url`; este script no lo hace.

Para URL, puedes indicar una copia local descargada previamente. Si no se registra una copia, las instrucciones indican al agente descargar la URL y los enlaces pertinentes del mismo dominio al directorio asignado `work/<run-id>/skill_build/sources/`.

Para PDF locales, el script solicita una cantidad aproximada de páginas. Los PDF grandes o de tamaño desconocido activan instrucciones de ingesta con libro de seguimiento para trabajar por lotes. Las URL también activan ingesta reanudable, porque descargar y seguir enlaces puede requerir más de una pasada.

<a id="key-interview-decisions"></a>

## Decisiones clave de la entrevista

El script convierte tus respuestas en requisitos operativos. Las respuestas útiles son concretas, observables y limitadas a una habilidad.

<a id="skill-name-and-slug"></a>

### Nombre e identificador de la habilidad

Usa el nombre legible para las personas y el slug para carpetas y YAML. El slug debe estar en minúsculas con formato kebab-case: letras, dígitos y guiones simples.

Los buenos slugs son específicos: `github-actions-review`, `gimp-layer-workflows`, `billing-api-reference`.

<a id="purpose"></a>

### Propósito

Declara la única tarea que la habilidad debe apoyar. Evita combinar trabajos ajenos entre sí: las habilidades demasiado amplias se activan mal y desperdician contexto.

<a id="trigger-conditions"></a>

### Condiciones de activación

Redacta las condiciones para el enrutamiento del modelo. Incluye:

- Frases que realmente usan las personas.
- Herramientas, servicios, bibliotecas o tipos de archivos involucrados.
- Casos cercanos en los que la habilidad no debe activarse.

Las instrucciones impulsan al agente receptor a hacer `description` específica y rica en activadores para evitar que la habilidad se active menos de lo necesario.

<a id="skill-category"></a>

### Categoría de la habilidad

Elige la categoría principal antes de redactar. Los identificadores aceptados por `--skill-category` figuran en la sección de CLI; corresponden a referencia de bibliotecas/API, verificación de productos, obtención y análisis de datos, automatización de procesos y equipos, estructuras/plantillas de código, calidad/revisión de código, CI/CD y despliegue, guía operativa y operaciones de infraestructura.

<a id="example-tasks-and-negative-triggers"></a>

### Tareas de ejemplo y activadores negativos

Proporciona una tarea que active directamente la habilidad, una paráfrasis que omita su nombre y un ejemplo que no deba activarla. Se convierten en pruebas de activación y ayudan a evitar activaciones excesivas.

<a id="runtime-workflow"></a>

### Flujo de uso

Describe cómo debe usar el agente la habilidad terminada:

- Cargar `SKILL.md`.
- Usar la tabla de enrutamiento para elegir referencias.
- Leer solo las referencias necesarias para la tarea actual.
- Ejecutar scripts o comprobaciones cuando la corrección dependa de ellos.
- Informar la verificación con honestidad.

<a id="files-to-generate"></a>

### Archivos que se generarán

El conjunto predeterminado de archivos es deliberadamente específico:

- `SKILL.md`.
- `references/INDEX.md`.
- `references/topics.json`.
- Archivos de referencia por tema.
- Atribución o inspiración según la situación de licencia.
- Un script verificador contra la fuente de verdad.

Modifica el conjunto solo cuando la habilidad necesite recursos, scripts o referencias adicionales.

<a id="documentation-depth"></a>

### Profundidad de la documentación

Las instrucciones favorecen referencias procesadas en profundidad y organizadas por tarea:

- Un asunto coherente por archivo de referencia.
- Encabezados H2/H3.
- Un ejemplo por concepto.
- Prosa concisa.
- Sin volcados de fuentes sin procesar.
- Dividir temas grandes en lugar de engrosar un archivo.

<a id="verification-requirements"></a>

### Requisitos de verificación

Define qué debe cumplirse para considerar terminada la habilidad. Prefiere comprobaciones binarias:

- Cada referencia figura en `INDEX.md`.
- Cada referencia tiene una entrada en `topics.json`.
- Los enlaces cruzados se resuelven.
- Los términos del glosario de conservación aparecen sin cambios.
- El verificador se ejecuta correctamente.
- No quedan hechos inventados ni carencias sin resolver.

<a id="gotchas-quality-and-observation"></a>

### Errores frecuentes, calidad y observación

`--known-gotchas` captura fallas recurrentes que debe prevenir la habilidad. `--quality-rubric` define cómo rechazar resultados malos, además de reconocer los buenos. `--observation-method` permite al agente observar la salida mientras construye, mediante pruebas, registros, capturas, trazas, ejecuciones de muestra, ejemplos negativos preparados o fixtures. Con `category-default`, las instrucciones eligen el artefacto predeterminado de la categoría seleccionada.

<a id="privacy-constraints"></a>

### Restricciones de privacidad

Declara cómo manejar secretos, credenciales, tokens, datos personales, rutas internas, datos de clientes y ejemplos privados. La regla se aplica a cada archivo que cree el agente receptor.

<a id="out-of-scope"></a>

### Fuera del alcance

Establece un límite explícito. Los mejores paquetes resuelven bien una tarea. Lo que no sea necesario debe excluirse o pasar a otra habilidad.

<a id="risk-level"></a>

### Nivel de riesgo

El riesgo controla cuánta confirmación humana exigen las instrucciones:

- `low`: avanzar con la especificación acordada y puntos de control.
- `medium`: confirmar decisiones y supuestos clave antes de escribir archivos.
- `high`: confirmar cada decisión clave y proponer protecciones para acciones difíciles de revertir.

Elige un riesgo mayor si la habilidad puede afectar producción, secretos, operaciones destructivas, cumplimiento, facturación, despliegues o infraestructura crítica.

<a id="source-license-posture"></a>

### Situación de licencia de las fuentes

La situación de licencia determina cómo puede usar el agente el material fuente:

- `permissive-or-owned`: sintetizar y atribuir. El paquete puede incluir `references/source-map.json` y notas de licencia por archivo.
- `copyleft-or-restricted`: solo inspiración. El paquete debe usar prosa original y una sección `Inspired by` en lugar de metadatos de correspondencia de fuentes.
- `unknown`: se trata como restrictiva. Es la opción más segura si no tienes certeza.

Es una decisión sobre el modo de escritura, no una razón para omitir la habilidad. Las fuentes restringidas o desconocidas pueden informar un paquete útil; el agente debe expresar el contenido con estructura y redacción propias, conservando exactamente los identificadores fácticos.

<a id="build-intent"></a>

### Intención de construcción

Elige:

- `new` para crear un paquete nuevo.
- `update` para actualizar una habilidad existente. Este modo indica leer primero los archivos existentes y preservar el contenido ajeno al cambio.

<a id="parallelism"></a>

### Paralelismo

El paralelismo se ofrece solo para fuentes grandes. Las instrucciones mantienen al agente receptor como orquestador y evitan carreras de escritura:

- `none`: una construcción secuencial.
- `generic`: subagentes o trabajadores independientes del modelo.
- `haiku`: subagentes Claude Haiku para descarga y procesamiento masivos rápidos.
- `opus`: subagentes Claude Opus para razonamiento más profundo.

Los subagentes descargan o procesan lotes separados de fuentes y devuelven notas. El orquestador controla todas las escrituras de archivos finales, las actualizaciones del libro de seguimiento, la normalización y la verificación.

<a id="memory-and-subagent-policies"></a>

### Políticas de memoria y subagentes

`memory_file_policy` controla cómo se manejan `AGENTS.md` y `CLAUDE.md`. El valor predeterminado `assess-then-ask` exige inspección y propuestas de cambios, pero prohíbe modificar archivos de memoria sin aprobación explícita.

`subagent_review_policy` controla la revisión independiente más allá del procesamiento de fuentes grandes. El valor predeterminado `nontrivial` solicita subagentes para revisar arquitectura y calidad cuando el entorno los admite; en caso contrario, exige informar una autorrevisión separada como alternativa explícita.

<a id="skill-drafting-principles-encoded-by-the-script"></a>

## Principios de redacción de habilidades incorporados en el script

Las instrucciones generadas incorporan estas reglas de autoría.

<a id="skills-are-folder-based-context-packages"></a>

### Las habilidades son paquetes de contexto basados en carpetas

Una habilidad es una carpeta portátil que puede contener:

- `SKILL.md` para instrucciones y enrutamiento.
- `references/` para documentación detallada cargada bajo demanda.
- `scripts/` para operaciones deterministas.
- `assets/` para plantillas, ejemplos, fuentes tipográficas, medios o materiales reutilizables.

Usa carpetas opcionales solo si reducen trabajo repetido, mejoran la fiabilidad o mantienen el contexto voluminoso fuera de `SKILL.md`.

<a id="frontmatter-is-the-trigger-surface"></a>

### Los metadatos iniciales son la superficie de activación

El modelo siempre ve los metadatos iniciales. Mantén su contenido selectivo y útil:

- `name`: kebab-case, coincidente con la carpeta.
- `description`: qué hace la habilidad y cuándo usarla.
- Metadatos opcionales solo cuando reduzcan ambigüedad.

La descripción debe incluir frases de activación, tareas concretas, herramientas, tipos de archivos y activadores negativos cuando pueda haber superposición.

Los metadatos de `SKILL.md` creados o actualizados deben seguir siendo válidos para cargadores estrictos:

- Mantener la `description` resultante en 1024 caracteres o menos.
- Usar un escalar YAML plegado (`description: >-`) para descripciones con varias cláusulas, especialmente si contienen dos puntos, comillas, comas, rutas, nombres de API o límites de activación negativa.
- Verificar que los metadatos se analicen correctamente antes de afirmar que el paquete puede cargarse.

<a id="progressive-disclosure-is-the-default-architecture"></a>

### La divulgación progresiva es la arquitectura predeterminada

Ubica el enrutamiento en `SKILL.md`, el detalle en referencias y las comprobaciones deterministas en scripts.

Así el modelo evita cargar todos los detalles en cada tarea, pero puede descubrir conocimiento especializado cuando lo necesita.

<a id="gotchas-matter"></a>

### Los errores frecuentes importan

Las advertencias sobre errores frecuentes suelen aportar el contenido más valioso. Registra fallas reales:

- Errores comunes del modelo.
- Usos frágiles de comandos o API.
- Convenciones locales que el modelo no inferiría.
- Pasos de validación fáciles de omitir.
- Recuperación de fallas comunes.

<a id="do-not-railroad-the-agent"></a>

### No fuerces un recorrido innecesario

Escribe objetivos, restricciones y criterios de decisión. Exige un orden estricto solo cuando lo requieran la secuencia, la seguridad o la corrección.

<a id="setup-and-config-need-a-home"></a>

### La instalación y la configuración necesitan un lugar definido

Si una habilidad necesita identificadores de cuenta, convenciones, herramientas preferidas, rutas o preferencias, documenta dónde está esa configuración y qué preguntar si falta. Para memoria duradera, prefiere una ubicación estable de datos del plugin cuando la plataforma la ofrezca.

<a id="scripts-are-reliability-tools"></a>

### Los scripts son herramientas de fiabilidad

Usa scripts para transformaciones repetidas, validaciones, estructuras iniciales, análisis y comprobaciones frágiles. La prosa puede describir el juicio; el código debe ocuparse de la corrección determinista cuando sea posible.

<a id="mcp-skills-add-workflow-knowledge"></a>

### Las habilidades MCP agregan conocimiento del flujo de trabajo

MCP da acceso a herramientas. La habilidad debe aportar:

- Comprobaciones de instalación y conexión.
- Expectativas de autenticación y alcance.
- Nombres de herramientas e identificadores sensibles a mayúsculas.
- Orden de las llamadas.
- Datos transferidos entre servicios.
- Validación antes de cambiar de fase.
- Manejo de errores, reversión y escalamiento.

En flujos con varios MCP, separa las fases y centraliza el manejo de errores.

<a id="hooks-and-guardrails"></a>

### Hooks y protecciones

Cuando el entorno admita hooks, restricciones de herramientas o protecciones limitadas a la sesión, úsalos para imponer controles temporales. Algunos ejemplos útiles:

- Comprobaciones previas a operaciones riesgosas.
- Validación de esquemas y artefactos.
- Comprobaciones de estado de MCP.
- Fijación del alcance de escritura.
- Bloqueos de comandos destructivos.
- Condiciones claras de detención antes de acciones costosas.

<a id="testing-and-iteration"></a>

### Pruebas e iteración

Una habilidad terminada debe probarse con:

- Solicitudes de activación evidentes.
- Solicitudes de activación parafraseadas.
- Solicitudes cercanas que no deben activarla.
- Finalización del flujo de trabajo.
- Éxito de herramientas o MCP.
- Manejo de errores.
- Mejora respecto de realizar la tarea sin la habilidad.

Usa las fallas para revisar descripciones, advertencias, scripts, referencias y verificación.

<a id="distribution-composition-and-measurement"></a>

### Distribución, composición y medición

Elige la distribución según el público:

- Uso personal o equipo pequeño: carpeta de habilidad local al repositorio.
- Organización grande: plugin o catálogo.
- Uso público: repositorio con README para personas, instalación, ejemplos y capturas.
- API o sistema de agentes: paquete para el entorno y requisitos documentados.

Usa composición cuando una habilidad transfiera trabajo naturalmente a otra. Nombra las dependencias, describe el artefacto de transferencia y define qué hacer si la otra habilidad no está disponible.

Mide las habilidades por uso y calidad:

- Activación insuficiente.
- Activación excesiva.
- Correcciones del usuario.
- Llamadas fallidas a herramientas.
- Errores recurrentes.
- Popularidad y candidatos para promoción.

<a id="9-skill-categories-to-consider"></a>

## 9 categorías de habilidades para considerar

Usa estas categorías para decidir si el material fuente debe convertirse en una habilidad o varias:

1. Referencia de bibliotecas y API: uso exacto de bibliotecas, CLI, SDK, API internas y errores frecuentes.
2. Verificación de productos: evidencia repetible de que el comportamiento funciona.
3. Obtención y análisis de datos: consultas estándar, paneles, monitoreo e interpretación.
4. Automatización de procesos y equipos: flujos recurrentes y salidas de estado.
5. Estructuras y plantillas de código: código inicial local con restricciones en lenguaje natural.
6. Calidad y revisión de código: estándares organizativos y comprobaciones deterministas.
7. CI/CD y despliegue: procedimientos de publicación, despliegue, PR, cherry-pick y entornos.
8. Guías operativas: investigaciones a partir de síntomas e informes estructurados.
9. Operaciones de infraestructura: mantenimiento, limpieza, dependencias, costos y trabajo operativo protegido.

Si la idea abarca varias categorías, declara claramente la dominante o divide el trabajo en habilidades específicas.

<a id="generated-prompt-contract"></a>

## Contrato de las instrucciones generadas

Antes de escribir archivos no triviales, las instrucciones indican al agente presentar:

- Objetivo.
- Decisiones clave.
- Supuestos.
- Criterios de aceptación.
- Plan de verificación.

Durante la implementación, el agente debe:

- Inspeccionar las convenciones locales existentes.
- Crear un glosario de conservación antes de redactar referencias.
- Organizar las referencias por tema, no por fuente.
- Preservar exactamente nombres, comandos, opciones, rutas, firmas, etiquetas de interfaz, números, unidades y versiones.
- Señalar explícitamente las carencias de las fuentes en vez de inventar hechos.
- Mantener `SKILL.md` conciso y enlazar a las referencias.
- Usar herramientas nativas de edición para los archivos finales.
- Preguntar antes de sobrescribir o eliminar archivos existentes de la habilidad.
- Ejecutar el verificador y corregir fallas.
- Guardar las instrucciones exactas y el registro final en las carpetas de usuario configuradas.

Las instrucciones se verifican antes de emitirse. Si faltan cláusulas requeridas, el script rechaza la emisión e informa la falla.

<a id="operator-checklist"></a>

## Lista de comprobación del operador

Antes de ejecutar:

- Saber si es una habilidad nueva o una actualización.
- Reunir fuentes autorizadas.
- Elegir el agente destinatario: Codex, Claude o ambos.
- Definir la situación de licencia de todas las fuentes.
- Determinar si el riesgo es bajo, medio o alto.

Durante la entrevista:

- Mantener acotado el propósito.
- Redactar activadores para un enrutamiento preciso.
- Registrar cada fuente con etiqueta, tipo, ubicación, prioridad, confianza y uso previsto.
- Usar modo multilínea para respuestas largas.
- Hacer observables los requisitos de verificación.
- Incluir secretos y límites de privacidad en la respuesta correspondiente.

Antes de pegar las instrucciones generadas:

- Leer la pantalla de revisión.
- Confirmar cantidad y utilidad de las fuentes.
- Confirmar situación de licencia y nivel de riesgo.
- Confirmar archivos que se generarán y carpetas de salida.
- Confirmar la elección de paralelismo para fuentes grandes.
- Copiar el texto entre los marcadores de terminal si falló el portapapeles.

Después de que termine el agente receptor:

- Comprobar que existan el archivo de instrucciones y el registro de resultados.
- Ejecutar el verificador generado.
- Inspeccionar los metadatos de `SKILL.md` y la descripción de activación.
- Confirmar que las referencias estén organizadas por tema e indexadas.
- Confirmar que la atribución o inspiración concuerden con la licencia.
- Confirmar que se cubran advertencias, configuración, scripts, MCP, hooks, pruebas, distribución, composición y medición cuando correspondan.
- Probar activadores positivos, paráfrasis y activadores negativos en una sesión nueva.

<a id="practical-defaults"></a>

## Valores predeterminados prácticos

Para la mayoría de las construcciones:

- Usar riesgo `high` ante la duda; exige decisiones y protecciones explícitas.
- Usar licencia `unknown` ante la duda; exige redacción original.
- Mantener desactivado el paralelismo salvo que las fuentes sean grandes.
- Preferir una habilidad específica a una amplia.
- Agregar referencias solo cuando el modelo necesite más que `SKILL.md`.
- Agregar scripts cuando la corrección deba ser determinista.
- Tratar las instrucciones finales como una especificación que el agente receptor debe verificar antes de construir.
