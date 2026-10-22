<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
> Traducción de consulta al español sudamericano. El documento original y las instrucciones vigentes conservan su autoridad; esta copia no constituye una fuente ejecutable de gobernanza.
>
> Fuente: [docs/KAIZEN_SYSTEM.md](../../KAIZEN_SYSTEM.md) · SHA-256: `cee98d6f5cc037f162c678d2cae64ab2138be9ea61a58d58015b476a15374cae` · [Índice en español](INDEX.md)

<a id="kaizen-system"></a>

# Sistema Kaizen

El Sistema Kaizen es un enfoque de cinco capas para mejorar continuamente los flujos de programación con agentes. Pueden utilizarlo personas, Codex, Claude, modelos locales y flujos de varios agentes. Como un delicioso burrito de 5 capas, siempre querrá volver por más… mejoras.

Una regla mnemotécnica fácil de recordar, porque toda idea, buena o mala, tiene una:

```text
SAVMI = Scope -> ( Adapt -> Verify -> Manage ) -> Improve
```

<a id="1-the-blueprint-of-this-framework"></a>

## 1. Esquema de este marco de trabajo

El trabajo debe seguir `Scope -> ( Adapt -> Verify -> Manage ) -> Improve` en ciclos anidados, como ruedas dentro de otras ruedas; las decisiones explícitas del usuario con intervención humana deben prevalecer sobre la síntesis del modelo.

Los sistemas cíclicos y anidados de productos y servicios necesitan al menos cinco elementos para producir mejoras continuas:

| Capa | Propósito | Resultado principal |
| --- | --- | --- |
| `Scope` | Convertir la intención y la evidencia en planes | Especificaciones iterativas de diseño, supuestos y criterios de aceptación |
| `Adapt` | Cambiar el sistema mediante trabajo acotado | Ejecución, contratos, parches, scripts y artefactos |
| `Verify` | Decidir si el resultado funciona | Decisión de continuar o detenerse, pruebas y hallazgos estructurados |
| `Manage` | Mantener utilizables los datos del trabajo | Registros, hashes, fuentes fijadas, informes y políticas |
| `Improve` | Decidir qué mejorar a continuación | Retrospectiva, prioridades del siguiente ciclo y trabajo promovido |

El Sistema Kaizen separa las responsabilidades:

- Las personas controlan y aportan la intención.
- Los agentes controlan la síntesis y la adaptación de la intención humana.
- Los scripts controlan la estructura y el trabajo repetitivo.
- La verificación controla la aceptación y la confirmación del cumplimiento de los estándares.
- La gestión controla la memoria, las políticas, el monitoreo adicional, etc.
- Las retrospectivas, revisiones de impacto en la práctica (IRL), estudios de caso, laboratorios, etc., se realizan después de gestionar el trabajo completado, dentro de un conjunto de trabajo orientado a la mejora.

En SAVMI, las tareas siguen un ciclo anidado y ordenado: definir el objetivo, realizar el cambio, verificarlo, registrar lo ocurrido y descubrir cómo mejorar el proceso antes de continuar. El cambio, la verificación y la gestión se repiten hasta completar o abandonar las tareas acotadas.

La autoridad de la evidencia se aplica en todo el sistema. El código fuente, las especificaciones, la documentación oficial, las salidas de pruebas, los registros, los hashes de artefactos y las decisiones explícitas del usuario tienen prioridad sobre resúmenes, referencias generadas y síntesis del modelo. Las referencias compiladas son capas operativas útiles; cuando contradigan la evidencia, vuelva a ella y registre la corrección.

## 2. Scope

Antes de adaptar, `Scope` debe convertir la intención y la evidencia actuales en una especificación iterativa de diseño acotada, con objetivos claros, supuestos explícitos y criterios de aceptación verificables.

Scope es la capa de planificación y descubrimiento. Allí el sistema aprende qué importa antes de intentar cambiar algo.

Scope incluye:

- investigación basada en evidencia sobre el proyecto actual y las futuras especificaciones de diseño;
- entrevistas detalladas con intervención humana que aclaren prioridades y compromisos;
- supuestos y la forma de ponerlos a prueba;
- límites del incremento actual;
- criterios de aceptación verificables;
- una **Especificación Iterativa de Diseño** compacta.

Cuando la capa de alcance necesite material externo, como especificaciones, PDF, manuales, estándares o referencias web, incorpórelo por una vía administrada. Cada fuente externa se convierte en un artefacto fijado a su origen, con hash de contenido, nivel de procedencia y método de extracción registrado; así, los ciclos posteriores reabren datos consistentes en lugar de obtener datos posiblemente modificados sin una referencia con la cual compararlos.

