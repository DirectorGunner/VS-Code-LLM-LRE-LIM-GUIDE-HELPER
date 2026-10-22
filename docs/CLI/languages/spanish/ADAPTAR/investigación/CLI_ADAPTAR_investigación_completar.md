<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar investigación completar

[Índice del área y verbos disponibles](CLI_ADAPTAR_investigaci%C3%B3n.md).

Pasa un registro de investigación de implemented a completed, con la aprobación registrada del propietario cuando su interruptor lo exige. Úselo cuando cada tarea de investigación esté terminada y se acepten sus hallazgos.

Uso: `kaizen.py adaptar investigación completar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--id` | opción | ID del registro que se leerá o modificará |
| `--asignar` | opción | par clave=valor repetible, declarado solo por comandos con efectos cuyo contenido consta únicamente de escalares de texto; mutuamente excluyente con --entrada_json |
| `id_de_revisión_esperada` | campo obligatorio | el id de la revisión actual del registro, obtenido mediante el verbo `devolver` de esta área. Un valor desactualizado se rechaza en lugar de sobrescribirse |

Ejemplo: `kaizen.py adaptar investigación completar --id p_... --entrada_json request.json --salida_json`
