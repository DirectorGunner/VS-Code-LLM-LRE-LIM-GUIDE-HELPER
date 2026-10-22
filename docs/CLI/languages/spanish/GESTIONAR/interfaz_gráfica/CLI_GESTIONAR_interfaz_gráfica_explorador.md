<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar interfaz_gráfica explorador

[Índice del área y verbos disponibles](CLI_GESTIONAR_interfaz_gr%C3%A1fica.md).

Abre la ventana del explorador de la base de datos de control, en solo lectura, con su catálogo, sus filas, sus registros y su esquema. Úselo cuando el propietario pida examinar registros en una ventana.

Uso: `kaizen.py gestionar interfaz_gráfica explorador [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--base_de_datos` | opción | selecciona la ventana del explorador de bases de datos: la base de datos de control en solo lectura, con su catálogo, filas, registros y esquema, y cualquier otro archivo SQLite o Turso abierto desde ella |

Ejemplo: `kaizen.py gestionar interfaz_gráfica explorador --base_de_datos`
