<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py mejorar retrospectiva devolver

[Índice del área y verbos disponibles](CLI_MEJORAR_retrospectiva.md).

Devuelve una retrospectiva por id con su anclaje, sus notas, sus hipótesis y sus cambios propuestos. Úselo al continuar o revisar una retrospectiva.

Uso: `kaizen.py mejorar retrospectiva devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py mejorar retrospectiva devolver --id ret_... --salida_json`
