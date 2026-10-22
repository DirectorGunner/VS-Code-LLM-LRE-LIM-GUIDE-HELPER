<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar programa abandonar

[Índice del área y verbos disponibles](CLI_ADAPTAR_programa.md).

Abandona un programa, todos los miembros ready o progressing y las tareas ready de cada uno de ellos en una sola transacción y con un solo motivo. Una revisión posterior del programa lo devuelve a progressing o a ready y devuelve lo que abandonó su abandono. Úselo cuando el propietario descarte el programa o este ya no pueda avanzar.

Uso: `kaizen.py adaptar programa abandonar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--id` | opción | ID del registro que se leerá o modificará |
| `--asignar` | opción | par clave=valor repetible, declarado solo por comandos con efectos cuyo contenido consta únicamente de escalares de texto; mutuamente excluyente con --entrada_json |
| `id_de_revisión_esperada` | campo obligatorio | el id de la revisión actual del registro, obtenido mediante el verbo `devolver` de esta área. Un valor desactualizado se rechaza en lugar de sobrescribirse |
| `motivo` | campo obligatorio | por qué se abandona el registro; se registra junto con la transición |

Ejemplo: `kaizen.py adaptar programa abandonar --id prg_... --entrada_json request.json --salida_json`
