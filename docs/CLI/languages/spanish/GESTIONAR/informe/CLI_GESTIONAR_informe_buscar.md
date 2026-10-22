<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar informe buscar

[Índice del área y verbos disponibles](CLI_GESTIONAR_informe.md).

Busca informes guardados por clase o texto, primero los más recientes, con el id, la ruta, el resumen y el hash de cada informe, sin generar ninguno. Úselo antes de crear un informe, para encontrar uno existente.

Uso: `kaizen.py gestionar informe buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--clase` | opción | tarea, registro, aprendizaje, evidencia, caso_de_laboratorio, fuente, antipatrón, semanal, mensual, anual o tema; omítalo para incluir todas las clases. Valores admitidos: tarea \| registro \| aprendizaje \| evidencia \| caso_de_laboratorio \| fuente \| antipatrón \| semanal \| mensual \| anual \| tema. |
| `--consulta` | opción | texto sin distinción de mayúsculas en los metadatos de informes guardados; omítalo para enumerar informes, comenzando por los más recientes |
| `--límite` | opción | máximo de informes coincidentes; sin consulta ni límite, devuelve todos los informes guardados |

Ejemplo: `kaizen.py gestionar informe buscar --consulta "tema" --salida_json`
