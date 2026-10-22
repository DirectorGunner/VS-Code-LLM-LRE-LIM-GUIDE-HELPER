<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
> Traducción de consulta al español sudamericano. El documento original y las instrucciones vigentes conservan su autoridad; esta copia no constituye una fuente ejecutable de gobernanza.
>
> Fuente: [docs/old_frameworks/README.md](../../../old_frameworks/README.md) · SHA-256: `7358762f9ea24bc0786f7c3469c52f886ee844533fee386a823c45b9602c3f6a` · [Índice en español](../INDEX.md)

<a id="old-frameworks"></a>

# Marcos de trabajo anteriores

Archivo de los marcos de trabajo anteriores al [Sistema Kaizen](../KAIZEN_SYSTEM.md) actual de Agent Kaizen (`SAVMI = Scope -> Adapt -> Verify -> Manage -> Improve`). Se conservan como antecedentes y referencia: aquí se registran las ideas de las que surgió el sistema actual y se guardan las versiones retiradas del marco a medida que evoluciona.

Cada documento siguiente se redactó como instrucciones operativas que se cargaban en el contexto de un agente de programación con IA (Claude Code, Codex o similares): el modelo operativo que seguía el agente antes de que lo reemplazara el Sistema Kaizen. Fueron sustituidos, no eliminados: el método actual conserva sus ideas centrales en un único ciclo administrado, respaldado por un almacén local de registros.

<a id="what-is-archived-here"></a>

## Contenido del archivo

### `three_layer_scaffolding_method_for_LLM_LRE_FIM_integration.md`

**Método de andamiaje de tres capas: especificación → verificador → entorno.**

Marco conceptual que David Levy sintetizó a partir del enfoque de Andrej Karpathy para trabajar con agentes de IA. Se cargaba en el contexto del agente como modelo operativo cuando el trabajo consistía en generar uno de tres artefactos: prompts para tareas complejas o de varios pasos, archivos de memoria `CLAUDE.md` / `AGENTS.md`, o habilidades. Cada artefacto producido por el agente debía poder vincularse con una o más de sus tres capas:

- **Especificación**: artefacto que convierte la comprensión humana en una forma utilizable por la máquina (objetivo por encima de la tarea, alcance ágil y confirmación explícita de decisiones).
- **Verificador**: verificación incorporada sobre cada especificación, que convierte «parece correcto» en criterios comprobables y un ciclo real de retroalimentación.
- **Entorno**: taller persistente donde la especificación y el verificador residen y acumulan valor: el archivo de memoria, la base de conocimiento, las habilidades y las protecciones a nivel de herramientas.

Su resumen en una frase: la persona aporta la comprensión, la especificación la codifica, el verificador la comprueba y el entorno permite que los tres acumulen valor. Es el antecedente conceptual del método SAVMI actual: Scope y Verify continúan la especificación y el verificador, mientras Manage y un almacén duradero de registros asumen la función del entorno de «acumular valor».

### `better_skill_framework.md`

**Un mejor marco de habilidades: documentación determinista → habilidades de referencia para agentes.**

Método concreto y reproducible para convertir un conjunto de documentación en una habilidad de calidad para agentes: un paquete de referencia enfocado, navegable por índices y verificable, que el agente puede cargar según lo necesite. Era la especificación autoritativa de la forma de una habilidad y del flujo determinista que la producía (`source → ingest → corpus JSONL → build → finalize → validate`), con un validador como condición de calidad.

El marco se describía como la **materialización de la capa Entorno del Método de andamiaje de tres capas**: las habilidades son artefactos reutilizables cuyo valor se acumula y que mejoran el punto de partida de cada sesión futura; su validador es el Verificador. Es el antecedente del flujo actual de redacción de habilidades.

<a id="why-they-are-here-not-gone"></a>

## Por qué se conservan

Estos marcos sirvieron para realizar trabajo real; el [Sistema Kaizen](../KAIZEN_SYSTEM.md) actual los reemplaza incorporando sus ideas más sólidas (definir el alcance a partir de la especificación, tratar la verificación como una capa arquitectónica y acumular artefactos reutilizables) en un ciclo SAVMI administrado cuyos resultados son registros estructurados y no solo prosa.

A medida que el marco evolucione, las versiones retiradas de `KAIZEN_SYSTEM.md` se archivarán junto con estos documentos para que los antecedentes del método puedan seguirse de principio a fin.
