<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py verificar base_de_datos comprobar

[Índice del área y verbos disponibles](CLI_VERIFICAR_base_de_datos.md).

Informa el estado del esquema de la base de datos de control y su diferencia con el esquema declarado, y con integridad true agrega un análisis de integridad. Úselo cuando un comando se rechace por el estado o las desviaciones del esquema, después de una conciliación o cuando la base de datos pueda estar dañada.

Uso: `kaizen.py verificar base_de_datos comprobar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `integridad` | campo opcional | true para agregar el análisis de integridad al estado del esquema |

Ejemplo: `kaizen.py verificar base_de_datos comprobar --entrada_json request.json --salida_json`
