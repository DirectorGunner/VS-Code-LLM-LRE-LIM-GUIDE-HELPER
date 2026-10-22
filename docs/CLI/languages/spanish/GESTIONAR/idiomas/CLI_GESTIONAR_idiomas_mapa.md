<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar idiomas mapa

[Índice del área y verbos disponibles](CLI_GESTIONAR_idiomas.md).

Genera el índice de mantenimiento de cada carpeta de idioma a partir de los metadatos de idioma de los paquetes: docs/LANGUAGE_MAP.md para inglés y docs/languages/<language>/LANGUAGE_MAP.md para cada otro idioma con un paquete. Úselo después de agregar, mover o dividir un paquete de idioma.

Usa --generar para descubrir paquetes por sus metadatos de idioma. Cada archivo fuente debe declarar su idioma y función. Sin opciones, o con --help inmediatamente después del verbo, muestra ayuda sin escribir. Genera docs/LANGUAGE_MAP.md para el inglés y docs/languages/<idioma>/LANGUAGE_MAP.md para cada otro idioma con paquete, cada uno en su propio idioma. Excluye cachés, estado y enlaces. Un error identifica archivo, campo, ejemplo y acción; conserva el mapa anterior.

La respuesta incluye translation_drift: cuenta los documentos que fija el SOURCES.json del idioma y enumera los que tienen la fuente o la traducción modificada desde su registro, cuyo encabezado nombra otro resumen de la fuente o que faltan, además de los documentos en inglés junto a una fuente registrada que no tienen traducción; el mapa también los enumera.

Uso: `kaizen.py gestionar idiomas mapa [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--generar` | opción | genera el mapa de todos los idiomas; conserva el archivo si ocurre un error |

Ejemplo: `kaizen.py gestionar idiomas mapa --generar`
