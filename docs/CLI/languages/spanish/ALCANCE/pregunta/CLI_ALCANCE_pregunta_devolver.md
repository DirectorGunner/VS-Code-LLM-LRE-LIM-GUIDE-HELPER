<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance pregunta devolver

[Índice del área y verbos disponibles](CLI_ALCANCE_pregunta.md).

Devuelve una pregunta de alcance por id con su texto, su estado, su hash del contenido y la revisión del registro a la que está fijada. Úselo cuando responder, revisar o sustituir una pregunta requiera su forma actual exacta.

Uso: `kaizen.py alcance pregunta devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py alcance pregunta devolver --id pqa_... --salida_json`
