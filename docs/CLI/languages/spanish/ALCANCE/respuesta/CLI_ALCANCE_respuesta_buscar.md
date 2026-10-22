<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance respuesta buscar

[Índice del área y verbos disponibles](CLI_ALCANCE_respuesta.md).

Enumera las preguntas respondidas de un objetivo, programa, plan o registro de investigación, o busca respuestas por texto. Úselo al revisar las decisiones ya registradas de un registro antes de definir el alcance de su trabajo o delegarlo.

Uso: `kaizen.py alcance respuesta buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | id exacto de objetivo, programa, plan o investigación; enumera las preguntas respondidas de ese registro |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py alcance respuesta buscar --id <g_..., prg_... o p_...> --salida_json`
