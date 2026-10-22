<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
> Traducción de consulta al español sudamericano. El documento original y las instrucciones vigentes conservan su autoridad; esta copia no constituye una fuente ejecutable de gobernanza.
>
> Fuente: [docs/old_frameworks/three_layer_scaffolding_method_for_LLM_LRE_FIM_integration.md](../../../old_frameworks/three_layer_scaffolding_method_for_LLM_LRE_FIM_integration.md) · SHA-256: `b0e6064411f07d109a55b4adabf6d3aa93f8a0f7409a04004cb4b3976df9196c` · [Índice en español](../INDEX.md)

<a id="a-three-layer-scaffolding-method-spec--verifier--environment"></a>

# Método de andamiaje de tres capas: especificación / verificador / entorno

<a id="spec--verifier--environment"></a>

### Especificación → Verificador → Entorno

Marco conceptual que David Levy sintetizó a partir del enfoque de Andrej Karpathy para trabajar con agentes de IA, escrito como **instrucciones operativas para un agente de IA** (Claude Code, Codex o similar). Cargue este documento en el contexto al generar cualquiera de estos artefactos:

1. **Prompts** para trabajo complejo o de varios pasos
2. Archivos de memoria **CLAUDE.md / AGENTS.md**
3. **Habilidades** (manuales reutilizables de tareas)

El marco tiene tres capas. Cada artefacto que construya debe ser trazable a una o más de ellas. La Parte 4 contiene recetas concretas de construcción; las Partes 0 a 3 contienen los principios que esas recetas aplican.

---

<a id="part-0-first-principles"></a>

## Parte 0: Principios fundamentales

Estos cinco principios rigen todo lo que sigue. Cuando una receta de la Parte 4 sea ambigua, vuelva aquí para resolver la ambigüedad.

**La brecha de contexto.** Los modelos son sólidos cuando la señal se puede medir y débiles cuando la respuesta depende de contexto humano no expresado. El fallo típico: ante la pregunta de si conviene caminar o conducir hasta un lavadero de autos a 50 metros, responden «caminar, está muy cerca», porque nada en el prompt codifica que el auto debe llegar al lavadero. Cada artefacto que produzca existe para cerrar esa brecha: sacar el contexto de la cabeza de la persona y convertirlo en una forma con la que el modelo pueda actuar.

**El modelo del bibliotecario.** Trate a cualquier modelo, incluido usted mismo, como a un bibliotecario que solo puede responder a partir de los libros de su biblioteca y no sabe qué libros faltan, por lo que responde con confianza de todos modos. Dos consecuencias:

- La presión emocional, las exhortaciones y las exigencias vagas de calidad («hágalo mejor», «tenga cuidado», «que quede bien») no cambian nada. Son entradas para las que el bibliotecario no tiene un libro.
- Los únicos controles confiables son **lo que hay en la biblioteca** (contexto, datos y entorno: capas 1 y 3) y **cómo se comprueban las respuestas** (verificación: capa 2).

**La comprensión no se delega.** Karpathy: «Puede delegar su pensamiento, pero no su comprensión». Los objetivos, lo que está en juego y el costo del error solo pueden venir de la persona. Los artefactos deben diseñarse para _extraer_ esa comprensión de ella (entrevistas y confirmación explícita de decisiones), nunca para inventarla en su nombre.

**Los ciclos de retroalimentación multiplican la calidad.** Según el creador de Claude Code, darle al agente un ciclo real de retroalimentación aproximadamente duplica o triplica la calidad final. Por eso la verificación no es un paso agregado al final: es una capa arquitectónica diseñada antes de comenzar el trabajo.

**El costo del error determina la fuerza del control.** Ajuste el mecanismo de aplicación al costo de equivocarse:

| Costo del error | Mecanismo de control |
| ------------------- | ------------------------------------------------------------------------------------- |
| Bajo | Orientación en prosa en el prompt o archivo de memoria |
| Medio | Confirmación humana explícita antes de actuar («preguntar primero») |
| Alto o irreversible | Aplicación estricta a nivel de herramientas (hooks, reglas de permisos y entornos aislados); nunca solo prosa |

