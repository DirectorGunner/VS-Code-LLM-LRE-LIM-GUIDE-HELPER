<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar base_de_datos respaldar

[Índice del área y verbos disponibles](CLI_GESTIONAR_base_de_datos.md).

Crea una copia de seguridad recuperable de la base de datos de control en su carpeta de copias de seguridad, con un manifiesto de hashes. Úselo cuando el propietario pida una copia de seguridad.

Uso: `kaizen.py gestionar base_de_datos respaldar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |

Ejemplo: `kaizen.py gestionar base_de_datos respaldar --salida_json`
