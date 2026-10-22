<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar incorporación inscribir

Lea el [flujo de trabajo del área y los requisitos previos compartidos](CLI_GESTIONAR_incorporaci%C3%B3n.md) antes de utilizar este comando.

Registra un almacén de contenido: la incorporación de YouTube usa youtube-ingest/v1 en db/ingest.db y la síntesis usa youtube-digest/v1 en db/digest.db. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT.

Uso: `kaizen.py gestionar incorporación inscribir [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |

Ejemplo: `kaizen.py gestionar incorporación inscribir --salida_json`