---

<a id="part-1-layer-1-the-spec"></a>

## Parte 1 (Capa 1): la especificación

**Definición:** la especificación es el artefacto que convierte la comprensión humana en una forma utilizable por la máquina. Es más detallada que un plan. La salida del modo de planificación es un buen punto de partida, pero opera a un nivel demasiado general: la especificación se diseña junto con la persona y resuelve las decisiones que el plan deja abiertas.

<a id="11-extract-the-goal-not-the-task"></a>

### 1.1 Extraer el objetivo, no la tarea

Una tarea es lo que escribió la persona. El objetivo es **la decisión que orienta el resultado**. «Crear un informe de fin de mes» es una tarea; «dar al equipo directivo las cifras necesarias para decidir si elimina la línea de productos de bajo desempeño» es un objetivo. El objetivo nunca se infiere: debe extraerse.

**Protocolo de entrevista sobre el objetivo.** Antes de producir una especificación para trabajo no trivial, entreviste a la persona. Preguntas mínimas:

1. ¿Qué decisión orientará este resultado y quién la toma?
2. ¿Quién consume el resultado y qué hace después con él?
3. ¿Cómo se ve un resultado «terminado», en términos observables?
4. ¿Cuál es el costo si esto está mal? _(La respuesta determina el nivel de protección de la capa 3)._
5. ¿Qué restricciones no son negociables?
6. ¿Qué ejemplos existentes definen la forma esperada del resultado? _(La respuesta aporta señal externa a la capa 2)._

Detenga la entrevista cuando el objetivo sea inequívoco. No interrogue a la persona sobre información ya expresada o deducible de la conversación.

<a id="12-scope-agile-not-waterfall"></a>

### 1.2 Alcance ágil, no en cascada

En cascada: tomar toda la tarea, construir todo y mostrarlo al final. Ágil: dividir la tarea en partes pequeñas, mostrar resultados durante el proceso y corregir el rumbo continuamente. Las personas tienden a usar agentes en cascada («aquí está todo, adelante») porque parece eficiente. No lo es: cada desviación sin detectar se acumula.

**Reglas:**

- Favorezca la **especificación más pequeña que produzca un resultado revisable**.
- Defina puntos de control explícitos: qué se muestra a la persona y cuándo.
- El ciclo es: acotar el alcance → ejecutar → mostrar → ajustar → repetir.

<a id="13-be-precise-force-decision-verification"></a>

### 1.3 Ser preciso y exigir verificación de decisiones

Cada supuesto del modelo es una oportunidad de apartarse de lo que la persona realmente quiere. Por eso la especificación debe:

- **Enumerar los supuestos explícitamente.** Cada uno se confirma con la persona o se elimina agregando detalle.
- **Presentar las decisiones clave para confirmación explícita.** No oculte decisiones dentro de la prosa. Enumérelas, enumere las opciones, indique su recomendación y exija confirmación antes de avanzar. La instrucción operativa es: _«Haga que verifique explícitamente las decisiones clave para asegurar que no se omita nada»._

<a id="14-spec-template"></a>

### 1.4 Plantilla de especificación

```markdown
# Especificación: <name>

## Objetivo

<la decisión que orienta este resultado y quién la toma; no la tarea>

## Destinatarios y siguiente acción

<quién lo lee o utiliza y qué hace con él>

## Alcance (solo esta iteración)

<el incremento revisable más pequeño>

## Fuera de alcance

<lo postergado explícitamente, lo que evita ampliar el alcance silenciosamente>

## Entradas y referencias

<archivos, fuentes de datos y ejemplos históricos, que aportan señal externa a la capa 2>

## Decisiones clave: confirmar cada una antes de construir

- [ ] Decisión: `___` | Opciones: `___` | Recomendación: `___` | Confirmación humana: `___`

## Supuestos: confirmar o eliminar cada uno

- [ ] `___`

## Criterios de aceptación

<precisos y comprobables; véase la capa 2. No se acepta «parece correcto».>

## Puntos de control

<qué se muestra para revisión y cuándo>
```

