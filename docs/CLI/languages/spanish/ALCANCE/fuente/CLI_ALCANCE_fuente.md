<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance fuente

Obtenga y evalúe fuentes. `transcripción` descarga las pistas de subtítulos en inglés de un video a generation/transcriptor/YT_transcripts. `gestionar incorporación preparar_entrega` conserva sus unidades estructuradas y referencias a recursos.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Busca evaluaciones de fuentes por texto o enumera todas en orden. Úselo antes de evaluar una fuente, para ver si ella o una versión anterior ya está registrada. | [CLI_ALCANCE_fuente_buscar.md](CLI_ALCANCE_fuente_buscar.md) |
| `devolver` | Devuelve una evaluación de fuente por id con su ubicación, su versión, su licencia, su hash y sus notas. Úselo cuando el trabajo cite una fuente y se necesite su evaluación registrada. | [CLI_ALCANCE_fuente_devolver.md](CLI_ALCANCE_fuente_devolver.md) |
| `transcripción` | Descarga las pistas de subtítulos en inglés de un video de YouTube a generation/transcriptor/YT_transcripts/<channel>/<title>_<video-id>/; luego `gestionar incorporación preparar_entrega` conserva sus unidades. Úselo cuando la investigación necesite como fuente el contenido hablado de un video. | [CLI_ALCANCE_fuente_transcripción.md](CLI_ALCANCE_fuente_transcripci%C3%B3n.md) |
| `evaluar` | Registra una evaluación de una fuente: dónde reside, la versión o el commit evaluado, su licencia, la hora de obtención y el hash del contenido, y por qué tiene autoridad para el trabajo, sustituyendo opcionalmente una evaluación anterior. Úselo cuando la investigación dependa de una fuente externa y deba registrarse su autoridad. | [CLI_ALCANCE_fuente_evaluar.md](CLI_ALCANCE_fuente_evaluar.md) |
