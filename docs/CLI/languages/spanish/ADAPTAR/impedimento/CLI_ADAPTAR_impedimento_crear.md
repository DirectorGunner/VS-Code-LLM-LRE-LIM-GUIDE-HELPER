<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar impedimento crear

[Índice del área y verbos disponibles](CLI_ADAPTAR_impedimento.md).

Abre un impedimento sobre una revisión de tarea cuando algo en el código detiene la tarea. Úselo cuando el trabajo no pueda continuar por un defecto, una pieza faltante o una dependencia que falla en el código; un problema del desempeño propio de un modelo de IA es en cambio un APRENDIZAJE, y un impedimento se corrige en el código.

Uso: `kaizen.py adaptar impedimento crear [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--asignar` | opción | par clave=valor repetible, declarado solo por comandos con efectos cuyo contenido consta únicamente de escalares de texto; mutuamente excluyente con --entrada_json |
| `id_de_revisión_de_tarea` | campo obligatorio | la revisión de tarea sobre la que se establece el impedimento |
| `categoría` | campo obligatorio | decisión\|aprobación\|orientación\|dependencia\|falla_terminal. Valores admitidos: decisión \| aprobación \| orientación \| dependencia \| falla_terminal. |
| `título` | campo obligatorio | nombre del impedimento en una línea |
| `resumen` | campo obligatorio | lo que impide avanzar con el trabajo |
| `cuerpo` | campo opcional | detalle adicional al resumen |

Ejemplo: `kaizen.py adaptar impedimento crear --entrada_json request.json --salida_json`