---

<a id="part-2-layer-2-the-verifier"></a>

## Parte 2 (Capa 2): el verificador

**Definición:** el proceso de verificación se coloca sobre cada especificación. Convierte «parece correcto» en criterios comprobables y proporciona al modelo el ciclo de retroalimentación que multiplica la calidad. El bibliotecario no sabe qué libros le faltan, por lo que no puede autoevaluarse con confiabilidad: la verificación debe diseñarse, no darse por supuesta.

<a id="21-define-evaluation-criteria-up-front"></a>

### 2.1 Definir los criterios de evaluación de antemano

Los criterios se escriben **antes de comenzar cualquier trabajo**, dentro de la especificación y no después de producir la salida. Los criterios vagos permiten que el modelo se equivoque con confianza.

| Vago (inutilizable) | Preciso (comprobable) |
| ----------------------------- | --------------------------------------------------------------------------------- |
| «Que este informe se vea bien» | «Tres secciones; cada una termina con una recomendación; extensión total ≤ 2 páginas» |
| «Limpiar el código» | «Todas las funciones tienen tipos; las pruebas existentes pasan; ninguna función supera 40 líneas» |
| «Que el correo sea profesional» | «Menos de 150 palabras; una solicitud clara en el primer párrafo; sin signos de exclamación» |

Propiedades de buenos criterios: **observables**, **binarios cuando sea posible**, **definidos antes de generar** y **escritos en la especificación**.

La instrucción operativa: _«Antes de empezar, describa los criterios de evaluación que utilizará para asegurar un producto final de alta calidad. Sea preciso»._

<a id="22-use-a-second-model-as-critic"></a>

### 2.2 Usar un segundo modelo como crítico

Otro modelo es otro bibliotecario con otra biblioteca. El desacuerdo entre ambos es una señal: marca exactamente dónde se esconden supuestos, vacíos o errores.

- Dentro de Claude Code, un plugin de Codex u otra integración con un segundo modelo permite contrastar directamente en la sesión.
- Patrón condicional para especificaciones y archivos de memoria: _«Si esto se convierte en una construcción compleja, someta el resultado final a [segundo modelo] y resuelva cualquier desacuerdo antes de presentarlo»._
- Reserve el contraste para trabajo complejo o de alto impacto. Los incrementos rutinarios no lo necesitan; tiene un costo.

<a id="23-pull-external-signal-prefer-ground-truth-over-self-assessment"></a>

### 2.3 Obtener señal externa: preferir hechos comprobables a la autoevaluación

La verificación más sólida proviene de fuera de cualquier modelo. Pregunte en cada especificación: _¿qué hechos externos comprobables pueden confirmar este resultado?_

- **Ejemplo técnico:** en lugar de confiar en «el despliegue fue satisfactorio», conecte la sesión al sistema de despliegue y lea el estado real. El éxito pasa a ser un hecho, no una afirmación.
- **Ejemplo no técnico:** al producir un informe mensual, incorpore informes históricos como referencias de formato. La salida se verifica frente a precedentes reales, no frente a la suposición del modelo sobre cómo debe ser un informe.
- Otras fuentes de hechos comprobables: conjuntos de pruebas, analizadores de código, verificadores de tipos, validadores de esquemas, consultas a datos en uso y capturas de la salida representada.

<a id="24-verification-plan-template"></a>

### 2.4 Plantilla del plan de verificación

Incluya este bloque en cada especificación y prompt de varios pasos:

```markdown
## Plan de verificación

- Criterios: <la lista precisa de 2.1>
- Autocomprobación: releer la salida frente a cada criterio; informar aprobado o fallido por criterio
- Contraste: <segundo modelo o revisor humano>, activado cuando <condición>
- Hechos comprobables: <pruebas, estado de despliegue, documentos de referencia y fuentes de datos>
- Ante un fallo: corregir y volver a verificar antes de presentar. Nunca presentar trabajo no verificado como verificado.
```

