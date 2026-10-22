<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance programa recalcular_hash

[Índice del área y verbos disponibles](CLI_ALCANCE_programa.md).

Vuelve a calcular los hashes de revisión almacenados de un programa y los hashes del manifiesto de sus miembros a partir de su contenido almacenado; las aprobaciones ancladas en un hash recalculado quedan obsoletas. Úselo cuando el content_hash_verified de un programa indique false aunque su contenido sea correcto.

Uso: `kaizen.py alcance programa recalcular_hash [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py alcance programa recalcular_hash --id prg_... --salida_json`
