<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance pregunta preguntar

[Índice del área y verbos disponibles](CLI_ALCANCE_pregunta.md).

Registra una pregunta de alcance formulada a un objetivo, programa, plan o registro de investigación y fija la revisión actual de ese registro. Úselo cuando el trabajo de especificación necesite una decisión del usuario, para que la pregunta y luego su respuesta queden unidas al registro.

Uso: `kaizen.py alcance pregunta preguntar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `id_de_revisión_del_registro_esperada` | campo obligatorio | el id de la revisión actual del objetivo, programa, plan o registro de investigación al que se formula la pregunta, obtenido mediante el verbo `devolver` de esa área |
| `id_del_registro` | campo obligatorio | el objetivo, programa, plan o registro de investigación al que se refiere esta pregunta |
| `pregunta` | campo obligatorio | el texto de la pregunta |

Ejemplo: `kaizen.py alcance pregunta preguntar --entrada_json request.json --salida_json`