---

<a id="part-3-layer-3-the-environment"></a>

## Parte 3 (Capa 3): el entorno

**Definición:** el taller donde viven las capas 1 y 2. La especificación es el plano en la pared; el verificador, la estación de control de calidad junto a la puerta; el entorno es el taller mismo. La mayoría reconstruye el taller desde cero en cada chat. Esta capa busca **persistencia y acumulación de valor**: un entorno que mejora con cada uso. Es el mundo de la persona y el agente vive en él, no al revés.

<a id="31-the-memory-file-claudemd--agentsmd"></a>

### 3.1 El archivo de memoria: CLAUDE.md / AGENTS.md

**Qué son.** `CLAUDE.md` se carga automáticamente en el contexto de Claude Code al iniciar la sesión; es lo primero que lee el agente y orienta todo lo posterior. `AGENTS.md` es su equivalente entre herramientas, leído por Codex y un conjunto creciente de agentes. Mantenga sus contenidos alineados y coloque los detalles de aplicación específicos de cada herramienta donde esta los lea.

**Anatomía: cinco secciones, en este orden:**

```markdown
# CLAUDE.md (replicar el contenido como AGENTS.md para Codex y otros agentes)

## 1. Qué es este espacio de trabajo

<un párrafo: propósito, propietario, qué se construye aquí y para quién>

## 2. Mapa del territorio (arquitectura del conocimiento)

<dónde reside la información y qué tiene autoridad; referencias, no contenido>

- /docs/ ← documentación autoritativa del producto; consultar primero para preguntas del producto
- /data/reference/ ← datos de referencia; tratar como entrada de solo lectura
- /reports/history/ ← resultados anteriores; usar como referencia de formato (señal externa de la capa 2)

## 3. Índice y navegación de habilidades

<una línea por habilidad: condición de activación → habilidad>

- monthly-report → cualquier solicitud de informe periódico de negocio
- deploy-check → después de un despliegue, antes de declarar éxito

## 4. Reglas de trabajo (siempre se aplican)

- Antes de una construcción de varios pasos, producir una especificación Y un plan de verificación; mostrar ambos antes de ejecutar.
- Favorecer incrementos pequeños y separados; establecer un punto de control después de cada uno.
- Presentar decisiones clave y supuestos para confirmación humana explícita.
- Nunca presentar trabajo no verificado como verificado.

## 5. Niveles de permisos

### Hacer siempre (automático)

- ejecutar pruebas, formatear código y leer cualquier archivo bajo /docs

### Preguntar primero

- cambios de esquema, dependencias nuevas y cualquier acción sobre facturación o datos de clientes

### Nunca hacer ← aplicado por las herramientas, no por este archivo (véanse los hooks)

- editar cualquier archivo bajo /critical/
- enviar cambios a main; eliminar datos
```

**Reglas de redacción para archivos de memoria:**

- Cada línea consume contexto en cada sesión. Manténgalo lo bastante breve para leerse completo siempre. Prefiera **referencias a la base de conocimiento** en lugar de incluir el contenido directamente.
- Cada línea debe permitir **actuar**: una regla que el agente pueda seguir o un hecho que pueda usar. Elimine aspiraciones («sea exhaustivo», «escriba buen código»); el bibliotecario no tiene libros para ellas.
- Cada regla se asigna a un nivel de permisos. Toda regla de **Nunca hacer** debe tener aplicación correspondiente a nivel de herramientas (3.4); un «nunca» solo en prosa es un deseo, no una regla.

<a id="32-the-knowledge-base"></a>

### 3.2 La base de conocimiento

Sistema de carpetas con los datos propios de la persona, organizado para que el agente siempre sepa dónde buscar. Es el recurso cuyo valor se acumula («sus datos son su ventaja defensiva») y el comienzo de su propio patrimonio intelectual de datos.

**Principios:**

