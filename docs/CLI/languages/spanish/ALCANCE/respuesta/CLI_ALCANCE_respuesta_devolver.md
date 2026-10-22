<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance respuesta devolver

[Índice del área y verbos disponibles](CLI_ALCANCE_respuesta.md).

Devuelve una respuesta por el id de su pregunta con su texto, su atribución, la revisión fijada del registro y su evidencia. Úselo cuando deba leerse con exactitud una decisión registrada durante la especificación, por ejemplo antes de construir sobre ella.

Uso: `kaizen.py alcance respuesta devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py alcance respuesta devolver --id pqa_... --salida_json`
