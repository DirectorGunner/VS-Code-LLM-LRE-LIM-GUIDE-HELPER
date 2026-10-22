<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar informe crear

[Índice del área y verbos disponibles](CLI_GESTIONAR_informe.md).

Genera un informe a partir del trabajo registrado: un inventario de tareas, el libro de registro, lecciones, evidencia, casos del laboratorio, fuentes o antipatrones, un período semanal, mensual o anual, o un tema, y guarda su ruta y su hash. Úselo cuando el propietario pida un resumen del trabajo registrado.

Uso: `kaizen.py gestionar informe crear [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `clase` | campo obligatorio | tarea, registro, aprendizaje, evidencia, caso_de_laboratorio, fuente, antipatrón, semanal, mensual, anual o tema; tema requiere consulta. Valores admitidos: tarea \| registro \| aprendizaje \| evidencia \| caso_de_laboratorio \| fuente \| antipatrón \| semanal \| mensual \| anual \| tema. |
| `consulta` | campo opcional | texto libre que se compara con los registros de esa clase |
| `límite` | campo opcional | máximo de filas del informe; 50 si se omite |
| `alcance` | campo opcional | etiqueta de alcance registrada con el informe; project si se omite |
| `gravedad` | campo opcional | filtro de gravedad, aceptado solo para la clase evidencia |
| `capacidad_de_actuación` | campo opcional | filtro de capacidad de actuación, aceptado solo para la clase evidencia |

Ejemplo: `kaizen.py gestionar informe crear --entrada_json request.json --salida_json`