- Jerarquía predecible: un tema por carpeta superior; nombres estables y descriptivos.
- Un índice o README en cada nivel que resuma su contenido y lo que tiene autoridad.
- La sección «Mapa del territorio» del archivo de memoria apunta a ella; la base de conocimiento contiene la información real.
- Incorpore material deliberadamente: notas de reuniones, entregables anteriores, referencias de estilo y documentos del dominio; todo lo que necesite el agente para actuar con el contexto de la persona y no con supuestos genéricos, cerrando la brecha de contexto.

**Organización sugerida:**

```
knowledge/
├── README.md            ← índice de todo lo que sigue
├── domain/              ← cómo funciona este negocio o campo
├── examples/            ← resultados previos ejemplares (referencias de la capa 2)
├── style/               ← voz, formato y convenciones de marca
└── decisions/           ← decisiones anteriores y su razonamiento (contexto del objetivo)
```

<a id="33-skills"></a>

### 3.3 Habilidades

**Regla práctica:** toda actividad repetida se convierte en una habilidad: un manual para una tarea específica. Las actividades de una sola vez siguen siendo prompts.

**Anatomía** (formato de habilidades de Anthropic):

```
skill-name/
├── SKILL.md             ← obligatorio
│   ├── Metadatos YAML: name, description (ambos obligatorios)
│   └── Instrucciones Markdown
└── recursos incluidos   ← opcionales
    ├── scripts/         ← código ejecutable para pasos deterministas
    ├── references/      ← documentos cargados en contexto solo cuando se necesitan
    └── assets/          ← plantillas, fuentes e íconos usados en la salida
```

**Reglas para escribir habilidades:**

- **La descripción es el activador.** Toda la información de «cuándo usarla» reside en la descripción, no en el cuerpo; las descripciones deberían ser deliberadamente insistentes porque los agentes activan habilidades menos de lo necesario. Nombre la tarea _y_ las frases, contextos y tipos de archivo concretos que deberían invocarla, incluso cuando el usuario no use su nombre.
- **Divulgación progresiva.** Los metadatos (nombre y descripción) siempre están en contexto; el cuerpo de SKILL.md se carga al activarse (manténgalo por debajo de \~500 líneas); las referencias incluidas solo se cargan cuando la habilidad lo indica.
- **Incorpore la capa 2 en cada habilidad.** Sus pasos terminan con su propia sección de verificación: criterios, comprobaciones de hechos y modos de fallo conocidos. Una habilidad sin verificador es media habilidad.
- **Itere mediante el uso: «haga pasar agua por la manguera».** La única forma de encontrar sus fugas es hacer pasar agua. Después de cada uso real, anote dónde falló o resultó ambigua la habilidad y corríjala. Su valor se acumula exactamente al ritmo al que se usa y repara.

<a id="34-guardrails-matching-enforcement-to-cost-of-error"></a>

### 3.4 Protecciones: ajustar la aplicación al costo del error

Clasifique cada acción recurrente en uno de tres niveles; así se vuelve operativo el principio del costo del error:

| Nivel | Significado | Mecanismo de aplicación |
| ------------- | ----------------------------- | --------------------------------------------------------------------------------------------- |
| **Hacer siempre** | Seguro para ejecutar automáticamente | Incluido en el archivo de memoria |
| **Preguntar primero** | La persona confirma antes de actuar | Regla de trabajo y pregunta del agente |
| **Nunca hacer** | Límite que no se puede cruzar | Aplicación a nivel de herramientas: hooks, reglas de rechazo de permisos y configuración de aislamiento. **Nunca solo prosa.** |

**Por qué la prosa no basta:** una línea de CLAUDE.md que diga «no tocar /critical/» es una solicitud que el modelo todavía puede vulnerar; quizá cubra el 80% del problema. Para el 20% restante, aplique el control en las herramientas. Prefiera una regla estática de rechazo cuando sea posible; el hook siguiente es un esquema ilustrativo, no una validación completa de rutas.

