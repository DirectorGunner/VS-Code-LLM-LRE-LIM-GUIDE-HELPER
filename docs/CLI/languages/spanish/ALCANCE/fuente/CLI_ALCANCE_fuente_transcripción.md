<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance fuente transcripción

[Índice del área y verbos disponibles](CLI_ALCANCE_fuente.md).

Descarga las pistas de subtítulos en inglés de un video de YouTube a generation/transcriptor/YT_transcripts/<channel>/<title>_<video-id>/; luego `gestionar incorporación preparar_entrega` conserva sus unidades. Úselo cuando la investigación necesite como fuente el contenido hablado de un video.

Uso: `kaizen.py alcance fuente transcripción [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `-yt` | opción | id de video de YouTube o URL de visualización; sus pistas de subtítulos en inglés se guardan bajo generation/transcriptor/YT_transcripts/<channel>/<title>_<video-id>/ |

Ejemplo: `kaizen.py alcance fuente transcripción -yt <id-o-url-del-video> --salida_json`
