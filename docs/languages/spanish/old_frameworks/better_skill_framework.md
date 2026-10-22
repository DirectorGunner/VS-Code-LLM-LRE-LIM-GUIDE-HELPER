<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
> Traducción de consulta al español sudamericano. El documento original y las instrucciones vigentes conservan su autoridad; esta copia no constituye una fuente ejecutable de gobernanza.
>
> Fuente: [docs/old_frameworks/better_skill_framework.md](../../../old_frameworks/better_skill_framework.md) · SHA-256: `c9e47a4cbb1de5711feaff3c6a61e5484214a877023f3844cbdf780aa86f80ad` · [Índice en español](../INDEX.md)

<a id="a-better-skill-framework"></a>

# Un mejor marco de habilidades

<a id="deterministic-documentation--gold-standard-agent-skills"></a>

### Documentación determinista → habilidades de referencia para agentes

Método concreto y reproducible para convertir un conjunto de documentación en una **habilidad de referencia para agentes**: un paquete de consulta enfocado, navegable mediante índices y verificable, que un agente de IA (Claude Code, Codex o similar) puede cargar a demanda. Este documento es la especificación autoritativa del marco, la _forma_ de una habilidad, el _flujo_ que la produce y las _herramientas_ que hacen cumplir el estándar.




Es la materialización de la capa **Entorno** del [Método de andamiaje de tres capas](three_layer_scaffolding_method_for_LLM_LRE_FIM_integration.md) (Especificación → Verificador → Entorno): las habilidades son artefactos reutilizables cuyo valor se acumula para mejorar el inicio de cada sesión futura, y el validador es su Verificador.




---

<a id="part-0-why-skills-not-rag"></a>

## Parte 0: Por qué habilidades y no RAG

La mayoría de las configuraciones «LLM + documentos» usan generación aumentada por recuperación: se incorporan archivos, se recuperan fragmentos durante la consulta y se deduce una respuesta cada vez. Nada se acumula. Una **habilidad** hace lo contrario: el conocimiento se **compila una sola vez** en un paquete estructurado y navegable (un punto de entrada con amplias condiciones de activación, un catálogo y archivos de referencia de tamaño adecuado) y luego se reutiliza. A la escala de una fuente documental (cientos de páginas), un **archivo índice supera a un índice vectorial**: el agente lee el catálogo, abre el único archivo que necesita y se detiene. Sin almacén vectorial, reclasificación ni redescubrimiento en cada consulta.






---

<a id="part-1-the-layers-of-a-skills-source-of-truth"></a>

## Parte 1: Capas de la «fuente de verdad» de una habilidad

Una habilidad distribuida se apoya en tres capas conceptuales:

| Capa | Qué es | Propietario |
| ------------------------------ | ----------------------------------------------------------------------------------------------------------------------- | -------- |
| **Documentación original sin procesar** | Documentación del editor (manual, referencia API, libro). Inmutable y de solo lectura. | fuente original |
| **Habilidad recontextualizada** | Nuestra referencia compilada y propia: la **fuente de verdad** de la habilidad, con tamaño adecuado y redactada con nuestras palabras. | nosotros |
| **Superficie de navegación** | `SKILL.md` + `references/INDEX.md` (+ `topics.json`): activación, catálogo y explicación de cómo se organiza. Se lee primero. | nosotros |

Dos modos de producción alimentan la capa intermedia:

- **Literal**: reproducción fiel y determinista de la documentación original, con una limpieza mínima. Útil como referencia privada y local cuando importa la fidelidad exacta y la licencia no plantea restricciones.

- **Recontextualizado**: captura literal reescrita y reorganizada con nuestras propias palabras para distribuirla públicamente. El paquete recontextualizado se convierte en la fuente de verdad de la habilidad; la documentación del editor sigue siendo la fuente original de la que se derivó.



---

<a id="part-2-the-gold-standard-package"></a>

## Parte 2: El paquete de referencia

Todas las habilidades siguen esta organización. El validador histórico (`skill-drafting/scripts/validate_skill_package.py`) la exigía; su equivalente actual es `skill-drafting/scripts/skill_builder.py validate`.

<a id="21-flat-skill"></a>

### 2.1 Habilidad plana

