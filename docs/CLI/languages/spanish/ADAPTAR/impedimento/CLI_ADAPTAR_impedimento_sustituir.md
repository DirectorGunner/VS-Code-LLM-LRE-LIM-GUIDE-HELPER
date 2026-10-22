<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar impedimento sustituir

[Índice del área y verbos disponibles](CLI_ADAPTAR_impedimento.md).

Marca un impedimento como sustituido con el motivo, protegido por el evento de impedimento más reciente visto. Úselo cuando un impedimento más reciente o un trabajo modificado reemplace el problema que describía.

Uso: `kaizen.py adaptar impedimento sustituir [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--id` | opción | ID del registro que se leerá o modificará |
| `--asignar` | opción | par clave=valor repetible, declarado solo por comandos con efectos cuyo contenido consta únicamente de escalares de texto; mutuamente excluyente con --entrada_json |
| `estado_esperado` | campo obligatorio | abierto\|resuelto\|sustituido; el estado esperado del impedimento. Valores admitidos: abierto \| resuelto \| sustituido. |
| `resumen` | campo obligatorio | por qué ocurre la transición |
| `id_de_evento_esperado` | campo opcional | el evento de impedimento más reciente observado por quien invoca el comando; un evento posterior hace que se rechace la transición |

Ejemplo: `kaizen.py adaptar impedimento sustituir --id blk_... --entrada_json request.json --salida_json`
