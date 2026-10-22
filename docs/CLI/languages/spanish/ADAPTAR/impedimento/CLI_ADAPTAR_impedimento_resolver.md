<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar impedimento resolver

[Índice del área y verbos disponibles](CLI_ADAPTAR_impedimento.md).

Resuelve la ocurrencia actual de un impedimento con el motivo; un impedimento de categoría falla_terminal además necesita el id_de_evaluación de la investigación y el evento más reciente visto, las demás categorías conservan su autoridad de resolución existente y los hallazgos por sí solos nunca lo resuelven. Úselo cuando el problema del código que detuvo una tarea se haya corregido y verificado.

Uso: `kaizen.py adaptar impedimento resolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--id` | opción | ID del registro que se leerá o modificará |
| `--asignar` | opción | par clave=valor repetible, declarado solo por comandos con efectos cuyo contenido consta únicamente de escalares de texto; mutuamente excluyente con --entrada_json |
| `estado_esperado` | campo obligatorio | abierto\|resuelto\|sustituido; el estado esperado del impedimento. Valores admitidos: abierto \| resuelto \| sustituido. |
| `resumen` | campo obligatorio | por qué ocurre la transición |
| `id_de_evento_esperado` | campo opcional | el evento de impedimento más reciente observado por quien invoca el comando; un evento posterior hace que se rechace la transición |
| `id_de_evaluación` | campo opcional | la investigación pertinente requerida para resolver un fallo de terminal |

Ejemplo: `kaizen.py adaptar impedimento resolver --id blk_... --entrada_json request.json --salida_json`
