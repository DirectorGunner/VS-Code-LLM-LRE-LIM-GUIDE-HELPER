<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance investigación recalcular_hash

[Índice del área y verbos disponibles](CLI_ALCANCE_investigaci%C3%B3n.md).

Vuelve a calcular los hashes de revisión almacenados de un registro de investigación a partir de su contenido almacenado, y los de cada programa que fija una revisión recalculada; las aprobaciones ancladas en un hash recalculado quedan obsoletas. Úselo cuando su content_hash_verified indique false aunque su contenido sea correcto.

Uso: `kaizen.py alcance investigación recalcular_hash [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py alcance investigación recalcular_hash --id p_... --salida_json`
