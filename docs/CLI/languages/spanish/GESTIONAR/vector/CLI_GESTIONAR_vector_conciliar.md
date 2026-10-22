<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar vector conciliar

[Índice del área y verbos disponibles](CLI_GESTIONAR_vector.md).

Hace converger la partición vectorial con el inventario de control: elimina el contenido y las filas de estado de los archivos que salieron de él, agrega las filas de estado que faltan y borra un marcador obsoleto de interrupción de construcción. Úselo cuando `gestionar vector buscar` informe desviaciones entre la partición y el inventario.

Uso: `kaizen.py gestionar vector conciliar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |

Ejemplo: `kaizen.py gestionar vector conciliar --salida_json`
