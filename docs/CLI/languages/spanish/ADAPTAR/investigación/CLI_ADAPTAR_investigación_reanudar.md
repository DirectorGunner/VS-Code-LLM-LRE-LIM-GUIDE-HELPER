<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar investigación reanudar

[Índice del área y verbos disponibles](CLI_ADAPTAR_investigaci%C3%B3n.md).

Lee el trabajo actual de un registro de investigación: su estado y sus siguientes tareas ready, como preguntas por responder, fuentes por obtener y evaluar, e incorporación. Úselo al comenzar o retomar la ejecución de una investigación.

Uso: `kaizen.py adaptar investigación reanudar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py adaptar investigación reanudar --id p_... --salida_json`