Mejore la Especificación Iterativa de Diseño acotada hasta que esté lista para ejecutarse en el ciclo de adaptación. Para trabajos sustanciales, el agente debería hacer suficientes preguntas enfocadas para eliminar ambigüedades riesgosas. Para trabajos pequeños, unas pocas frases pueden bastar, pero siguen siendo necesarios objetivos claros y formas medibles de saber si el resultado funcionó.

Los puntos de decisión y aprobación con intervención humana evitan desviaciones silenciosas del agente. Si nueva evidencia modifica el alcance, riesgo, costo, estructura de datos, postura de seguridad, comportamiento visible para el usuario o criterios de aceptación, pause la adaptación, vuelva al ciclo acotado de alcance y encuentre las mejores soluciones antes de continuar.

Los ciclos futuros no son el lugar para postergar preguntas de alcance. Todo lo que pueda preguntarse y responderse durante el proceso acotado de alcance pertenece a esa capa.

## 3. Adapt

`Adapt` debe ejecutar únicamente dentro del alcance aprobado, mediante incrementos acotados y adaptativos.

Adapt es la capa de cambio. Convierte especificaciones de diseño aprobadas y acotadas en ejecución adaptativa. Que nuestras tiendas favoritas de Toys R Us no se hayan adaptado no significa que usted tampoco deba hacerlo. El cambio es inevitable; mantenga la flexibilidad necesaria para adoptar enfoques adaptativos que cumplan el alcance.

Adapt aborda explícitamente los problemas, desafíos y observaciones descubiertos: lo desconocido y lo que ni siquiera se sabía que era desconocido durante la ejecución del trabajo acotado.

Adapt incluye:

- un contrato de ejecución para trabajo sustancial;
- efectos permitidos y prohibidos;
- capacidades, herramientas y credenciales protegidas necesarias;
- contratos de salida y notas para revertir cambios;
- seguimiento consistente del flujo mediante un libro de registro;
- incrementos pequeños de implementación;
- planificación de revisiones adaptativas cuando cambie la evidencia.

El contrato de ejecución impide que los agentes conviertan una solicitud limitada en trabajo amplio y descontrolado. Debería definir qué puede leerse y escribirse, qué comandos pueden ejecutarse, qué acceso de red se permite, qué salidas deben existir y qué estados terminales son posibles. El entorno debería aplicar estos procesos de forma determinista para que los modelos de IA no puedan vulnerar los contratos de ejecución.

Las capacidades necesitan límites. Toda herramienta, script, habilidad, agente, servidor MCP o pasarela debería tener un contrato comprensible sobre qué puede leer, escribir, invocar y devolver; qué credenciales o aprobaciones requiere; qué esquemas acepta o emite; y qué evidencia prueba que se comportó correctamente.

El trabajo determinista debería trasladarse a scripts de código mantenibles. Los agentes no deberían gastar contexto recordando reglas de nombres de archivos, comandos de formato, rutas de informes, transiciones de esquemas o mecánicas del registro cuando un script puede hacerlo con repetibilidad exacta. Esto ahorra una cantidad sustancial de tokens con el tiempo y reduce las desviaciones inherentes a los agentes.

Un sistema de registro es la cronología duradera del trabajo. Registra decisiones, planes adaptados, comandos ejecutados, artefactos modificados, resultados de verificación, fallos y notas de traspaso para que personas y agentes retomen desde la evidencia, en lugar de reconstruir lo sucedido a partir de un chat. Ahorrar ventana de contexto es ahorrar tokens. La capa de adaptación de este marco espera un sistema de registro y divulgación progresiva para optimizar los tokens.

## 4. Verify

`Verify` debe decidir, con base en evidencia, si se continúa o se detiene, dando preferencia a la evidencia determinista cuando sea posible; debe realizar revisiones de código estructuradas durante la sesión, y la síntesis basada en juicio debe citar evidencia y producir hallazgos que indiquen acciones concretas.

Verify es la capa de aceptación. Responde la pregunta operativa:

```text
¿Este trabajo puede continuar: sí o no?
```

Use primero evidencia determinista siempre que sea posible:

- pruebas;
- analizadores de código y formateadores;
- comprobaciones de tipos;
- validadores de esquemas;
- capturas de pantalla de la representación final;
- salidas de comandos;
- hashes de artefactos;
- fijación de fuentes.

Use auditoría con intervención humana o síntesis de LLM cuando la cuestión de calidad requiera criterio, como mantenibilidad, adecuación arquitectónica, separación de límites, revisión de código o claridad para el usuario. Las revisiones basadas en síntesis de modelos de IA también deben citar evidencia y producir hallazgos que indiquen acciones concretas.