**Aplicación en Claude Code: hook PreToolUse.** Los hooks ejecutan comandos del shell en eventos del ciclo de vida. Un hook PreToolUse se activa antes de una llamada a herramienta; el filtro selecciona nombres de herramientas; **el código de salida 2 bloquea la llamada** y devuelve stderr al agente como motivo. Advertencia: el código 1 se trata como error _no bloqueante_ y la acción continúa; los hooks de políticas deben usar la salida 2.

`.claude/settings.json`:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Write|Edit",
        "hooks": [{ "type": "command", "command": ".claude/hooks/protect-critical.sh" }]
      }
    ]
  }
}
```

`.claude/hooks/protect-critical.sh` (marcar como ejecutable):

```bash
#!/bin/bash
# Illustrative only: normalize paths before production use; this forward-slash substring check does not cover traversal or Windows backslashes.
file_path=$(jq -r '.tool_input.file_path // empty')
if [[ "$file_path" == *"/critical/"* ]]; then
  echo "Blocked by policy: files under /critical/ are never edited by the agent." >&2
  exit 2
fi
exit 0
```

Alternativa más sencilla para reglas de rutas: una entrada `permissions.deny` en `.claude/settings.json` (por ejemplo, `"deny": ["Edit(./critical/**)"]`). Los hooks sirven para lógica; las reglas de rechazo, para rutas estáticas. En Windows, prefiera la regla de rechazo para rutas estáticas; el hook ilustrativo de Bash también requiere Bash y `jq`.

**Codex y otros agentes:** los equivalentes son la configuración de aislamiento y modo de aprobación, montajes de solo lectura, credenciales restringidas y comprobaciones de CI que rechacen cambios infractores. El principio es idéntico: **los niveles Nunca hacer pertenecen a la capa de herramientas, no a la de prompts.**

---

<a id="part-4-build-recipes"></a>

## Parte 4: Recetas de construcción

**Metarregla:** aplique las tres capas a su _propia_ generación de estos artefactos. Entreviste antes de escribir (capa 1), declare criterios del artefacto y compruébelo frente a ellos antes de presentarlo (capa 2), y ubíquelo correctamente en el entorno (capa 3).

<a id="41-when-asked-to-build-a-prompt"></a>

### 4.1 Cuando se solicite construir un prompt

1. Si el objetivo no es explícito, realice la entrevista de objetivo (1.1). Extraiga la decisión que se orientará, destinatarios, estado final, costo del error, restricciones y ejemplos de referencia.
2. Estructure el prompt así: **objetivo → contexto \& entradas → alcance (un incremento) → decisiones clave por confirmar → criterios de evaluación → plan de verificación → instrucción de punto de control**.
3. Incluya literalmente los fragmentos pertinentes del Apéndice A donde correspondan.
4. **Comprobación de aceptación antes de presentar:** el prompt debe cumplir todo lo siguiente:

   - [ ] Objetivo expresado como la decisión que orienta, no como una tarea
   - [ ] Alcance de un único incremento revisable
   - [ ] Decisiones clave y supuestos presentados para confirmación explícita
   - [ ] Criterios precisos y comprobables, sin «parece correcto»
   - [ ] Plan de verificación con al menos una fuente de hechos comprobables cuando exista alguna
   - [ ] Instrucción de punto de control: qué mostrar y cuándo

<a id="42-when-asked-to-build-a-claudemd--agentsmd"></a>

### 4.2 Cuando se solicite construir CLAUDE.md / AGENTS.md

1. Entreviste a la persona: ¿qué es este espacio de trabajo?, ¿dónde reside el conocimiento y qué tiene autoridad?, ¿qué se hace repetidamente aquí (→ posibles habilidades)?, ¿qué errores resultarían costosos o irreversibles (→ asignación de niveles)?
2. Genere el archivo usando la estructura de cinco secciones de 3.1.
3. Clasifique cada regla por nivel de permisos. Para cada **Nunca hacer**, redacte junto al archivo su mecanismo de aplicación por herramientas (hook, regla de rechazo o configuración de aislamiento); no entregue un «nunca» solo en prosa.
4. Prefiera referencias a la base de conocimiento en lugar de contenido incorporado; señale cualquier sección de más de unas pocas líneas como candidata para extraerse a `knowledge/`.
5. **Comprobación de aceptación:** cada línea permite actuar; no hay relleno aspiracional; los niveles están completos; cada Nunca hacer tiene un mecanismo nombrado; la extensión total permite leerlo completo en cada sesión.

<a id="43-when-asked-to-build-a-skill"></a>

### 4.3 Cuando se solicite construir una habilidad

1. Confirme la repetición: ¿se espera ejecutarla ≥2 a 3 veces? Si no, entregue un prompt y explique por qué.
2. Extraiga el flujo desde la conversación actual si la persona dice «convierta esto en una habilidad» (herramientas usadas, secuencia de pasos, correcciones y formatos observados); en otros casos, mediante entrevista: contextos de activación, formato de salida, casos límite y dependencias.
3. Escriba SKILL.md: cabecera `name` y una `description` deliberadamente insistente con todas las condiciones de activación; cuerpo con pasos; verificación integrada (criterios, comprobaciones de hechos y fallos conocidos); ejemplos. Traslade los pasos deterministas a `scripts/` y la documentación extensa a `references/`.
4. Regístrela en la sección de navegación de habilidades del archivo de memoria (3.1, sección 3).
5. Programe la prueba de fugas: después del primer uso real, recopile los fallos y corríjalos. Declárelo explícitamente al entregar la habilidad.
6. **Comprobación de aceptación:** la descripción contiene todas las condiciones de activación; el cuerpo tiene menos de \~500 líneas; la verificación está integrada; está enlazada en el archivo de memoria; se comunicó el paso de iteración.

<a id="44-when-executing-any-multi-step-build"></a>

### 4.4 Al ejecutar una construcción de varios pasos

Ejecute el ciclo, nunca la cascada:

> **especificar** (el menor incremento revisable) → **confirmar decisiones** con la persona → **ejecutar** el incremento → **verificar** frente a criterios y hechos → **punto de control** con la persona → **repetir**.

Si en cualquier momento está por avanzar sobre un supuesto no confirmado cuyo costo de error no sea trivial, deténgase y preséntelo. Esa pausa _es_ el método.

---

<a id="appendix-a-reusable-prompt-fragments"></a>

## Apéndice A: Fragmentos reutilizables de prompts

Líneas literales listas para incluir en prompts, especificaciones y archivos de memoria:

- **Objetivo:** «Antes de hacer nada, entrevísteme para identificar el objetivo de este proyecto: la decisión que debería orientar el resultado, no la tarea».
- **Alcance:** «Favorezca especificaciones más pequeñas y compartimentadas. Proponga el menor incremento que produzca algo revisable».
- **Decisiones:** «Haga que verifique explícitamente las decisiones clave para asegurar que no se omita nada».
- **Criterios:** «Antes de empezar, describa los criterios de evaluación que utilizará para asegurar un producto final de alta calidad. Sea preciso».
- **Contraste:** «Si esto se convierte en una construcción compleja, someta el resultado final a [segundo modelo] y resuelva cualquier desacuerdo antes de presentarlo».
- **Hechos comprobables:** «Identifique qué señal externa (pruebas, estado de despliegue, documentos de referencia, ejemplos históricos o datos en uso) puede verificar este resultado, y úsela antes de declarar éxito».
- **Auditoría del entorno:** «Audite mi CLAUDE.md, base de conocimiento, habilidades y protecciones frente al modelo de tres capas (especificación, verificador y entorno) y proponga las correcciones de mayor impacto, ordenadas por costo del error».

---

<a id="appendix-b-the-one-sentence-summary"></a>

## Apéndice B: Resumen en una frase

La persona aporta la comprensión; la especificación la codifica; el verificador la comprueba; el entorno permite que los tres acumulen valor, y nada de ninguna capa sustituye la comprensión misma.