```
<skill-name>/
├── SKILL.md            ← entrada (los metadatos siempre se cargan; el cuerpo, al activarse)
├── GOTCHA.md           ← archivo hermano: fallos recurrentes y alternativas
└── references/
    ├── INDEX.md        ← catálogo para personas de todos los archivos, agrupados por sección
    ├── topics.json     ← navegación legible por máquina (objeto con un arreglo topics, abajo)
    └── <topic>.md …    ← un tema enfocado por archivo, ≤ ~24 KB
```

<a id="22-router-skill-largemulti-area-sources"></a>

### 2.2 Habilidad de navegación (fuentes grandes o con varias áreas)

```
<skill-name>/
├── SKILL.md            ← navegación principal: dirige a las subhabilidades siguientes
├── GOTCHA.md
└── <area>/             ← una subhabilidad por área, cada una como habilidad plana completa
    ├── SKILL.md
    ├── GOTCHA.md
    └── references/ …
```

### 2.3 `SKILL.md`

- **Cabecera:** `name` (debe coincidir con el nombre de la carpeta) y una **`description` con amplias condiciones de activación**; contiene _todas_ las señales de «cuándo usarla» (nombre la tarea y las frases, contextos y tipos de archivo concretos que deberían invocarla, incluidos los casos en que el usuario nunca diga su nombre). La descripción activa la habilidad; los agentes las activan menos de lo necesario, por lo que debería ser deliberadamente insistente.



- **Secciones del cuerpo** (breves; la profundidad reside en `references/`): `# Title`; `## When to use this`; `## Workflow` (plana) o `## Task router` / `## Routes` (navegación); `## Gotchas` → apunta al archivo hermano `GOTCHA.md`; `## References`; `## Source`; `## Verification`.



### 2.4 `GOTCHA.md`

Archivo hermano con fallos recurrentes y las acciones alternativas: diferencias de versión, uso exacto de identificadores, advertencias de formato y dónde buscar con grep. Léalo junto con `SKILL.md`.


<a id="25-referencestopicsjson-object-with-a-topics-array"></a>

### 2.5 `references/topics.json` (objeto con un arreglo `topics`)

```json
{
  "schema_version": 1,
  "topics": [
    {
      "topic": "Display name",
      "file": "references/<file>.md",
      "summary": "One line.",
      "keywords": ["kebab-topic", "section"]
    }
  ]
}
```

<a id="26-right-sizing"></a>

### 2.6 Tamaño adecuado

Cada archivo de referencia tiene **≤ ~24 KB**. Las fuentes demasiado grandes se dividen de forma determinista en los límites de encabezados y líneas vacías; una unidad atómica que no pueda dividirse más (por ejemplo, una tabla grande) se admite como excepción documentada. Ajustar el tamaño permite cargar cada archivo en una sola lectura.



---

<a id="part-3-the-deterministic-pipeline"></a>

## Parte 3: El flujo determinista

```
source → ingest → corpus JSONL → build → finalize → validate
```

Todas las etapas son deterministas y usan Python con la biblioteca estándar más unos pocos ejecutables externos (`curl` y, para PDF, `pdftotext`/`qpdf`); la vía literal no realiza llamadas a LLM por documento. Los scripts residen en `skill-drafting/scripts/`.



<a id="31-corpus-record"></a>

### 3.1 Registro del corpus

Un registro JSONL por fragmento:

```json
{
  "chunk_id": "...",
  "title": "...",
  "source_url": "...",
  "text": "<markdown>",
  "tags": [],
  "subskill": "<optional, router>",
  "section": "<optional>"
}
```

<a id="32-ingest-source--corpus-by-source-type"></a>

### 3.2 Incorporación (fuente → corpus), por tipo de fuente

`skill_builder.py ingest <format>` convierte documentos fuente en un corpus JSONL. Formatos:

- **`ingest mdbook`**: un `print.html` de mdBook (una descarga contiene todo el libro), dividido por capítulos.
- **`ingest html`**: páginas HTML rastreadas o un paquete documental; un fragmento por página (`section` opcional determina la navegación).

- **`ingest rustdoc`**: páginas API producidas por un generador (por ejemplo, rustdoc): extrae la sección de contenido, descarta secciones repetitivas autogeneradas y convierte a Markdown. El selector de contenido, los identificadores de secciones descartadas y la etiqueta de interfaz eliminada son opciones (los valores predeterminados reproducen rustdoc), por lo que el mismo comando sirve para cualquier generador con estructura similar.