La persistencia estructurada forma parte de la aceptación. Un registro duradero debería cumplir un contrato de esquema antes de escribirse: campos requeridos presentes, ningún campo inventado y vocabularios controlados respetados. Los mismos contratos pueden orientar a un modelo local bajo su control para emitir estructuras válidas durante la generación, y detectan registros malformados de cualquier modelo antes de escribirlos. Pero recuerde que un registro perfectamente válido puede estar equivocado. La estructura es una condición previa de la persistencia, no un sustituto de la evidencia.

Los registros de verificación deberían incluir:

- resultado de continuar o detenerse;
- estado estructurado;
- ubicaciones de evidencia;
- hallazgos ordenados;
- soluciones propuestas;
- etiquetas de gravedad, alcance y posibilidad de actuar;
- metadatos de comandos;
- enlaces y hashes de artefactos cuando resulte práctico.

Algunas etiquetas de estado útiles que podría incluir:

- `VERIFIED_ACCEPTABLE`
- `ACCEPTABLE_WITH_CONCERNS`
- `NEEDS_HUMAN_DECISION`
- `STRUCTURAL_REWORK_RECOMMENDED`
- `VERIFICATION_FAILED`

## 5. Manage

`Manage` debe conservar el estado duradero del trabajo en el plano de datos administrado, mediante interfaces deterministas para validar escrituras y recuperar contexto acotado.

Manage es la capa de operaciones duraderas. Es la parte que muchos enfoques de programación con agentes subestiman: registros, políticas, pruebas, higiene del contexto, gestión de datos y recuperación.

El plano de datos de la gestión mejora la eficiencia de la automatización. El proceso guarda lo sucedido, lo almacena de forma estructurada, por ejemplo en una base de datos, y lo pone a disposición de ciclos posteriores mediante una recuperación sencilla y sin errores. Mantenga los registros duraderos accesibles por su identidad y el contexto con un tamaño adecuado, cercano a 1,000 caracteres cuando sea práctico. ¡Más ahorro de tokens si logra administrarlo así!

La gestión tiene una mitad de escritura y otra de lectura; en la lectura se acumula el valor. Una sesión debería comenzar con una síntesis compacta del estado actual, políticas activas, dificultades abiertas, resultados de verificación que bloquean el trabajo, lecciones validadas recientes y tareas pendientes; después debería recuperar registros más profundos a demanda mediante divulgación progresiva. Conclusiones de verificación por tarea o gravedad, lecciones con todo su historial de promoción, tendencias de puntuaciones, etc. El plano de datos es un diario: al leerlo al inicio de una sesión, idealmente debería ofrecer una visión operativa completa, incluidas relaciones entre datos mediante vectores y grafos.

El plano de datos administrado debería escribirse mediante comandos o scripts deterministas. Los agentes no deberían inventar esquemas, nombres de archivos, identificadores, marcas de tiempo, hashes, reglas de revisión ni transiciones de estado mientras trabajan. La vía de escritura debería controlar la validación y rechazar registros malformados antes de hacerlos duraderos.

Un plano de datos debería administrar:

- tareas y planes;
- libros de registro e informes;
- registros LEARNING, LEARNED y GOTCHA;
- registros de verificación y pruebas;
- casos de evaluación y metadatos de ejecución;
- fuentes fijadas y procedencia;
- referencias y hashes de artefactos;
- paquetes para subagentes y diagnóstico;
- evidencia externa incorporada: documentos fijados a su fuente, bloques tipados y fragmentos de recuperación;
- trazas de actividad y puntuaciones de evaluación;
- predicciones, correcciones y resultados observados de IRL Review;
- entradas del catálogo de antipatrones;
- contexto privado de políticas o seguridad;
- eventos futuros de pasarela o enrutamiento.

Markdown puede servir como vista, plantilla de comando o exportación, pero los registros duraderos deberían residir en el plano de datos administrado. Esto evita que los agentes dispersen hechos importantes entre transcripciones de chat, historial de terminal y archivos auxiliares.

El plano de evidencia convierte material externo en registros adecuados al contexto y fijados a su origen: incorpora un archivo o página, fija su fuente con un hash y un nivel de procedencia, lo divide en bloques tipados y lo fragmenta para recuperarlo. La evidencia transformada es evidencia derivada. El OCR y la extracción del diseño pueden contener errores; por eso cada registro incluye su método de extracción, una señal de confianza y anclas de página o posición. La recuperación siempre mantiene una conexión con la fuente incorporada. Un fragmento que parece limpio puede omitir el fragmento vecino que cambia su significado; por eso los fragmentos se enlazan entre sí y con el documento original.

