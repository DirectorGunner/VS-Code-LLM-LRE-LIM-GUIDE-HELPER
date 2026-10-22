<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
> Traducción de consulta al español sudamericano. El documento original y las instrucciones vigentes conservan su autoridad; esta copia no constituye una fuente ejecutable de gobernanza.
>
> Fuente: [README.md](../../../README.md) · SHA-256: `243bf3eb2cbb3a5958e51dc37c57ac6f1b136720aca409da27cb3a46655c5881` · [Índice en español](INDEX.md)

<p align="center">
  <img src="../../images/README.png" alt="Agent Kaizen - sistemas y herramientas para mejorar el trabajo de agentes de programación con IA en VS Code" width="900">
</p>

<h1 align="center" id="agent-kaizen">Agent Kaizen</h1>

<p align="center">
  <a href="../../../LICENSE"><img src="https://img.shields.io/badge/License-AGPL--3.0-blue.svg" alt="Licencia: AGPL-3.0"></a>
  <a href="https://github.com/LevyBytes/agent-kaizen/actions/workflows/tests.yml"><img src="https://github.com/LevyBytes/agent-kaizen/actions/workflows/tests.yml/badge.svg" alt="Pruebas"></a>
  <a href="#setup"><img src="https://img.shields.io/badge/development%20target-Windows-informational.svg" alt="Plataforma de desarrollo: Windows"></a>
  <a href="https://github.com/LevyBytes/agent-kaizen"><img src="https://img.shields.io/badge/GitHub-LevyBytes%2Fagent--kaizen-181717?logo=github" alt="GitHub"></a>
</p>

---

<a id="project-description"></a>

# Descripción del proyecto

Agent Kaizen es un marco de ingeniería y un arnés de código abierto, pensado primero para uso local, para agentes de programación en VS Code y, con el tiempo, en otros hosts o quizá como aplicación independiente. Se construye alrededor de una idea: controlar con precisión lo que producen los agentes y mantener todos los datos de manera razonable, en lugar de un desorden de archivos JSONL. Repositorio: <https://github.com/LevyBytes/agent-kaizen>.

```mermaid
flowchart LR
    S(["Scope"]) --> A(["Adapt"]) --> V(["Verify"]) --> M(["Manage"]) --> I(["Improve"])
    I -. "continual self-improvement" .-> S
```

```text
SAVMI = Scope -> Adapt -> Verify -> Manage -> Improve
```

> [!NOTE]
> Este repositorio está en **desarrollo activo**, aunque pase un tiempo sin que aparezcan nuevos commits. Todavía necesita mucho trabajo. Quitaré esta nota cuando esté listo para usarse.

---

<a id="why"></a>

## Por qué

Tenía tres problemas concretos:

**Los controles no eran deterministas.** Lo que hace un agente cambia según la redacción, el contexto y el modelo. Quería buen código y comportamientos consistentes que se cumplieran siempre. Lamentablemente, hoy no funciona así.

**Los subagentes no respetaban el entorno aislado.** Los vi escribir fuera de las rutas a las que estaban limitados. Y cuantos más agentes ejecutaba a la vez, más complicado resultaba vigilar lo que hacían.

**No podía ver lo que los modelos habían hecho realmente.** Cuando algo salía mal, quería leer la secuencia que lo había provocado, no reconstruirla desde una ventana de chat cuyo contenido ya había quedado atrás.

Así que el proyecto partió de una premisa: si el trabajo no queda registrado a medida que ocurre, en una forma que pueda consultar, entonces no ocurrió de ninguna manera en la que pueda confiar después.

<a id="the-kaizen-difference"></a>

## La diferencia de Kaizen

La mayoría de los arneses ejecutan sus propias conversaciones; Kaizen conserva toda la organización que las rodea. Cada conversación, dirigida directamente contra un modelo de pesos abiertos o mediante el arnés propio de un proveedor cerrado, termina en una única capa de registros duradera y organizada. Sobre esa capa: desarrollo con una flota de máquinas, modelos LLM locales junto a los servicios de proveedores, vectorización de datos, archivos y código, grafos temporales y de conocimiento sobre el historial registrado, y mejoras continuas de la utilidad para el usuario. Las sesiones que Kaizen no dirigió se incorporan por observación a los mismos registros, para que Kaizen pueda tomar el control y dirigir la sesión mediante un arnés de terceros del mismo modo que una persona.

---

<a id="where-the-name-comes-from"></a>

## De dónde viene el nombre

Practiqué judo de 1989 a 1996. Algo que me quedó fue la idea de kaizen: la mejora personal continua e incremental.

Me propuse construir Kaizen como un arnés anti-slop para personas como yo, que no tienen formación formal como programadores o ingenieros. El objetivo es establecer controles y contrapesos deterministas sobre el código generado por inferencia y facilitar que más personas puedan crear software confiable y mantenible.

---

**SAVMI es:**

<a id="scope"></a>

### Scope — Definir el alcance

Escribe la especificación y trabaja este paso hasta agotarlo por completo con tus agentes principales y otras personas. Esto incluye establecer documentos que definan cómo tus agentes y colaboradores humanos deben desarrollar tus proyectos. Para este proyecto, consulta en la carpeta docs los documentos que definen Arquitectura, Diseño y Métodos. Estos documentos son la guía de todos tus proyectos.

<a id="adapt"></a>

### Adapt — Adaptar

> «Vacía tu mente. No tengas forma, como el agua. Si pones agua en una taza, se convierte en la taza. Si la pones en una botella, se convierte en la botella. Si la pones en una tetera, se convierte en la tetera. El agua puede fluir o puede golpear. Sé agua, amigo mío».
>
> *Bruce Lee*

Aquí no basta con ejecutar lo definido en SCOPE: ser flexible MIENTRAS ejecutas es fundamental para terminar el trabajo. Hay más de una forma «correcta» de hacer un trabajo dentro de límites definidos. Busca continuamente oportunidades de ejecutar mejor a partir del paso SCOPE anterior. De eso se trata ADAPT.

<a id="verify"></a>

### Verify — Verificar

Una mentalidad de confianza CERO. Controlar cada detalle del trabajo de otras personas no es buena práctica, pero los agentes de IA no son personas con emociones —todavía— y no puedes confiar en que hagan correctamente lo que se les pide, por una cantidad de razones sobre las que podrías pasar horas profundizando. Por eso, cada paso necesita verificación determinista cuando sea posible e intervención humana cuando sea práctico. VERIFY es un paso fundamental para evitar que el trabajo deficiente salga al mundo.

<a id="manage"></a>

### Manage — Gestionar

Esta es una parte importante que falta en muchos videos sobre «marcos de agentes». Nadie se molesta en profundizar realmente en cómo GESTIONAR los datos y los flujos de procesamiento. Imagina dirigir un negocio donde, cada segundo, te dejan sobre el escritorio varias páginas de texto denso con información importante que necesitas seguir. Y cada segundo que pasa se acumula más rápido de lo que puedes entender una página, mucho menos archivarla o recuperar después lo que necesitas. No sé tú, pero a mí me gustan el orden y la limpieza incluso cuando reina el caos absoluto. Ahí es donde una buena GESTIÓN salva el día. En lugar de un montón de archivos JSONL condensados y desordenados —lo que usan hoy OpenAI y Anthropic— para registrar lo que ocurre, quería todo administrado por una base de datos y recuperable por el usuario; sobre todo, legible y recuperable por HUMANOS. Las búsquedas normales por palabras clave no alcanzan para recuperar información relevante cuando crece el almacenamiento, así que tomé una idea de la expresión de moda RAG y la apliqué a la base de datos para encontrar estructuras similares sin depender de palabras clave. Por ejemplo, embeddings vectoriales y reordenamiento de resultados. ¿Varias máquinas trabajando en el mismo proyecto? Gestión de flota: resuelto. Todavía no llega a la funcionalidad de Kubernetes, pero el cielo es el límite si el proyecto gusta lo suficiente como para recibir contribuciones. Esa es la capa de GESTIÓN, y es absolutamente fundamental, como las demás.

<a id="improve"></a>

### Improve — Mejorar

Aquí está Kaizen: la mejora continua. Así como la capa ADAPT exige flexibilidad, también la exige esta capa cíclica IMPROVE. Después de cada sprint o pasada de código, haz una retrospectiva, observa qué podría haberse hecho mejor y, si el tiempo lo permite, realiza un análisis FODA de la ejecución completada. Empecé con la idea de un registro LEARNING: un problema observado en el desempeño de un modelo de IA, que solo se promovería a LEARNED después de validarlo mediante investigación suficiente y trazable y de agregar la prueba al registro; finalmente pasaría a GOTCHA, preferiblemente con intervención humana en esa última etapa, porque la categoría del problema puede dar forma al entorno y al código para resolverlo. Un GOTCHA puede nombrar el plan que contiene su solución; las herramientas lo permiten, pero no lo exigen. Sin embargo, eso por sí solo no alcanza y es un parche para el problema real: la falta de controles deterministas para los agentes. IMPROVE es más que mejorar resultados: es toda una capa de retrospectiva del marco para encontrar formas de mejorar y volver a empezar con esas ideas, probarlas y demostrar si son útiles o no.

---

<a id="what-is-in-this-agent-kaizen"></a>

## ¿Qué incluye Agent Kaizen?

- Una CLI amplia con múltiples operaciones (`kaizen.py`) sobre un plano de control local con `sqlite3` de la biblioteca estándar en modo WAL: tareas, planes, investigaciones de bloqueos, evidencia de cada dominio, ingesta, trazas, informes y políticas privadas, compartidos por todos los hosts de agentes que la utilicen.
- Una capa de consulta para la continuidad de las sesiones: estado del arnés, contexto de políticas, linaje de lecciones, consultas de verificación y tendencias de puntuación. Esto es lo que lee un agente al inicio de una sesión, en lugar de pedirle que recuerde.
- Fragmentos vectoriales opcionales respaldados por Turso para búsqueda semántica.
- El desarrollo y las pruebas se enfocan actualmente en Windows; core y platform se ejecutan automáticamente en la CI remota activada por el propietario después de un push, mientras que slow sigue siendo manual. Linux y la extensión de VS Code continúan en desarrollo y solo se ejecutan cuando se seleccionan explícitamente.
- Backends opcionales, todos desactivados por defecto: llama.cpp, Ollama, ComfyUI, vLLM y sentence-transformers.
- Local y privado por diseño. Puede adaptarse al alojamiento en servidores en todo el marco SAVMI.

