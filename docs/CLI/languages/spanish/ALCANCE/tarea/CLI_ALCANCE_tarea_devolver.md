<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance tarea devolver

[Índice del área y verbos disponibles](CLI_ALCANCE_tarea.md).

Devuelve una tarea por id con su acción, su destino, su cuerpo, su estado y su id de revisión actual. Úselo al revisar una tarea o comprobar lo que registra.

Uso: `kaizen.py alcance tarea devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py alcance tarea devolver --id t_... --salida_json`