- **`ingest pdf`**: PDF de origen digital mediante `pdftotext` (texto) + `qpdf` (esquema y marcadores para la estructura de capítulos); elimina encabezados y pies repetidos y los puntos guía del índice impreso, une palabras cortadas por guion y convierte títulos del esquema en encabezados.



Todos los formatos HTML comparten un conversor determinista HTML→Markdown (encabezados, bloques de código con lenguaje, tablas, listas, enlaces e imágenes como descripciones; omite la interfaz circundante).


<a id="33-build-finalize-validate"></a>

### 3.3 Construcción, finalización y validación

Son subcomandos de `skill_builder.py` (el validador es un script separado):

- **`build`**: ensambla el corpus en archivos de referencia de tamaño adecuado, con particiones equilibradas sobre la propia jerarquía de la fuente; genera `INDEX.md` + `topics.json` y un `SKILL.md` inicial. **Reconoce los delimitadores de código** (un delimitador limpio ` ``` `/`~~~` cambia el estado de código; una línea de contenido que comience casualmente con `~~~`, como un indicador de traceback, no lo hace). El preajuste **`--verbatim`** desactiva la reescritura de enlaces, compactación de tablas, formato de identificadores con acentos graves y prettier; nombra los archivos según el slug de la página y elimina de los títulos visibles los prefijos de orden de 2 o más dígitos; el modo predeterminado genérico mantiene toda la limpieza activada.






- **`finalize`**: reescribe `SKILL.md` con las secciones de referencia y escribe el archivo hermano `GOTCHA.md`, guiado por un pequeño JSON de metadatos por fuente (`name`, `title`, `description`, `when_to_use`, `source_url`, `verbatim`, `gotchas`, `router`, `subskills`). Para habilidades de navegación, finaliza cada subhabilidad. El comando de verificación generado apunta a la ruta propia de la habilidad (y `--validator` reemplaza la ruta del validador); no se supone una copia espejo.




- **`split`**: divide en el lugar cualquier archivo de referencia demasiado grande en los límites de encabezados.
- **`validate_skill_package.py`**: condición de calidad (script separado): `name` == carpeta, descripción con amplias condiciones de activación, secciones obligatorias, `GOTCHA.md` hermano, `topics.json` como objeto con un arreglo `topics` y referencias de archivos que se resuelvan. Las habilidades de navegación se validan con `--package`.



<a id="34-example-verbatim-build"></a>

### 3.4 Ejemplo (construcción literal)

```bash
python skill_builder.py ingest html --manifest m.tsv --src-dir src --skill my-skill --out corpus.jsonl
python skill_builder.py build --records corpus.jsonl --out path/to/my-skill \
    --name my-skill --description "<trigger-rich>" --verbatim --verify
python skill_builder.py finalize --skill path/to/my-skill --meta meta/my-skill.json
python validate_skill_package.py path/to/my-skill        # routers: --package
```

---

<a id="part-4-maintaining-already-shipped-skills-in-place-no-re-render"></a>

## Parte 4: Mantener habilidades ya distribuidas (en el lugar, sin volver a generarlas)

El corpus fuente de una habilidad distribuida suele haber desaparecido y su `SKILL.md` a menudo está **escrito a mano y personalizado**. Por eso esas habilidades **no se vuelven a generar** desde el corpus. En su lugar, una pasada de mantenimiento modifica directamente los artefactos _construidos_:



- regenerar los archivos **generados** `INDEX.md` / `topics.json` examinando `references/*.md`, solo donde haya cambiado el conjunto de archivos (mínimos cambios innecesarios);

- dividir los archivos demasiado grandes en el lugar;
- validar;
- **dejar intactos los `SKILL.md` / `GOTCHA.md` personalizados.**

Las mismas operaciones de referencia (división por tamaño y generación de INDEX/topics) se comparten entre el constructor de habilidades nuevas y la herramienta de mantenimiento de habilidades existentes: un concepto con dos formas de entrega.


<a id="mirror-discipline"></a>

### Disciplina de copias espejo

Las habilidades tienen copias espejo en `.agents/skills/<s>` (Codex/Open Agent) y `.claude/skills/<s>` (Claude). Todo cambio se aplica a **ambas** y se verifica que sean idénticas (`diff -rq`).


---

<a id="part-5-quality-gates"></a>

## Parte 5: Condiciones de calidad

- `skill_builder.py build --verify`: cantidad de archivos, distribución de tamaños y comprobaciones de imágenes sin procesar, enlaces relativos residuales y HTML en la prosa.

- `validate_skill_package.py`: conformidad estructural con el estándar de referencia (PASS/FAIL).
- Revisión puntual: un archivo de referencia se lee correctamente (entidades y código intactos, sin elementos de interfaz ni residuos de página).
- Paridad de copias: `.agents` y `.claude` idénticos.

---

<a id="part-6-roadmap"></a>

## Parte 6: Hoja de ruta

<a id="implemented"></a>

### Implementado

- **Enlaces cruzados internos**: convierten el catálogo plano en una red navegable (mejora de navegación y eficiencia, no de clasificación). Durante la construcción, el generador resuelve los enlaces internos hacia archivos locales (`RESOLVE_REFS`, activado por defecto). En el mantenimiento, `skill_builder.py maintain --cross-link` agrega conservadoramente un pie `## See also` a cada referencia (coincidencias de nombres distintivos de temas; se excluyen archivos ya enlazados). Los enlaces en línea más elaborados o seleccionados y una columna `Related` por archivo en `INDEX.md` quedan para una pasada posterior.





- **Análisis de enlaces y contenido**: `skill_builder.py lint` (en `skill-drafting/scripts/`, de modo que se distribuye con el repositorio) comprueba de solo lectura enlaces locales rotos y divergencias entre INDEX y topics. Cada usuario lo ejecuta para producir un informe en `lint/<skill>.md`, que es **local e ignorado por git** (por usuario; nunca se incorpora al repositorio ni se distribuye dentro de una habilidad); también imprime un resumen PASS/FAIL. Las comprobaciones de huérfanos y términos de navegación quedan como mejora posterior.



- **Índice maestro**: `kaizen.py manage skills rebuild` agrupa las habilidades de una raíz en un `INDEX.md` superior con nombres, descripciones de activación, relaciones y un mapa de entidades. Los términos temáticos se derivan de `references/topics.json` o de los nombres de las habilidades subordinadas. Los agentes usan las descripciones para activar habilidades y el catálogo para descubrirlas y auditarlas.






<a id="planned"></a>

### Planificado

- **Síntesis jerarquizada de varias fuentes**: para dominios superpuestos, sintetizar páginas de entidades o conceptos desde varias fuentes (por ejemplo, documentación oficial enriquecida con extracción de transcripciones de video y capturas), con **procedencia por niveles** (oficial > documentación > transcripción > OCR de captura); ante conflictos, prevalece el nivel superior y se señala el conflicto, y cada afirmación sintetizada enlaza su fuente. El costo de incorporación ocurre una sola vez; la síntesis nunca reemplaza la referencia autoritativa.





---

<a id="appendix-scripts"></a>

## Apéndice: Scripts

Todos residen en `skill-drafting/scripts/` (con copias espejo en `.agents` y `.claude`). El flujo usa un script, `skill_builder.py`, con un subcomando por etapa; el validador y las herramientas de uso permanecen separados:


| Herramienta o subcomando | Función |
| ------------------------------------------------------ | ------------------------------------------------------------------------------------------ |
| `skill_builder.py ingest {mdbook\|html\|rustdoc\|pdf}` | Fuente → corpus JSONL, por tipo de fuente (conversor compartido HTML → Markdown). |
| `skill_builder.py build` | Corpus → referencias de tamaño adecuado + INDEX/topics + SKILL.md inicial (preajuste `--verbatim`). |
| `skill_builder.py finalize` | `SKILL.md` de referencia + `GOTCHA.md` a partir de metadatos JSON por fuente. |
| `skill_builder.py split` | División en el lugar de archivos demasiado grandes en límites de encabezados. |
| `skill_builder.py maintain` | Mantenimiento de referencia en el lugar de una habilidad construida (auditoría, división y enlaces cruzados). |
| `skill_builder.py lint` | Comprobación de solo lectura de enlaces y contenido; escribe un informe en `lint/<skill>.md`. |
| `skill_builder.py index` | `INDEX.md` maestro entre habilidades (catálogo, mapa de entidad → habilidad y relaciones); inicialización de `covers:`. |
| `validate_skill_package.py` | Validador del estándar de referencia (`--package` para navegación); script separado. |
