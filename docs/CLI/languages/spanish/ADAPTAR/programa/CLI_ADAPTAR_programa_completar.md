<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar programa completar

[Índice del área y verbos disponibles](CLI_ADAPTAR_programa.md).

Pasa un programa de implemented a completed, con la aprobación registrada del propietario cuando el interruptor del programa lo exige. Úselo cuando cada miembro esté terminado y se acepte el resultado del programa.

Uso: `kaizen.py adaptar programa completar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--id` | opción | ID del registro que se leerá o modificará |
| `--asignar` | opción | par clave=valor repetible, declarado solo por comandos con efectos cuyo contenido consta únicamente de escalares de texto; mutuamente excluyente con --entrada_json |
| `id_de_revisión_esperada` | campo obligatorio | el id de la revisión actual del registro, obtenido mediante el verbo `devolver` de esta área. Un valor desactualizado se rechaza en lugar de sobrescribirse |

Ejemplo: `kaizen.py adaptar programa completar --id prg_... --entrada_json request.json --salida_json`
