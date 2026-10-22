<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance respuesta sin_responder

[Índice del área y verbos disponibles](CLI_ALCANCE_respuesta.md).

Enumera cada pregunta abierta de todos los objetivos, programas, planes y registros de investigación, primero las formuladas más recientemente, una página a la vez en una terminal, o guarda la más reciente o la más antigua de ellas como un informe Markdown en generation/reports. Úselo al buscar decisiones aún pendientes antes de que el trabajo pueda continuar.

Muestra las preguntas abiertas, primero las formuladas originalmente más recientemente, con el ID de cada pregunta, el ID del registro principal, la hora de creación original y el texto completo. Las marcas de tiempo iguales utilizan el ID de pregunta para mantener un orden estable. La lista es una sola instantánea; responder una pregunta después sigue validando su estado actual.

Cuando tanto la entrada como la salida son terminales, muestra automáticamente diez preguntas por página. Enter o S avanza; X, Ctrl+C o el fin de la entrada termina correctamente. --salida_json, --archivo_de_salida y la entrada o salida redirigidas nunca solicitan interacción.

Utilice `--archivo_de_salida <cantidad> recientes` para las preguntas abiertas más recientes o `--archivo_de_salida <cantidad> antiguas` para las más antiguas. La cantidad debe ser un entero decimal positivo. El informe contiene como máximo esa cantidad de preguntas, incluido un informe vacío válido cuando no queda ninguna.

Los informes se guardan bajo KAIZEN/generation/reports como yyyyMMddHHmmss_1_unanswered_questions_current.md o yyyyMMddHHmmss_1_unanswered_questions_oldest.md, con hora UTC. Si el nombre existe, la secuencia avanza a 2, 3 y siguientes, conservando todos los archivos existentes. Cada informe indica su hora de observación y la raíz de datos de origen. La respuesta proporciona la ruta, la cantidad real y el SHA-256.

Uso: `kaizen.py alcance respuesta sin_responder [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--archivo_de_salida` | opción | acepta dos valores: una cantidad decimal positiva y recientes\|antiguas; guarda como máximo esa cantidad de preguntas abiertas en un archivo Markdown en KAIZEN/generation/reports sin solicitar interacción |

Ejemplo: `kaizen.py alcance respuesta sin_responder`
