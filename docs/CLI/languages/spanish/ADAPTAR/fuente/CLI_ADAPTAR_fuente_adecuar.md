<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar fuente adecuar

[Índice del área y verbos disponibles](CLI_ADAPTAR_fuente.md).

Recupera una selección acotada de unidades de subtítulos o fotogramas de una generación exacta de un paquete de origen, con sus identidades exactas, su texto de origen y sus tiempos declarados; una coincidencia temporal no establece respaldo semántico. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT, así que entretanto lea los registros de fuentes con `alcance fuente buscar` y `alcance fuente devolver`.

Uso: `kaizen.py adaptar fuente adecuar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |

Ejemplo: `kaizen.py adaptar fuente adecuar --salida_json`