La telemetría siempre debería administrarse. Una traza es el árbol de lo sucedido en una tarea: llamadas al modelo, llamadas a herramientas, lecturas de evidencia y ejecuciones de verificadores. Instrumentar en exceso produce su propio tipo de ruido; mantenga las trazas opcionales y el contexto con un tamaño adecuado, y exija que los registros justifiquen su utilidad.

Quizás se pregunte qué son los registros LEARNING y LEARNED. Los modelos de frontera son muy buenos detectando GOTCHA, es decir, errores que cometen al ejecutar tareas. Pero eso no significa que el modelo de IA haya decidido que el GOTCHA es la causa raíz, ni siquiera que sea válido. En este burrito, cuando una persona que interviene en el proceso informa un problema de ejecución del modelo, está indicando que se registre la situación potencialmente aprovechable como aprendizaje (metadatos LEARNING). Sí, disculpe que los modelos de pesos tensoriales no aprendan nada de esto por ahora.

Cuando un posible problema de ejecución del modelo pasa del estado de aprendizaje a uno aprendido, verificado y demostrado con evidencia, la persona que interviene decide si se convierte en GOTCHA. Los GOTCHA orientan posibles cambios del entorno y del código para abordar el problema verificado de ejecución. Por eso la intervención humana es crítica para decidir cómo tratar estos GOTCHA validados y promovidos por el usuario. El usuario puede delegar esa decisión a un modelo de IA de orquestación, pero no se aconseja por diversos motivos.

## 6. Improve

El ciclo `Improve` debe usar evidencia verificada y administrada para elegir la siguiente mejora acotada e introducirla en el ciclo de alcance; ninguna mejora se aplica automáticamente ni omite esas capas.

Improve es la capa de retrospectiva y planificación del siguiente ciclo.

Improve pregunta:

- ¿Qué falló o estuvo a punto de fallar?
- ¿Qué dificultad recurrente apareció?
- ¿Qué debería convertirse en una herramienta determinista?
- ¿Qué debería convertirse en una evaluación?
- ¿Qué debería convertirse en una regla de calidad?
- ¿Qué debería eliminarse porque agrega complejidad?
- ¿Qué debería entrar en el próximo ciclo de Scope?

LEARNING, LEARNED y GOTCHA son registros de gestión y posibles lecciones compartibles sobre el comportamiento de modelos de IA; el ciclo de mejora decide cómo utilizarlos.

Ruta de promoción:

1. LEARNING: problema informado por el usuario o error real confirmado del desempeño de un modelo de IA que la investigación autónoma no pudo resolver; las sospechas, fallos de prueba esperados, ruido transitorio de herramientas y errores ya corregidos no ingresan al flujo.
2. LEARNED: el informe se valida y se vuelve trazable mediante investigación suficiente, y el estado del registro cambia a este estado aprendido y validado. El registro verificado se pone a disposición del usuario para su revisión.
3. GOTCHA: un registro aprendido aprobado por el usuario pasa al estado GOTCHA. Esto activa mejoras planificadas en el entorno, los scripts, las evaluaciones, la documentación, el comportamiento del sistema, etc.

La promoción rinde frutos al leer: un GOTCHA promovido conserva su historial, de modo que una sesión posterior recupera la historia y su evidencia con una sola consulta económica, en lugar de deducirlas nuevamente.

Aquí corresponde el concepto de impacto y revisión en la práctica (IRL). Para decisiones importantes de arquitectura, esquemas, migraciones, seguridad, costos y flujos de trabajo, los agentes pueden anticipar consecuencias probables, modos de fallo, costos de mantenimiento y dificultades para el usuario. Esas previsiones son solo hipótesis y no deberían ser el criterio principal de decisión. Sin embargo, en este paso deberían identificarse y abordarse los supuestos inherentemente incorrectos antes de avanzar.

El laboratorio de mejora permite que el ciclo acumule valor. Toma las buenas ideas de los marcos centrados en programas y no en prompts, sin incorporar toda su maquinaria. El laboratorio genera variantes candidatas de un diseño, un activador, un verificador, etc., puntúa cada una frente al conjunto de casos y propone la ganadora con cifras anteriores y posteriores. Nada se aplica automáticamente. Una persona promueve la ganadora. Mejora continua, dentro de lo razonable: acotada, fundamentada y sujeta a controles.

Improve no omite los ciclos de alcance y adaptación. Alimenta el siguiente ciclo acotado de alcance con mejores prioridades y evidencia más sólida.

Disfrute su burrito en mejora continua; ¡ahora vaya a crear algo increíble!
