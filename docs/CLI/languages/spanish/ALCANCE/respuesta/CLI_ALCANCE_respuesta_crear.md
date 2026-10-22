<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance respuesta crear

[Índice del área y verbos disponibles](CLI_ALCANCE_respuesta.md).

Guarda la respuesta a una pregunta de alcance y fija la revisión actual del objetivo, programa, plan o registro de investigación al que se formuló, con atribución opcional a propietario, modelo o conjunto, el turno de sesión y una cita de evidencia. Úselo cuando el usuario o el modelo respondan una pregunta surgida durante la especificación.

Utilice el ID de la pregunta con --id y un archivo JSON que contenga {"respuesta": "Su respuesta"} con --entrada_json. La CLI resuelve el registro principal y valida la respuesta antes de guardarla. Las comprobaciones de revisión y hash de contenido son opcionales; proporciónelas para rechazar cambios posteriores a su lectura. Las comprobaciones omitidas vinculan la pregunta y el registro principal actuales cuando comienza la escritura. La atribución de la respuesta queda sin registrar salvo que se proporcione respondido_por. Las citas de evidencia son opcionales y se comprueban cuando se proporcionan.

Uso: `kaizen.py alcance respuesta crear [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--id` | opción | ID del registro que se leerá o modificará |
| `respuesta` | campo obligatorio | texto de respuesta no vacío; el único campo obligatorio del contenido |
| `id_de_revisión_del_registro_esperada` | campo opcional | comprobación opcional contra la revisión del registro principal que leyó; si se omite, se vincula su revisión actual |
| `hash_del_contenido_esperado` | campo opcional | comprobación opcional contra el hash de contenido de la pregunta que leyó; si se omite, se vincula su contenido actual |
| `respondido_por` | campo opcional | propietario, modelo o conjunto; queda sin registrar si se omite. Valores admitidos: propietario \| modelo \| conjunto. |
| `decisión` | campo opcional | aprobado o rechazado, cuando la respuesta contiene la decisión del propietario. Valores admitidos: aprobado \| rechazado. |
| `referencia_de_evidencia` | campo opcional | cita de fuente opcional: path[:line[-line]] [@edition] [#pincite], por ejemplo work/decision.txt:12; edition es un commit o una marca de tiempo ISO y pincite es un hash hexadecimal; omítala cuando no haya una cita de fuente disponible |
| `id_del_turno` | campo opcional | el turno de sesión en el que se dio la respuesta, cuando se conoce |

Ejemplo: `kaizen.py alcance respuesta crear --id pqa_... --entrada_json request.json --salida_json`
