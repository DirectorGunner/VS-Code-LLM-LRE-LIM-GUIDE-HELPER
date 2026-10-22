<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar plan reanudar

[Índice del área y verbos disponibles](CLI_ADAPTAR_plan.md).

Lee el trabajo actual de un plan: su estado y sus siguientes tareas ready. Úselo al comenzar o retomar la ejecución de un plan, para saber qué hacer a continuación.

Uso: `kaizen.py adaptar plan reanudar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py adaptar plan reanudar --id p_... --salida_json`
