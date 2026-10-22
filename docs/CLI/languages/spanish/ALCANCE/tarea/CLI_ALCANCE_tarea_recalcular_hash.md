<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance tarea recalcular_hash

[Índice del área y verbos disponibles](CLI_ALCANCE_tarea.md).

Vuelve a calcular los hashes de revisión almacenados de una tarea a partir de su contenido almacenado; ningún plan ni programa cambia. Úselo cuando el content_hash_verified de una tarea indique false aunque su contenido sea correcto.

Uso: `kaizen.py alcance tarea recalcular_hash [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py alcance tarea recalcular_hash --id t_... --salida_json`