<p align="center"><strong>Plataforma de desarrollo actual: Windows.</strong></p>

---

<a id="where-it-stands"></a>

## Estado actual

Mi habilidad es resolver problemas, no soy un desarrollador de software disciplinado. Creo que la arquitectura, los contratos y los métodos funcionan; la implementación inicial se construyó con mucha ayuda de agentes bajo esos contratos, que es justamente parte del propósito del proyecto. Es una base de código grande para una sola persona y hay áreas que merecen una mirada más experimentada que la mía, en particular las rutas de concurrencia y recuperación.

Las contribuciones, las revisiones y las críticas son bienvenidas, especialmente de personas que hayan operado flotas de agentes y sepan dónde fallan estas cosas. Consulta el documento de contribuciones, que define los estándares aceptables para las PR. Puedes adoptar ese archivo si nunca has creado un documento de contribuciones en GitHub. Después de estar en la plataforma desde 2013, este proyecto fue la primera vez que usé uno. Es bueno tener estándares.

---

<a id="contents"></a>

## Contenido

- [Descripción del proyecto](#project-description)
  - [Por qué](#why)
  - [La diferencia de Kaizen](#the-kaizen-difference)
  - [De dónde viene el nombre](#where-the-name-comes-from)
    - [Scope: definir el alcance](#scope)
    - [Adapt: adaptar](#adapt)
    - [Verify: verificar](#verify)
    - [Manage: gestionar](#manage)
    - [Improve: mejorar](#improve)
  - [¿Qué incluye Agent Kaizen?](#what-is-in-this-agent-kaizen)
  - [Estado actual](#where-it-stands)
  - [Contenido](#contents)
  - [Ruta de lectura](#reading-path)
  - [El sistema Kaizen](#the-kaizen-system)
  - [Cómo se relaciona el repositorio con el sistema](#how-the-repo-maps-to-the-system)
  - [Qué ofrece este repositorio](#what-this-repo-provides)
    - [Dentro del motor](#inside-the-engine)
    - [Qué representa cada bloque de operaciones de registros](#what-each-record-operation-box-is)
    - [Qué omite intencionalmente este diagrama](#what-this-diagram-deliberately-omits)
  - [Demonio del arnés y controlador de VS Code](#harness-daemon-and-vs-code-controller)
  - [¿Por qué no usar solo la memoria integrada del agente?](#why-not-just-built-in-agent-memory)
  - [Por qué AGPL](#why-agpl)
  - [Requisitos](#requirements)
  - [Instalación](#setup)
    - [Inicio rápido](#quickstart)
    - [Instalación manual, en cualquier sistema operativo](#manual-setup-any-os)
    - [PowerShell](#powershell)
    - [Shell POSIX](#posix-shell)
    - [Opcional: formato de Markdown](#optional-markdown-formatting)
  - [Pruebas](#testing)
  - [Flujo de trabajo diario](#daily-workflow)
  - [Tus primeros diez minutos](#your-first-ten-minutes)
  - [Índice completo de comandos](#complete-command-index)
  - [Base de datos y backend locales](#local-database-and-backend)
  - [Adoptar Agent Kaizen en un proyecto](#adopting-agent-kaizen-in-a-project)
    - [Usar directamente este arnés](#use-this-harness-directly)
    - [Usar Kaizen en otro proyecto](#use-kaizen-on-another-project)
  - [Almacén de habilidades](#skills-store)
  - [Agentgateway](#agentgateway)
  - [Backends opcionales](#optional-backends)
  - [Preguntas frecuentes](#faq)
  - [Seguridad del repositorio público](#public-repository-safety)
  - [Contribuir](#contributing)
  - [Licencia](#license)

<a id="reading-path"></a>

## Ruta de lectura

- Si la idea es nueva para ti: lee esta introducción y luego [`KAIZEN_SYSTEM.md`](KAIZEN_SYSTEM.md).
- Para instalarlo: descarga y ejecuta el paquete completo del instalador para tu plataforma desde la carpeta `setup/` del repositorio; consulta **Instalación** más abajo.
- Para usar este repositorio con un agente: sigue las [instrucciones de instalación](setup/SETUP.md) y luego recupera contexto acotado mediante `manage harness status`. Los archivos locales `AGENTS.md` y `CLAUDE.md` pueden generarse o adaptarse al trabajo en curso; Git los ignora. Cada documento definitorio indica la condición que requiere cargarlo.
- Para adaptar el sistema en otro lugar: comienza por **Adoptar Agent Kaizen en un proyecto**.

<a id="the-kaizen-system"></a>

## El sistema Kaizen

Una regla mnemotécnica fácil de recordar, porque toda idea buena o mala tiene una:

```text
SAVMI = Scope -> Adapt -> Verify -> Manage -> Improve
```

| Capa | Función | Resultados habituales |
| ------- | -------------------------------- | ------------------------------------------------ |
| Scope | Comprender la intención y la evidencia | Especificación iterativa, supuestos, criterios de aceptación |
| Adapt | Cambiar el sistema dentro de límites | Contratos de ejecución, parches, scripts |
| Verify | Decidir si el trabajo puede continuar | Resultado de aprobación o rechazo, pruebas, hallazgos |
| Manage | Preservar y gobernar los datos del trabajo | Registros de base de datos, hashes, informes, contexto de políticas |
| Improve | Decidir qué mejorar a continuación | Retrospectiva, prioridades del próximo ciclo |

El documento conceptual principal es [`KAIZEN_SYSTEM.md`](KAIZEN_SYSTEM.md). Este README explica el repositorio que lo implementa.

<a id="how-the-repo-maps-to-the-system"></a>

## Cómo se relaciona el repositorio con el sistema

| Componente | Función |
| ---------------------------------- | --------------------------------------------------------- |
| `KAIZEN_SYSTEM.md` | Método dirigido a las personas; solo `KS-0` a `KS-5` se sirven a los modelos |
| `kaizen.py` | Vía de escritura determinista para registros administrados |
| `db/` | Plano de datos local: base de datos y respaldos |
| `evals/` | Plantillas de comandos y datos portátiles de evidencia y aprendizaje |
| `AGENTS.md`, `CLAUDE.md`           | Instrucciones locales del host, ignoradas por Git y adaptadas al trabajo en curso |
| `docs/BOOTSTRAP.md` | Plantilla de ambos archivos mediante `manage bootstrap sync` |
| `setup/` | Scripts de instalación e inicialización y el manual para agentes `SETUP.md` |
| `.agents/skills`, `.claude/skills` | Enlaces de directorio a paquetes externos de habilidades |
| `kaizen_components/` | Paquete del motor compartido detrás de `kaizen.py` |
| `tests/` | Fuentes de pruebas, verificación y aceptación |
| `kaizen_components/orchestration/` | Supervisor, instantáneas de políticas, adaptadores y reproducción de eventos |
| `vscode_ext/` | Controlador de barra lateral y ventana emergente de VS Code sobre el demonio local |

La separación importante es sencilla:

```text
Kaizen System = the method.
Kaizen harness = this repo's local implementation.
Kaizen DB = the durable record store for managed work data.
Markdown = public docs, command stubs, generated views, or exported reports.
```

```mermaid
flowchart LR
    CC["Claude Code"] --> CLI["kaizen.py"]
    CX["Codex"] --> CLI
    CLI --> ENG["kaizen_components/ engine"]
    ENG --> DB[("db/kaizen.db")]
    DB -->|"read-back: harness status, rules, learned trace, evidence search"| NEXT["next session"]
```

Todos los hosts de agentes escriben mediante una sola CLI en una sola base de datos; la siguiente sesión, sea cual sea el agente que la ejecute, comienza a partir de registros, no de recuerdos.

<a id="what-this-repo-provides"></a>

## Qué ofrece este repositorio

- Documentos de sistema que se pueden compartir para flujos de programación con agentes.
- Un plano de datos local respaldado por una base de datos de archivo directo con `sqlite3` de la biblioteca estándar, junto a fragmentos vectoriales de Turso. SQL hace Brrrrrrrr.
- Un único punto de entrada de CLI, `kaizen.py`, para escrituras estructuradas e informes.
- Familias de comandos para tareas, planes, libros de registro, investigaciones de bloqueos, comprobantes de dominio, bloqueos de fuentes, artefactos, IRL Review, antipatrones, registros de aprendizaje, ingesta de evidencia, trazas de actividad y el laboratorio de mejora.
- Directorios `evals/` de proyectos y habilidades para plantillas de comandos y datos portátiles de prueba.
- Orientaciones de estructura de proyectos de VS Code para Codex, Claude Code y agentes de programación similares.
- Scripts deterministas que sacan la mecánica repetitiva de la ventana de contexto del modelo.
- Una conversación de supervisor de múltiples turnos con reproducción duradera de eventos, perfiles de permisos inmutables y exactamente una finalización exitosa tras un cierre explícito.
- Una base de desarrollo de controlador de VS Code incluida en el repositorio, sin dependencias de ejecución, con conversaciones en pestañas normales del editor, reproducción duradera del demonio, herramientas gobernadas, Salida de auditoría y vistas de flujos de trabajo condicionadas a sus capacidades; todavía no está lista para una versión de uso público.

<a id="inside-the-engine"></a>

### Dentro del motor

**Qué muestra.** Cómo un comando introducido en `kaizen.py` llega a un registro y cómo las cuatro clases de procesos de larga duración definidas por el contrato de arquitectura —el motor bajo demanda, el plano de flota, el embudo vectorial por corpus y los backends de modelos— se conectan a ese mismo árbol. Léelo de arriba hacia abajo: límite, entrada, despacho, familias de comandos y plano de datos.

```mermaid
flowchart TD
  subgraph EDGE["Boundary - same four nodes as diagram 2"]
    B_CLI["CLI read path - python kaizen.py family area verb --output_json"]
    B_LOOP["Loopback JSON-Lines control channel"]
    B_SPAWN["Process spawn - kaizen.py daemon run"]
    B_STDIN["Stdin bridge - kaizen.py profile-store"]
  end

  subgraph ENTRY["Entry and dispatch"]
    MAIN["savmi/entrypoint.py main - argv intercept"]
    SAVMI["savmi/ - shared contract, parser, help, runner; scope/, adapt/, verify/, manage/, improve/ - family services"]
    DCLI["orchestration/daemon_cli.py - run, status, control verbs"]
    PSTORE["composer_profile_store.py, composer_profile_persistence/"]
    CSNAP["capability_snapshot_bridge.py - stdin read of the persisted capability snapshot"]
  end

  subgraph OPS["Record operations - one box per record plane"]
    RWORK["Work and lesson records - scope/adapt tasks, gotchas, learning"]
    RQUAL["Evidence, policy, reports - improve blocker_eval, manage evidence/policy/document"]
    RRUN["Run and session ledger"]
    REVID["Evidence plane and improvement lab - manage intake, improve lab"]
    RSKILL["Skill context - manage skills"]
    RGEN["Generative runs"]
    RAUDIT["Code audit - verify audit"]
    RVECTOR["Code vectors - manage vector"]
    RMODEL["Model plane - manage model"]
    RDB["Database lifecycle and recovery - manage database"]
  end

  subgraph ENGINE["orchestration/ - the on-demand engine"]
    SUP["supervisor_core.py, supervision/ - boot, control routing, children"]
    LOOPSRV["loopback.py, loopback_transport/ - server and client"]
    ADAPT["adapters/ - claude_cli, codex, local_llm"]
    TGATE["tool_gateway.py, tool_gateway_operations/ - policy and approval chokepoint"]
    IOPROTO["model_io_protocol.py, provider_io_protocol.py - in-memory model-I/O chunks and capture envelopes"]
    WFLOW["workflow_service.py, workflow_contract.py, workflow_history.py"]
  end

  subgraph FLEETP["fleet/ - fleet and multi-machine plane"]
    FREC["records.py, store.py, reducers.py - manage fleet"]
    FHTTP["control_http.py - tailnet control service"]
    FLEASE["coordination_leases/, coordination_store/"]
  end

  BACK["backends/ - ollama, openai_compat, transformers, sentence_transformers, cross_encoder, gliner_pii"]

  subgraph DATA["Data plane"]
    DBM["db.py, db_schema modules, database_lifecycle/, db_recovery/"]
    KDB[("db/kaizen.db - control database")]
    FDB[("db/fleet.db")]
    VREG["vector_registry.py - corpus catalog rows"]
    VSTORE["vector_store.py - the sole client seam to vector data"]
    VFUN["vector_funnel.py - one funnel process per corpus"]
    VSHARD[("db/vectors/ - per-corpus shard")]
  end

  FOUND["Foundations - paths, denials, hashing, redaction, schemas/, output, db_retry"]

  B_CLI --> MAIN
  B_STDIN --> MAIN
  B_SPAWN --> DCLI
  B_LOOP --> LOOPSRV

  MAIN -->|"daemon"| DCLI
  MAIN -->|"profile-store"| PSTORE
  MAIN -->|"capability-snapshot"| CSNAP
  MAIN --> SAVMI
  DCLI --> SUP
  DCLI -->|"status, steer, approve"| LOOPSRV

  SAVMI --> RWORK
  SAVMI --> RQUAL
  SAVMI --> RRUN
  SAVMI --> REVID
  SAVMI --> RSKILL
  SAVMI --> RGEN
  SAVMI --> RAUDIT
  SAVMI --> RVECTOR
  SAVMI --> RMODEL
  SAVMI --> RDB
  SAVMI --> FREC

  LOOPSRV --> SUP
  SUP --> ADAPT
  SUP --> IOPROTO
  SUP --> WFLOW
  SUP --> FREC
  ADAPT --> TGATE
  ADAPT --> BACK
  ADAPT --> IOPROTO

  FHTTP --> FREC
  FLEASE --> FREC
  FREC --> FDB

  RWORK --> DBM
  RQUAL --> DBM
  RRUN --> DBM
  CSNAP --> DBM
  REVID --> DBM
  RSKILL --> DBM
  RGEN --> DBM
  RAUDIT --> DBM
  RMODEL --> DBM
  RDB --> DBM
  RVECTOR --> DBM
  VREG --> DBM
  DBM --> KDB

  REVID --> BACK
  RMODEL --> BACK

  RVECTOR --> VSTORE
  VSTORE --> VREG
  VSTORE --> VFUN
  VFUN --> VSHARD
  VSTORE -.->|"reuses transport"| LOOPSRV
  VFUN -.->|"reuses transport"| LOOPSRV

  SAVMI -.-> FOUND
  SUP -.-> FOUND
  DBM -.-> FOUND
```

<a id="what-each-record-operation-box-is"></a>

### Qué representa cada bloque de operaciones de registros

| Bloque | Módulos |
| --- | --- |
| Registros de trabajo y lecciones | `plan_aggregate_records.py`, `plan_owned_task_records.py`, `task_records.py`; flujos de CLI en `scope/`, `adapt/`, `verify/` y `manage/` |
| Calidad, políticas e informes | `blocker_evaluations.py`, `verification_receipts.py`, `artifact_records.py`, `policy_records.py`, `verify/contract_lint.py`, `manage/reports.py` |
| Libro de registro de ejecuciones y sesiones | `session_record_store/`, `session_turn_records.py`, `session_message_records.py`, `session_conversation_support.py`, `model_execution_records.py` |
| Lectura de capacidades sin procesos | `orchestration/session_reads.py` + `orchestration/session_read_model/` |
| Plano de evidencia y laboratorio de mejora | `manage/content_store_records.py`, `intake_records.py`, `improve/lab.py`, `dedup.py` |
| Contexto de habilidades | `skill_context.py` + `skill_context_management/` |
| Ejecuciones generativas | `comfyui.py`, `comfy_runtime.py`, `comfy_mcp.py`, `comfyui_workflows/` |
| Auditoría de código | Fachada `verify/code_line_audit.py` sobre `verify/code_audit/` y los módulos `verify/code_line_audit_*` |
| Vectores de código | `code_vectors/` |
| Plano de modelos | `model_ops.py`, `model_monitor.py`, `verify/pii_scan.py`, `backend_registry.py`, `model_catalog.py` |
| Ciclo de vida y recuperación de la base de datos | `db.py`, `database_lifecycle/`, `db_recovery/` |

<a id="what-this-diagram-deliberately-omits"></a>

### Qué omite intencionalmente este diagrama

Omite la mayoría de los 673 módulos Python bajo `kaizen_components/`. Solo `orchestration/` contiene 181 y aparece como seis bloques; `fleet/` contiene 26 y aparece como tres.

Omite el patrón **fachada / soporte / paquete de fragmentos** usado en todo el repositorio, porque mostrarlo una vez por componente triplicaría la cantidad de nodos sin cambiar la estructura. El patrón es el siguiente: `X.py` es la fachada pública, `X_support.py` contiene las primitivas compartidas y `X_store/`, `X_management/` o `X_operations/` contiene fragmentos acotados de implementación que la fachada vuelve a exportar. Se puede ver en `skill_context.py:37`, `composer_profile_store.py:62`, `db.py:41`, `loopback.py:43` y `tool_gateway.py:5-8`.

Omite las conexiones fundamentales. `paths`, `denials`, `hashing`, `redaction`, `schemas/`, `output` y `db_retry` son importados por casi todos los bloques; tres conexiones punteadas representan lo que en realidad son más de cien.

Omite el flujo de control dentro de un turno —el flujo de eventos del adaptador, la frecuencia de las instantáneas del reductor y el comportamiento de reintentos y concesiones—, así como todos los módulos de pruebas, `setup/` y `evals/`.

Omite la *duración* de los procesos. Un bloque es un componente, no un proceso. Solo cuatro bloques llegan a convertirse en procesos propios del sistema operativo: el motor supervisor, el demonio de flota detrás de `control_http.py`, un `vector_funnel.py` por corpus y una invocación de CLI `kaizen.py` de corta duración.

<a id="harness-daemon-and-vs-code-controller"></a>

## Demonio del arnés y controlador de VS Code

La base de desarrollo del controlador está en [`vscode_ext/`](../../../vscode_ext). Sigue en desarrollo activo, no está lista para una versión de uso público y se ejecuta en GitHub Actions únicamente mediante una selección manual explícita de desarrollo. Cada conversación en una pestaña del editor tiene su propio controlador, mientras que el demonio sigue siendo la autoridad de la transcripción y del estado de las políticas. Cerrar un renderizador no detiene su ejecución en el demonio; al abrirlo de nuevo, recibe una instantánea completa reconstruida a partir de eventos duraderos. La barra lateral sigue siendo el navegador de aprobaciones, sesiones y línea temporal, y flota y motores, en lugar de una segunda interfaz de chat.

Las cargas exactas de entrada, salida, devolución de llamada, control y revisión del usuario del modelo se almacenan sin cifrar como BLOB de texto sin formato en la base de datos local de Kaizen antes del siguiente límite controlado por Kaizen. Esas filas pueden contener mensajes de entrada, respuestas, solicitudes a herramientas y resultados de herramientas, así que mantén privado `db/kaizen.db` y protégelo como datos de sesión que contienen código fuente. El almacén de entrada/salida del modelo no conserva credenciales de proveedores, no analiza sus archivos de autenticación ni sustituye los bytes enviados a un proveedor por bytes con información ocultada.

El ciclo de vida de la conversación es intencionalmente más largo que un turno del modelo:

```text
open -> running -> idle -> running -> ... -> explicit close -> terminal
```

Una sesión y una ejecución permanecen abiertas entre turnos. Los mensajes completos del usuario y los mensajes finales del asistente, con la información sensible ocultada, se escriben como eventos `chat_message/point`. Una finalización exitosa solo la escribe `session/close`; la terminación forzada, los errores fatales, el apagado y la recuperación de ejecuciones huérfanas escriben una finalización no exitosa. La interfaz solo persiste `session_id`, `agent_run_id` y `profile_hash`, nunca texto de transcripciones, claves de API, secretos de aprobación ni la confirmación del modo Full.

La interfaz de CLI equivalente se puede automatizar con scripts:

```text
python kaizen.py daemon session capabilities --output_json
python kaizen.py daemon session start --engine local_llm --prompt "First turn" --permission-mode plan --output_json
python kaizen.py daemon session turn --run <agent_run_id> --prompt "Second turn" --output_json
python kaizen.py daemon session close --run <agent_run_id> --output_json
```

Los selectores de motor provienen de `session/capabilities`; `claude_cli` se normaliza al identificador público `claude`. Un motor permanece visible pero no controlable cuando la versión instalada del proveedor no puede imponer el límite de permisos solicitado. No hay degradación silenciosa: los perfiles no compatibles devuelven denegaciones estructuradas. Claude se ejecuta mediante la línea de comandos o la extensión instalada de Claude Code, con el inicio de sesión de su propia suscripción. La interfaz nunca acepta texto de credenciales, Kaizen nunca lee archivos de credenciales del proveedor y no existe una alternativa mediante clave de API de Claude.

Claude requiere un alias explícito de modelo del catálogo anunciado por Claude Code instalado, y el transporte de Claude rechaza la selección de esfuerzo de razonamiento. Un modelo retirado falla antes de llamar al proveedor y conserva la envoltura completa del editor de mensajes.

La extensión instalada usa sus pestañas normales del editor e inicia el demonio únicamente mediante una terminal visible que el usuario puede detener. El texto exacto `/workflows` abre una vista de flujos de trabajo en la misma pestaña sin enviar ese texto del editor a Claude; la prosa normal que contiene ese token sigue siendo chat normal. El inicio, estado, detención, pausa, reanudación, reinicio, guardado, nueva ejecución, edición de scripts, descubrimiento externo y análisis de transcripciones privadas de los flujos de trabajo tienen cada uno un resultado de capacidad independiente. Una ruta solo aparece como autoritativa después de superar su prueba acotada exacta; las rutas no compatibles o no demostradas permanecen visibles con su motivo, y el descubrimiento externo sigue siendo observación de solo lectura, no estado propiedad de Kaizen.

Ningún motor restante expone el límite de flujos de trabajo, por lo que iniciar, consultar estado, Detener, Reiniciar, Pausar, Reanudar, Volver a ejecutar, guardar, editar, realizar descubrimiento externo y analizar transcripciones privadas informan cada uno que no están disponibles y explican el motivo. Permanecen visiblemente no disponibles y nunca se vuelven a etiquetar ni se sintetizan.

El controlador es un sistema de mediación en la capa de aplicación. Los entornos aislados de los proveedores y los canales de aprobación compatibles son la base del cumplimiento. El aislamiento real de sistema operativo, usuario o contenedor, los programas nativos hostiles, los escapes mediante rutas calculadas y la contención a nivel del kernel pertenecen a una capa de aislamiento posterior.

Las operaciones propuestas de modificación, eliminación y cambio de nombre sobre destinos existentes usan la vía acotada y verificada de recuperación ante fallos en Windows. Una plataforma sin primitivas equivalentes demostradas deniega esas operaciones antes de modificar nada; los artefactos de recuperación retenidos permiten una reconciliación exacta tras el reinicio, no transacciones del sistema de archivos, reversión ni contención general del sistema operativo.

<a id="why-not-just-built-in-agent-memory"></a>

## ¿Por qué no usar solo la memoria integrada del agente?

Porque la memoria y la evidencia resuelven problemas distintos. La memoria integrada del agente —notas generadas automáticamente, observaciones y archivos de memoria por proyecto— sirve para trasladar preferencias y contexto entre sesiones, y Agent Kaizen no compite con ella. Lo que no conserva es algo que puedas auditar: si se verificó una afirmación, con qué comando y con qué resultado; qué predijo el agente antes del trabajo frente a lo que ocurrió; y cuáles de las «lecciones» registradas se validaron antes de tratarse como hechos.

Agent Kaizen conserva todo eso como registros estructurados en una única base de datos local:

- Las investigaciones de bloqueos (`improve blocker_eval`) preservan observaciones, hallazgos, limitaciones y hashes exactos del objeto investigado y de la evidencia. Resolver un fallo terminal vincula por separado una investigación a la ocurrencia actual del bloqueo. Los comprobantes de dominio pertenecen a delegación, conformidad de fuentes o investigación; `manage evidence` recupera la evidencia retenida.
- Una ruta con controles de promoción para lecciones sobre problemas de desempeño de modelos de IA: un problema entra como LEARNING (`adapt learning create`) con evidencia de escritura única; la investigación suficiente lo promueve a LEARNED (`verify learned create`) con pruebas agregadas al registro; y se crea o revisa un GOTCHA, preferiblemente solo con permiso explícito del propietario del proyecto, mediante `manage gotcha create` y `manage gotcha revise`. El linaje se consulta con `verify learned trace`. Los problemas del código siguen otra ruta: `adapt blocker` registra lo que impide el trabajo en el código y nunca entra en el flujo de lecciones.
- Registros IRL Review que vinculan predicciones con resultados observados (`improve irl`, en desarrollo), para que la calibración sea medible y no anecdótica.
- Borradores individuales de reglas y definiciones con revisiones exactas en la base de datos. Las instrucciones de máquina aprobadas residen en `user/files/machine_rules/`, ignorado por git, y se cargan únicamente para sesiones de modelos locales dirigidas por Kaizen.
- Una sola base de datos y una sola CLI para todos los hosts de agentes que uses: los registros escritos en una sesión de Claude Code se consultan desde una sesión de Codex, y viceversa.

| | Memoria integrada del agente | Archivos de reglas e instrucciones | Agent Kaizen |
| --- | --- | --- | --- |
| Qué conserva | Preferencias, notas de contexto | Orientaciones permanentes | Registros de trabajo estructurados |
| Verificado o afirmado | Afirmado por el agente | Afirmado por el autor | Conclusiones de verificación con evidencia |
| Consultable después | Rara vez | No: texto estático | Consultas e informes respaldados por SQL |
| Entre hosts de agentes | Compartimentos separados por producto | Copias por archivo | Una base de datos, una CLI, todos los hosts |
| Lecciones | Anotadas automáticamente, sin validar | Seleccionadas manualmente | Promoción con controles y linaje completo |

La memoria integrada puede consumir bien estos registros: el estado del arnés (`manage harness status`) es una pequeña carga JSON diseñada para que cualquier agente la lea al iniciar una sesión. Los registros necesitan una vía de escritura determinista, validación de esquema y controles de ocultación de datos sensibles; eso es lo que proporciona este arnés.

<a id="why-agpl"></a>

## Por qué AGPL

Este proyecto usa AGPL-3.0 deliberadamente. La licencia existe para ayudar a personas y equipos pequeños, no a grandes corporaciones que toman trabajo de código abierto, lo encierran detrás de un servicio y no devuelven nada. Eso va contra el espíritu del código abierto, y la AGPL es la licencia que lo expresa con fuerza. Si mejoras este arnés y lo ofreces a otras personas, esas mejoras siguen abiertas para todos.

Qué significa para ti en la práctica:

- Usar Agent Kaizen para gestionar tus proyectos **no** convierte tus proyectos en AGPL. La licencia cubre el código de este arnés, no tu código ni tus registros. Tu base de datos es tuya.
- Clonarlo, adaptarlo y enlazar el motor a repositorios privados está permitido.
- La obligación de compartir las mejoras se activa únicamente si distribuyes un arnés modificado o lo ejecutas como servicio para otros.

Este es un resumen en lenguaje sencillo, no asesoramiento legal. Consulta [`LICENSE`](../../../LICENSE) para conocer los términos aplicables.

<a id="requirements"></a>

## Requisitos

- Windows 10+ con PowerShell 5.1+ es la plataforma de desarrollo actual. La vía de instalación POSIX sigue disponible para evaluar el desarrollo en Linux y macOS.
- Python 3.12 o posterior con soporte de `venv`; los instaladores pueden instalarlo por ti. 3.12 es la versión base probada en CI; los instaladores requieren al menos 3.12.
- git 2.20+.
- ~2 GB de RAM libre para el arnés básico; una GPU con **12 GB de VRAM** para los backends opcionales actuales de PyTorch/Ollama, o **16 GB de VRAM** para el perfil de vectores de código Qwen3 sin cuantizar que prioriza la calidad.

<a id="setup"></a>

## Instalación

<a id="quickstart"></a>

### Inicio rápido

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

El pequeño reenviador CMD usa diagnósticos de arranque bilingües antes de que PowerShell vincule sus argumentos; reenvía los argumentos originales sin cambios. Los datos de idioma ausentes o inválidos también tienen un mensaje de recuperación bilingüe. Las restricciones de la política de ejecución del host siguen vigentes. Los planes JSON, los valores almacenados de pasos, estados y motivos, las rutas, los hashes, los argumentos privados y los diagnósticos de origen conservan sus identidades canónicas. Los valores predeterminados de confirmación y las reglas de no-input/assume-yes no cambian. La compatibilidad de idioma no demuestra que la instalación se haya validado en otra plataforma.

Para instalar el entorno de desarrollo en Windows, descarga el paquete de instalación y ejecútalo. El lanzador de Linux/macOS sigue disponible para una evaluación explícita de desarrollo. En una máquina Windows sin preparación previa, el instalador aprovisiona por defecto Git, GitHub CLI (`gh`) y Python administrados por DEVROOT, clona este repositorio, crea el entorno virtual compartido, genera el espacio de trabajo y el lanzador de VS Code, crea un almacén de habilidades hermano vacío e inicializa la base de datos local. Todo queda bajo una carpeta principal que eliges, llamada `DEVROOT`:

```text
DEVROOT/
|-- agent-kaizen/          the cloned repo
|-- Git/                   managed PortableGit (default)
|-- GitHubCLI/             managed gh (default; independently selectable)
|-- SKILLS/                sibling skills store (empty by default)
`-- Python/
    |-- Python312/         managed Python
    `-- venvs/kaizen/      shared Python venv
```

**Windows**: descarga o clona el repositorio para mantener unido el paquete completo de [`setup/`](../../../setup) y luego ejecuta [`Install-Agent-Kaizen.cmd`](../../../setup/Install-Agent-Kaizen.cmd). Siempre abre una **ventana elevada de Windows PowerShell 5.1**, dedicada y claramente titulada, para una instalación interactiva; acepta la solicitud de UAC, porque se necesitan privilegios de administrador para preparar winget/App Installer y una cadena opcional de compilación. Los valores predeterminados son PortableGit fijado por hash en `DEVROOT\Git`, `gh` fijado por hash en `DEVROOT\GitHubCLI` y Python en `DEVROOT\Python`; las herramientas del sistema detectadas y GitHub Desktop no se seleccionan automáticamente. La ventana de PowerShell explica cada decisión de propiedad antes de preguntar:

```powershell
curl.exe -L -o agent-kaizen-main.zip https://github.com/LevyBytes/agent-kaizen/archive/refs/heads/main.zip
Expand-Archive .\agent-kaizen-main.zip -DestinationPath .
.\agent-kaizen-main\setup\Install-Agent-Kaizen.cmd X:\dev
```

Un archivo descargado lleva la «marca de la web», por lo que SmartScreen puede advertir la primera vez. Elige **Más información → Ejecutar de todas formas** o desbloquea el archivo antes de extraerlo.

El motor de fragmentos vectoriales se distribuye como `pyturso`, que Agent Kaizen importa como `turso`; es una dependencia obligatoria del núcleo. Un wheel precompilado compatible para Windows permite evitar Rust local: colócalo en `DEVROOT\wheels` o pasa `-PyTursoWheelUrl` junto con su `-PyTursoWheelSha256` obligatorio. Sin uno, pip compila `pyturso` desde el código fuente y necesita **Rust + Visual Studio Build Tools**, una descarga de varios GB; .NET, CMake, Node.js y VS Code siguen siendo herramientas opcionales independientes. Consulta [`setup/SETUP.md`](setup/SETUP.md) para obtener detalles.

**Vía de desarrollo para Linux/macOS —en desarrollo, sin afirmar compatibilidad de una versión publicada—**: descarga y extrae el [archivo completo del repositorio](https://github.com/LevyBytes/agent-kaizen/archive/refs/heads/main.zip) y ejecuta su punto de entrada `setup/install-agent-kaizen.sh`; instala git y Python 3 mediante el gestor de paquetes del sistema: apt/dnf/yum/pacman/zypper, o Homebrew en macOS, con `sudo` cuando sea necesario:

```sh
bash agent-kaizen-main/setup/install-agent-kaizen.sh "$HOME/dev"
```

Las ejecuciones posteriores validan las herramientas y dependencias administradas exactas antes de omitir trabajo, pero una ejecución fallida puede haber aplicado cambios anteriores ya validados; revisa `setup\state\setup-state.json` del repositorio y los registros en `setup\logs` antes de volver a ejecutar. Windows usa la alternativa PortableGit fijada por hash cuando winget no está disponible y descarga Python administrado desde python.org; no cambia silenciosamente a un Git del sistema detectado. Un repositorio válido existente se reutiliza sin descargar actualizaciones por defecto; `-UpdateExisting` habilita fetch y actualización de avance rápido. En Linux/macOS ejecuta `bash setup/setup.sh [DEVROOT]`; en Windows, `setup\Install-Agent-Kaizen.cmd`.

**Pruébalo primero en Windows Sandbox —opcional—.** Se incluye una plantilla genérica en [`tests/windows-sandbox-template.wsb`](../../../tests/windows-sandbox-template.wsb). Ejecútala para probar el instalador en una máquina virtual descartable. Lo que necesita un sandbox nuevo de Windows 11 es tener **Smart App Control desactivado**, algo que el script de inicio de sesión de la plantilla hace automáticamente; de otro modo, SAC Enforce bloquea la instalación de Python por usuario. Mantén al mínimo las asignaciones de carpetas.

Planificación y diagnóstico del instalador:

```powershell
.\Install-Agent-Kaizen.cmd X:\dev -ListSteps -NoPause
.\Install-Agent-Kaizen.cmd X:\dev -PlanOnly -NoNetwork -NoExternalActions -NoUserEnvWrites -EmitPlanJson X:\dev\agent-kaizen\setup\state\installer-plan.json -NoPause
.\Install-Agent-Kaizen.cmd X:\dev -SelfTest -NoNetwork -NoExternalActions -NoUserEnvWrites -NoPause
```

```sh
bash install-agent-kaizen.sh "$HOME/dev" --list-steps
bash install-agent-kaizen.sh "$HOME/dev" --plan-only --no-network --no-external-actions --no-user-env-writes --emit-plan-json "$HOME/dev/agent-kaizen/setup/state/installer-plan.json"
bash install-agent-kaizen.sh "$HOME/dev" --self-test --no-network --no-external-actions --no-user-env-writes --no-input
```

Los puntos de entrada del instalador también aceptan `-RepoSource` / `--repo-source` para pruebas con fuentes locales, `-Ref` / `--ref` para fijar una etiqueta o rama, `-NoPrompt` / `--no-input` para ejecuciones deterministas no interactivas y `-AssumeYes` / `--assume-yes` para aceptación no interactiva explícita. Aplicar una duplicación en cualquiera de las plataformas requiere confirmación interactiva o esa opción explícita de aceptación; no-input/no-prompt por sí solos no autorizan modificaciones. Un proyecto duplicado elige la propiedad de la extensión mediante `link` o `copy` con `-ExtensionMode` en Windows o `--extension-mode` en POSIX; el modo copia requiere además un `publisher.name` y un nombre visible únicos mediante `-ExtensionId` / `-ExtensionDisplayName` o `--extension-id` / `--extension-display-name`. Escriben registros de progreso y estado de instalación en las carpetas `setup/logs/` y `setup/state/`, ignoradas por Git. Los comandos nativos largos escriben registros individuales en `setup/logs/`; las descargas muestran bytes, porcentaje, velocidad y tiempo estimado cuando el servidor publica el tamaño total. Los gestores de paquetes que ocultan los totales siguen mostrando el tiempo transcurrido y la salida reciente.

La extensión toma su raíz de Kaizen del espacio de trabajo abierto cuando este es una raíz de Kaizen completamente preparada; si no, de la variable de entorno `KAIZEN`; y, si tampoco existe, de la instalación de Agent Kaizen que `Kaizen: Select Master Project` guarda en la configuración de usuario con alcance de máquina `kaizen.masterProject`, que debe estar dentro de `DEVROOT`. Cada candidato debe contener los archivos centinela de Kaizen. La `kaizenRoot` resultante es propietaria de `kaizen.py`, la selección de Python, la base de datos, el entorno de ejecución, el protocolo y la terminal visible del demonio, mientras la `workspaceRoot` inmutable de activación sigue siendo la autoridad para fuentes, contexto, diferencias, directorio de trabajo de procesos y políticas del espacio de trabajo. Las capacidades del demonio deben acreditar esa raíz exacta y todo inicio exitoso debe devolverla; si la prueba falta o no coincide, la envoltura completa del editor de mensajes queda disponible para reintento y no se vincula ninguna conversación. Un demonio principal se vincula a un único espacio de trabajo configurado a la vez; después de cambiar a otro espacio de trabajo gobernado, detén el demonio visible anterior e inícialo para la nueva raíz.

La salida de planificación de una duplicación clasifica el proyecto como `ABSENT`, `MANAGED` o `FOREIGN`, informa el estado de la extensión e identifica la acción exacta de crear, no hacer nada, convertir o denegar, sin modificar `DEVROOT` salvo que se solicite explícitamente una ruta JSON del plan. El descubrimiento de fuentes prioriza el proyecto nombrado explícitamente; de lo contrario, acepta un único hijo directo elegible renombrado, incluso si empieza con punto, y rechaza la ambigüedad. Una nueva ejecución administrada coincidente preserva los documentos y setup copiados, el lanzador, la base de datos, las habilidades, el espacio de trabajo, la personalización de la extensión y cualquier enlace de recuperación retenido. La conversión de enlace a copia prepara, filtra, reescribe y verifica una copia hermana; renombra de forma exclusiva el enlace activo al principal hacia una cuarentena hermana aleatoria, verifica el objeto movido y solo entonces confirma la copia. Si el destino está ocupado, preserva tanto el objeto competidor como la cuarentena e informa `RECOVERY REQUIRED`. Una conversión exitosa retiene exactamente un enlace de recuperación inactivo al principal exacto, con nombre `.vscode_ext.ak-link-*` que empieza con punto, e imprime su ruta; una nueva ejecución `NOOP_COPY` no crea ningún artefacto adicional. No hay eliminación portátil vinculada a un identificador abierto en las vías de instalación compatibles, por lo que la limpieza es una acción explícita del propietario sobre el sistema de archivos, en lugar de una eliminación automática por ruta expuesta a carreras. Se deniega la conversión de copia a enlace. Los identificadores y nombres visibles de las copias deben diferir del principal y de cada `DEVROOT/<project>/vscode_ext/package.json` válido en hijos directos visibles o con prefijo de punto; un manifiesto presente en un hijo directo enumerado se rechaza por defecto si está malformado, es ilegible o tiene un conflicto, y también se rechazan topologías de destino ajenas o con puntos de reanálisis. El instalador no inspecciona ni escribe perfiles de VS Code, así que valida el `publisher.name` de la copia al instalar su VSIX, porque un identificador ya instalado idéntico se reemplaza en lugar de instalarse en paralelo.

Orientación para Windows Sandbox: pasa un `DEVROOT` explícito con escritura y, si lo deseas, mantén en solo lectura la carpeta asignada de fuentes del instalador. El instalador de Windows resuelve `DEVROOT` antes de inicializar herramientas, guarda registros bajo esa raíz, intenta registrar App Installer, prueba la reparación con `Microsoft.WinGet.Client` y luego recurre a la descarga directa del paquete App Installer. Si App Installer quedó instalado pero la terminal actual aún no puede invocar `winget.exe`, cierra esa ventana de instalación, abre una terminal nueva o reinicia la sesión de Sandbox y vuelve a ejecutar el mismo comando.

**Fijar una etiqueta revisada —cuando exista—.** De forma predeterminada, el instalador sigue la punta de `main`. Para instalar y permanecer en una etiqueta revisada concreta, indícala explícitamente: en Linux/macOS, `AK_REF=<tag> bash install-agent-kaizen.sh`; en Windows, `.\Install-Agent-Kaizen.cmd -Ref <tag>`. Las siguientes ejecuciones seleccionan esa etiqueta. Si ya clonaste el repositorio, ejecuta `git checkout <tag>` dentro de él y vuelve a ejecutar `setup/setup.sh`.

Las habilidades se entregan vacías; agrega tu propio almacén con `setup/link-skills.ps1` o `setup/link-skills.sh`. Las instrucciones de máquina también comienzan vacías. Usa `kaizen.py manage rules create --scope machine` para guardar un borrador individual, `manage rules return --scope machine` para revisar su revisión exacta y `manage rules edit --scope machine --apply` para aplicar la selección aprobada en Scope. El archivo predeterminado es `user/files/machine_rules/machine_rules.md`.

<a id="manual-setup-any-os"></a>

### Instalación manual, en cualquier sistema operativo

Este repositorio se desarrolla en Windows y PowerShell, pero los comandos Python del núcleo son Python común y pueden adaptarse a otros shells.

Requisitos previos:

- Python 3.12 o posterior con soporte de `venv`.
- Una copia de trabajo de este repositorio en VS Code.

El instalador usa un entorno virtual compartido en `$DEVROOT/Python/venvs/kaizen`; los pasos manuales siguientes usan como alternativa un `.venv` local al repositorio, que funciona de la misma manera.

### PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-kaizen.txt
.\.venv\Scripts\python.exe kaizen.py manage database reconcile --output_json
.\.venv\Scripts\python.exe kaizen.py --help
```

<a id="posix-shell"></a>

### Shell POSIX

```sh
python3 -m venv .venv
./.venv/bin/python -m pip install -r requirements-kaizen.txt
./.venv/bin/python kaizen.py manage database reconcile --output_json
./.venv/bin/python kaizen.py --help
```

`manage database reconcile` comprueba o inicializa la base de datos. `--help` muestra la interfaz de comandos actual.

Estructura predeterminada de la base de datos local:

```text
db/
|-- kaizen.db
|-- fleet.db
|-- vectors/
`-- backups/
```

En repositorios públicos, mantén privado y local el contenido de `db/` y `user/reports/`, salvo que un informe haya sido depurado intencionalmente de información sensible.

`work/` contiene trabajo y ejecuciones de pruebas asignados de forma determinista. `runtime/` conserva el estado de procesos de toda la instalación que atiende a cada proyecto, como el estado del servidor ComfyUI administrado y las preferencias del explorador de bases de datos. También conserva el estado de procesos del propio proyecto Kaizen, como los archivos de control de su demonio supervisor y sus embudos vectoriales, porque la raíz de datos de Kaizen es la raíz de la herramienta. El estado de procesos de otro proyecto se guarda en la carpeta `runtime/` de su raíz de datos, `$DEVROOT/PROJECTS/Kaizen_<project folder name>/runtime/`. Ninguna de esas carpetas de runtime es una raíz de trabajo que un agente pueda designar. Las carpetas `evals/`, `generation/`, `lint/`, `runtime/`, `user/` y `work/` del repositorio conservan cada una únicamente un archivo `.gitignore` bajo seguimiento en su nivel superior; Git ignora todo el resto de su contenido.

<a id="optional-markdown-formatting"></a>

### Opcional: formato de Markdown

El Markdown de este repositorio se formatea con [Prettier](https://prettier.io/) usando `proseWrap: never` y `printWidth: 100`; la configuración se mantiene localmente y no se distribuye. Prettier es **opcional pero recomendado**: no es un requisito obligatorio —no se exige en CI ni lo necesitas para usar el arnés—, pero, si está disponible, mantiene un formato consistente en los documentos.

```powershell
npx prettier --check path/to/file.md   # report formatting drift
npx prettier --write  path/to/file.md   # apply formatting
```

<a id="testing"></a>

## Pruebas

El arnés incluye una suite `unittest` de la biblioteca estándar bajo [`tests/`](../../../tests). El ejecutor asigna una raíz de ejecución bajo `work/`, dirige los directorios temporales y cachés a esa raíz, ejecuta la selección en un proceso hijo y elimina la raíz cuando termina. Las pruebas de registros de control crean tablas `test_` en una base de datos en memoria; las pruebas de fragmentos y archivos escriben solo bajo la raíz de ejecución o en un directorio `work/` con marca de tiempo que luego eliminan. El ejecutor sin argumentos corresponde al grupo `core` de módulos unitarios y de registros de control; el grupo `platform` ejecuta los módulos de fragmentos vectoriales y transcripciones. Ejecuta el lanzador con el entorno virtual compartido de Kaizen:

```powershell
& "$env:DEVROOT\Python\venvs\kaizen\Scripts\python.exe" tests/run_tests.py
```

```sh
"$DEVROOT/Python/venvs/kaizen/bin/python" tests/run_tests.py
```

Usa `tests/run_tests.py --list-lanes` para ver la cantidad de módulos de cada grupo, `--lane platform` después de cambios en el sistema de archivos, fragmentos o transcripciones, y un selector directo como `tests/run_tests.py tests.records.test_answers` para un único módulo. Consulta [`tests/records/README.md`](../../../tests/records/README.md) para conocer las convenciones de registros de control.

Ejecuta `tests/lane_probe.py` con el mismo intérprete junto a una ejecución de pruebas para seguirla: la sonda imprime una línea al comenzar, cada 5 por ciento adicional de las pruebas, ante cada nuevo fallo o error y al terminar.

<a id="daily-workflow"></a>

## Flujo de trabajo diario

Para trabajos importantes, pide a tu agente que:

1. Comprueba o inicializa la base de datos y luego carga el estado del arnés: qué necesita atención, como desviaciones de doctrina, una configuración no registrada, los programas listos, los GOTCHA activos y las políticas vigentes; es la parte de consulta de Manage:

   ```powershell
   python kaizen.py manage database reconcile --output_json
   python kaizen.py manage harness status --output_json
   ```

2. Defina el alcance de la tarea con evidencia, supuestos, límites y criterios de aceptación. El agente debe hacer muchas preguntas al usuario hasta que la capa de alcance quede completamente definida y sin ambigüedades.
3. Adapte mediante cambios acotados y scripts deterministas cuando sea práctico.
4. Verifique primero con datos reales y luego mediante revisión estructurada cuando se necesite criterio.
5. Gestione registros, artefactos, hashes, evidencia, bloqueos de fuentes e informes mediante la CLI.
6. Mejore promoviendo lecciones útiles mediante LEARNING, LEARNED y GOTCHA hacia casos de laboratorio, documentos o scripts; recupérelas con `verify learned trace`, que muestra las lecciones y su cadena de fuentes. Use `improve lab_case` para entradas de laboratorio, `improve blocker_eval` para investigaciones de bloqueos del código y `manage evidence` para evidencia retenida.

Antes de una tarea importante o después de compactar una conversación, vuelve a cargar el estado del arnés con `manage harness status`.

<a id="your-first-ten-minutes"></a>

## Tus primeros diez minutos

Los planes y las investigaciones requieren al menos una regla o definición publicada en `doctrine_ids`. Publica primero la doctrina del proyecto y luego busca los identificadores pertinentes para el trabajo; el ejemplo de este repositorio usa `KAI-120`.

Una sesión para copiar y pegar que termina con el beneficio central: el estado del arnés desde el que comenzará tu próxima sesión. Los verbos con efectos reciben JSON mediante `--input_json`; copia los identificadores devueltos en los archivos de solicitudes posteriores donde aparezcan marcadores. Cada comentario `# name.json:` corresponde al archivo que lee el siguiente comando; `PLAN_ID` y `PLAN_REVISION_ID` representan el `id` y el `revision_id` que devuelve la creación del plan, y `TASK_ID` representa el `id` que devuelve la creación de la tarea.

```powershell
python kaizen.py manage database reconcile --output_json
python kaizen.py manage rules search --query "scope" --output_json

# plan.json: {"title": "README polish", "doctrine_ids": ["KAI-120"], "summary": "Make the README a stronger public entry point.", "body": "Rewrite the README sections that drifted from the command index."}
python kaizen.py scope plan create --input_json plan.json --output_json

# task.json: {"plan_id": "PLAN_ID", "expected_plan_revision_id": "PLAN_REVISION_ID", "title": "README polish", "summary": "Rewrite the README as a stronger public entry point."}
python kaizen.py scope task create --input_json task.json --output_json

python kaizen.py manage cli commands --check --output_json
python kaizen.py manage database schema --check --output_json

# learning.json: {"title": "README command drift", "summary": "Command tables can drift from the generated index.", "body": "The README command tables are rendered from the command map, so an edit to one without the other drifts."}
python kaizen.py adapt learning create --input_json learning.json --output_json

python kaizen.py manage harness status --output_json
```

Ese `manage harness status` final es el estado del arnés desde el que parte una sesión nueva: desviaciones de doctrina y un conteo por tipo de registro, incluidos los conteos en cero, porque saber que no hay nada pendiente también importa.

```json
{
  "status": "OK",
  "doctrine_drift": ["docs/KAIZEN_planning.md"],
  "goals_ready": 0,
  "programs_ready": 1,
  "plans_ready": 2,
  "learning_issues": 0,
  "learned_issues": 0,
  "gotcha_issues": 1,
  "open_blockers": 0,
  "help": "use --help for more info"
}
```

`doctrine_drift` enumera los documentos definitorios cuyo hash cambió desde la última sincronización y muestra `unsynced` cuando nunca se sincronizaron. Los seis recuentos representan los registros que esperan atención, y `open_blockers`, los bloqueos que siguen abiertos. Una opción de sección como `--plans` o `--blockers` amplía el recuento con los identificadores y títulos correspondientes, tal como indica `help`.

Los pasos son: inicializar la base de datos y cargar las capas del marco, crear un plan y una tarea dentro de él, registrar un resultado de verificación de la tarea —una conclusión de continuar o detenerse junto con lo comprobado— y registrar como LEARNING un problema encontrado durante el trabajo. El beneficio de `manage harness status` es una pequeña carga JSON que identifica lo pendiente, desde la cual comienza una nueva sesión o un agente distinto.

Para cargas con mucho JSON, conserva la solicitud en un archivo y pásalo con `--input_json`.

<a id="complete-command-index"></a>

## Índice completo de comandos

La referencia generada de comandos comienza en [`docs/CLI/CLI_KAIZEN.md`](../../CLI/languages/spanish/CLI_KAIZEN.md) y continúa por páginas de familia hasta carpetas de área, cada una con un índice de área y una página completa por verbo; el contrato de opciones operativas y seguridad de archivos está en [`docs/KAIZEN_governance.md`](KAIZEN_governance.md). Ejecuta `python kaizen.py --help` para ver los argumentos y ejemplos actuales.

<a id="local-database-and-backend"></a>

## Base de datos y backend locales

La base de datos de control `db/kaizen.db` es un archivo local directo de `sqlite3` de la biblioteca estándar en modo de registro WAL. Los datos vectoriales residen aparte, en archivos de fragmentos Turso (`pyturso`) por corpus bajo `db/vectors/`, cada uno abierto únicamente por su propio demonio de embudo.

La implementación usa archivos de base de datos locales, modo de registro WAL —muchos lectores y un escritor serializado—, reintentos acotados, identificadores generados por la aplicación y hashes SHA-256 de entradas y artefactos cuando resulta práctico. El concepto es independiente del backend: otro proyecto puede usar una base de datos o un servicio remoto diferente siempre que los registros permanezcan estructurados, consultables y escritos mediante vías deterministas.

**Auditoría del código creado.** `verify audit lint` impone de forma determinista los límites de tamaño de archivos de código, nombres según propósito y rutas sin cargar un modelo. Almacena identidades normalizadas de directorio, archivo y hallazgos de la última ejecución completa sin copiar texto fuente a la base de datos, vincula cada hallazgo a su número de línea y al hash del contenido de esa línea, y termina con un código distinto de cero ante una infracción de MUST. Su revisor opcional e independiente, un modelo de chat servido por el entorno llama_cpp, ollama o vllm seleccionado en configuration.toml, es orientativo y solo comprueba si los nombres de archivos de código modificados coinciden con su propósito.

**Búsqueda semántica de código.** `manage vector` gestiona perfiles de vectores de código, capacidad, generación, promoción, reordenamiento, búsqueda, estado de fragmentos y embudos, y advertencias vectoriales sobre el inventario de la auditoría de código identificado por hashes de contenido. Su perfil que prioriza la calidad convierte el embedding completo de 4,096 dimensiones a Float32 antes de normalizarlo y almacena un vector de 16 KiB por cada archivo completo elegible y por cada fragmento sintáctico dentro de él; un fragmento es una función, una clase o una secuencia de sentencias a nivel de módulo. Un millón de fragmentos con embeddings requiere 15.259 GiB de datos vectoriales sin procesar antes de la sobrecarga de la base de datos; la interfaz vectorial informa la cantidad exacta actual del repositorio y una proyección calibrada de crecimiento antes de la generación autorizada por el propietario. La cantidad de tokens afecta el costo de generación y la elegibilidad del archivo completo para el contexto, no el tamaño fijo del vector.

Los modelos predeterminados son `Qwen3-Embedding-8B` sin cuantizar y `Qwen3-Reranker-8B` en tiempo de consulta. Cada punto de control conserva el dtype nativo declarado de sus pesos; la caché y la descarga de procesamiento están deshabilitadas, la normalización, salida y almacenamiento de embeddings usan Float32, y los logits de sí/no del reordenador se convierten a Float32 antes de softmax. Se ejecutan secuencialmente, no de forma simultánea. El perfil de contexto completo requiere atención cuDNN con memoria acotada y rechaza la alternativa cuadrática; en la RTX 5090 de referencia, un embedding de exactamente 32,768 tokens usó picos de 17,786 MiB de memoria GPU asignada y 19,020 MiB reservada. El reordenador fijado completó un mensaje de exactamente 32,768 tokens en 4.197 segundos en la primera ejecución y 4.033 segundos al repetirla, con picos de 18,971 MiB asignados y 20,192 MiB reservados; su pasada repetida de 128 candidatos tomó 1.736 segundos después de una carga inicial en un proceso nuevo de 10.289 segundos. El reordenamiento no almacena vectores propios ni puntuaciones persistentes de relevancia. Los pesos forzados a FP32 o la descarga a RAM requieren un perfil separado, seleccionado explícitamente y medido en el hardware. Una limitación es que una función extremadamente larga puede dejar su firma fuera de la ventana acotada. La evidencia de las mediciones, la tabla de almacenamiento medido, los límites de lenguajes de los datos de prueba y las compensaciones de vectores compactos están documentados en [`docs/research/qwen3-code-line-vector-benchmark.md`](research/qwen3-code-line-vector-benchmark.md).

**Búsqueda de texto.** Las consultas de registros e informes —los verbos `search` de las familias— usan `LIKE` de subcadena con escape como base siempre disponible: los comodines de una consulta se escapan para que un `%` o `_` literal coincida literalmente, y los resultados se acotan mediante el `--limit` de cada consulta. Es un recorrido de datos, adecuado para la escala de registros por proyecto. No se ha implementado un índice de registros respaldado por FTS: `LIKE` de subcadena con escape es la única vía léxica. Configurar un backend de embeddings no construye un índice; la generación vectorial es una acción `manage vector` separada y sujeta a aprobación del propietario.

<a id="adopting-agent-kaizen-in-a-project"></a>

## Adoptar Agent Kaizen en un proyecto

Puedes usar este repositorio de dos maneras.

<a id="use-this-harness-directly"></a>

### Usar directamente este arnés

Trabaja dentro de este repositorio, mantén privada la base de datos local y usa `kaizen.py` para gestionar tareas, investigaciones de bloqueos, evidencia de dominio, registros de aprendizaje, informes y contexto de políticas.

<a id="use-kaizen-on-another-project"></a>

### Usar Kaizen en otro proyecto

Cualquier proyecto puede usar una única instalación de Kaizen sin copiar ni enlazar nada dentro de él. Conserva el proyecto como una carpeta común en `DEVROOT`, por ejemplo `$DEVROOT/my_app`, y ejecuta esto una sola vez desde su interior:

```powershell
python "$env:KAIZEN\kaizen.py" manage projects initialize --output_json
```

```sh
python "$KAIZEN/kaizen.py" manage projects initialize --output_json
```

Eso crea la carpeta Kaizen del proyecto, `$DEVROOT/PROJECTS/Kaizen_<project folder name>`, con sus bases de datos, su carpeta `work/`, sus documentos en `docs/` y la configuración de Claude Code y Codex para sus sesiones ([referencia del comando](../../CLI/languages/spanish/GESTIONAR/proyectos/CLI_GESTIONAR_proyectos_inicializar.md)).

Esa carpeta también contiene `_workspace/project.code-workspace` y `open_<project folder name>_vscode.cmd`. En Windows, abre el lanzador para mostrar juntas en VS Code la carpeta de datos de Kaizen y la carpeta del código fuente de la aplicación. Cuando está disponible, los espacios de trabajo nuevos heredan los perfiles de terminal, la configuración de Python y la del editor de `$KAIZEN/_workspace/agent-kaizen-tools.code-workspace`, con las referencias a carpetas adaptadas al proyecto. Developer PowerShell usa las herramientas y el entorno de Python compartidos y se inicia en la carpeta de datos de Kaizen del proyecto. La inicialización crea los archivos del editor que faltan y conserva las personalizaciones existentes.

Desde entonces, cada comando de `kaizen.py` selecciona el proyecto según la carpeta desde la que se ejecuta: al ejecutarlo desde la carpeta del proyecto o desde su carpeta Kaizen, lee y escribe los registros de ese proyecto; al ejecutarlo dentro del repositorio Kaizen, trabaja para Kaizen. Abre las sesiones de Claude Code y Codex en la carpeta Kaizen. Sus configuraciones incluyen la carpeta del proyecto como directorio adicional, de modo que el agente edita allí el código mientras todos los registros, planes, informes y archivos temporales permanecen en la carpeta Kaizen. Kaizen no escribe nada en la carpeta del proyecto, así que su repositorio no conserva rastros de Kaizen. Si renombras la carpeta del proyecto, el siguiente comando ejecutado desde ella renombra la carpeta Kaizen para que coincida y actualiza ambos archivos de configuración, las referencias a carpetas del espacio de trabajo y el nombre del lanzador.

`KAIZEN` debe identificar la instalación de Kaizen y `DEVROOT` la carpeta que contiene tus proyectos. Se rechaza un comando ejecutado desde un proyecto cuando falta cualquiera de las dos variables, al igual que un comando ejecutado desde una carpeta externa a ambas.

<a id="skills-store"></a>

## Almacén de habilidades

Las habilidades se mantienen en un almacén externo. `.agents/skills` y `.claude/skills` siguen siendo interfaces opcionales nativas de los hosts, mientras `manage skills` proporciona descubrimiento, validación y reconciliación con alcance de proyecto.

Un proyecto consume una habilidad únicamente mediante su enlace de carpeta bajo `.agents/skills` o `.claude/skills`, y ningún comando final introduce la prosa de una habilidad en el contexto del modelo. `manage skills search` informa los hashes del paquete y el estado del enlace de cada habilidad del almacén sin escribir, y `verify skill check` usa `current` únicamente para la vigencia de la instantánea, el inventario y las interfaces, e informa por separado la validación y el estado de publicación. Antes de la inicialización, `verify skill check` informa que no hay una instantánea aplicada; una base de datos existente incorpora esta actualización aditiva en la siguiente ejecución normal de `manage database reconcile`, que aplica los objetos declarados y reconcilia el manifiesto almacenado dentro de la misma transacción. Los paquetes ausentes, inválidos, desactualizados o con fallos de integridad se rechazan por defecto.

| Eje | Valores | Significado |
| --- | --- | --- |
| Publicación | `published`, `staged` | `published` significa que un remoto Git configurado del paquete se valida como GitHub; en caso contrario, el paquete es `staged`. Esta clasificación usa la configuración local y no publica ni descarga nada. |
| Interfaz del host | `correct` o un estado portátil de fallo | Valida el enlace del host seleccionado independientemente de la publicación; los ejemplos incluyen `missing`, `dangling_link`, `wrong_target` y `real_directory`. |

Un paquete preparado no se deshabilita automáticamente. Puede seguir siendo utilizable de forma local cuando es válido y está actualizado y su interfaz del host seleccionado es correcta. Ninguna operación de inventario, sincronización, consulta o estado publica automáticamente un repositorio, crea un enlace ni habilita una habilidad.

Las herramientas Python siguen siendo la autoridad para paquetes, clasificación de remotos Git, enlaces e índices. La base de datos de control almacena metadatos portátiles de enrutamiento, observaciones de validación, historial de sincronización y eventos de ciclo de vida; no publica repositorios, instala paquetes, crea enlaces ni cambia configuraciones del host. Cada operación de aplicación vuelve a calcular su plan y exige el `plan_sha256` coincidente en el campo `confirm_plan`.

Edita el almacén canónico de habilidades, no una copia espejo. Cada habilidad debería tener un directorio `evals/` para plantillas de comandos y datos de evaluación de comportamiento.

## Agentgateway

Agentgateway no es necesario para el arnés local de un solo usuario. Se vuelve útil más adelante cuando un proyecto necesita identidad centralizada, RBAC, federación remota de MCP y herramientas, enrutamiento de modelos, presupuestos, límites de tasa, conmutación por error o trazas auditables entre varios agentes, usuarios, servicios o máquinas.

La base de datos de Kaizen incluye almacenamiento de eventos compatible para agregar después la integración con una puerta de enlace sin cambiar el modelo central de registros.

<a id="optional-backends"></a>

## Backends opcionales

El núcleo del arnés tiene pocas dependencias y es completo por sí mismo: todo lo anterior funciona con Python y los requisitos fijados. Tres backends opcionales lo amplían, y cada uno permanece completamente desactivado hasta que lo instales o indiques dónde está:

- **Ollama**: conecta cualquier servidor local o remoto de modelos compatible con OpenAI. Un modelo de texto alimenta el adaptador LLM local del motor y el juez LLM consultivo de `improve lab run`, que evalúa las propuestas de un contrato de laboratorio frente a sus casos —una señal, nunca una condición de aprobación—. Actívalo con `KAIZEN_LLM_MODEL` / `KAIZEN_EMBED_MODEL` y sus URL base; instalación en [`setup/OLLAMA.md`](../../../setup/OLLAMA.md).
- **ComfyUI**: convierte flujos de generación de imágenes y grafos de nodos en registros administrados. El agente crea el grafo de indicaciones de ComfyUI, `manage workflow register` lo guarda con su hash, `manage workflow reconcile` valida cada grafo registrado frente al inventario de nodos y recursos del servidor activo, y `manage runtime start` / `manage runtime stop` ejecutan el servidor local. Instalación en [`setup/COMFYUI.md`](../../../setup/COMFYUI.md).
- **PyTorch** ([`requirements-pytorch.txt`](../../../requirements-pytorch.txt)): funciones adicionales dentro del proceso, orientadas a GPU, todas opcionales y consultivas. Incluyen representaciones vectoriales de `sentence-transformers` (`KAIZEN_EMBED_BACKEND=sentence-transformers`; el modelo predeterminado `F2LLM-v2-1.7B` está ajustado para instrucciones y fue elegido mediante una comparación medida de recuperación A-B; consulta [`docs/EMBEDDING_BENCHMARK.md`](EMBEDDING_BENCHMARK.md)); un reordenador cross-encoder (`KAIZEN_RERANK_BACKEND`); un backend local de texto de `transformers` para ejecutar el adaptador LLM local y el juez de `improve lab run` sin servidor (`KAIZEN_TEXT_BACKEND=transformers`); y un detector de información personal GLiNER2 (`verify audit pii_scan`, `KAIZEN_PII_MODEL`) que complementa, pero nunca sustituye, el control de ocultación mediante expresiones regulares. `manage model probe` carga cada backend configurado. Está dimensionado para una GPU de 12 GB; instalación en [`setup/PYTORCH.md`](../../../setup/PYTORCH.md).

Dos reglas se mantienen sin importar lo que actives: aunque omitas todos los backends, la búsqueda léxica sigue cubriendo el caso básico, y configurar un backend por sí solo no inicia ninguna compilación. La salida del modelo es únicamente consultiva: nunca adquiere autoridad de aceptación salvo que un verificador determinista respalde la decisión.

<a id="faq"></a>

## Preguntas frecuentes

**¿Envía datos al desarrollador?** Agent Kaizen no tiene telemetría de producto ni un punto de carga fijo del mantenedor. El plano de datos predeterminado para un solo usuario es local, pero el acceso a la red no se limita a los backends de modelos: la instalación puede descargar dependencias; las integraciones de modelos, ComfyUI y agentes de proveedores habilitadas explícitamente contactan sus servicios configurados; y la sincronización o control de flota configurados y los remotos Git intercambian datos con destinos seleccionados por el operador. Revisa la configuración y el manejo de datos de una función conectada a la red antes de habilitarla.

**¿AGPL convierte mi proyecto en AGPL?** No. La licencia cubre el código de este arnés, no tu código ni tus registros. Consulta [Por qué AGPL](#why-agpl).

**¿Qué agentes funcionan con él?** Cualquier agente que pueda ejecutar una CLI. Los agentes usan los comandos de Kaizen para leer y escribir sus registros compartidos.

**¿Necesito Ollama, ComfyUI o PyTorch?** No. El arnés básico tiene pocas dependencias; los backends opcionales habilitan capacidades adicionales solo cuando los instalas y configuras como destino.

**¿Dónde residen mis datos?** Los registros del proyecto se guardan por defecto en `db/` dentro del repositorio. Los backends, agentes de proveedores, sincronización y control de flota, y remotos Git configurados explícitamente pueden transmitir datos específicos de cada operación a los servicios o destinos que selecciones; esos datos pasan a estar sujetos a la política del servicio elegido.

**¿Es solo para Windows?** Windows es la plataforma de desarrollo actual. Linux y la extensión de VS Code continúan en desarrollo y requieren selección explícita; usar WSL no demuestra compatibilidad nativa con Linux, y macOS no se ha validado como plataforma admitida. Las pruebas remotas automáticas cubren core y platform de Windows después del push del propietario, mientras que slow de Windows sigue siendo manual. Los ámbitos de desarrollo no seleccionados son `INAPPLICABLE`; un ámbito seleccionado que no puede ejecutarse es `NOT_RUN` y debe indicar cómo se resolvió esa situación. La CI remota se ejecuta después del push del propietario y es independiente de las comprobaciones locales.

<a id="public-repository-safety"></a>

## Seguridad del repositorio público

Trata los datos generados de la base de datos, informes, contexto de políticas locales, artefactos y exportaciones como privados por defecto. Antes de publicar un repositorio público, inspecciona:

- archivos bajo control de versiones;
- archivos ignorados que luego podrían agregarse de forma forzada;
- informes generados y exportaciones de bases de datos;
- referencias a artefactos y capturas de pantalla;
- rutas personales, nombres de máquinas, tokens, credenciales y cadenas que parezcan secretos.

Los documentos públicos bajo control de versiones deberían explicar el sistema portátil y el arnés local, no las políticas privadas de máquina ni las restricciones operativas específicas de un usuario.

<a id="contributing"></a>

## Contribuir

Las contribuciones son bienvenidas. Consulta [`CONTRIBUTING.md`](CONTRIBUTING.md) para saber cómo definir el alcance de un cambio, ejecutar las pruebas, firmar tus commits con DCO y abrir una solicitud de incorporación de cambios.

<a id="license"></a>

## Licencia

This repo is AGPL-3.0 licensed. See [`LICENSE`](../../../LICENSE) for the terms and [Why AGPL](#why-agpl) for the intent.
