<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar situación informar

[Índice del área y verbos disponibles](CLI_ADAPTAR_situaci%C3%B3n.md).

Informa el estado actual del ciclo ADAPTAR alrededor de un objetivo, programa, plan o registro de investigación, calculado en una sola lectura y sin almacenarse en ningún lugar: su estado, sus elementos por estado, el último elemento completado y el siguiente abierto, la transición de estado que puede tomar, la ruta de registros que lo contienen, y los impedimentos abiertos y las lecciones activas de las tareas que tiene debajo. Úselo al reanudar el trabajo o al comprobar el avance de un registro.

Uso: `kaizen.py adaptar situación informar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py adaptar situación informar --id <g_..., prg_... o p_...> --salida_json`
