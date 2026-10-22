<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance pregunta revisar

[Índice del área y verbos disponibles](CLI_ALCANCE_pregunta.md).

Reformula una pregunta de alcance, o la sustituye con un motivo, protegida por la revisión del registro y el hash del contenido de la pregunta. Úselo cuando una pregunta se haya formulado mal o ya no se aplique.

Uso: `kaizen.py alcance pregunta revisar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--id` | opción | ID del registro que se leerá o modificará |
| `id_de_revisión_del_registro_esperada` | campo obligatorio | el id de la revisión actual del objetivo, programa, plan o registro de investigación al que se formula la pregunta, obtenido mediante el verbo `devolver` de esa área |
| `hash_del_contenido_esperado` | campo obligatorio | el hash actual del contenido de la pregunta |
| `pregunta` | campo opcional | el nuevo texto de la pregunta |
| `motivo_de_sustitución` | campo opcional | por qué se sustituye la pregunta; mutuamente excluyente con pregunta |

Ejemplo: `kaizen.py alcance pregunta revisar --id pqa_... --entrada_json request.json --salida_json`
