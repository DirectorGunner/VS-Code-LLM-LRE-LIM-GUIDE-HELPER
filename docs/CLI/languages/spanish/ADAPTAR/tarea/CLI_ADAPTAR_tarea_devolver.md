<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar tarea devolver

[Índice del área y verbos disponibles](CLI_ADAPTAR_tarea.md).

Devuelve una tarea por id con su acción, su destino, su cuerpo, su estado y su id de revisión actual. Úselo antes de hacer o completar una tarea, para leer exactamente lo que requiere.

Uso: `kaizen.py adaptar tarea devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py adaptar tarea devolver --id t_... --salida_json`
