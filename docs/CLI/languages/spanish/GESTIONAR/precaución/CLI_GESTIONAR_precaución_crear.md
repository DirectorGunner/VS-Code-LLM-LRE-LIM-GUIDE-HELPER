<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar precaución crear

[Índice del área y verbos disponibles](CLI_GESTIONAR_precauci%C3%B3n.md).

Promueve una LECCIÓN a una PRECAUCIÓN con un título, un resumen, un cuerpo y un plan de corrección opcional, solo después de que el propietario confirme el permiso ante una pregunta. Úselo cuando el propietario decida que una lección validada debe proteger el trabajo futuro.

Uso: `kaizen.py gestionar precaución crear [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `id_de_lección` | campo obligatorio | la LECCIÓN de la que se promueve la PRECAUCIÓN |
| `título` | campo obligatorio | nombre de la PRECAUCIÓN en una línea |
| `resumen` | campo obligatorio | la dificultad que debe evitarse, en un párrafo |
| `cuerpo` | campo obligatorio | detalle adicional al resumen |
| `id_del_plan_de_corrección` | campo opcional | el plan que contiene la corrección, cuando existe |

Ejemplo: `kaizen.py gestionar precaución crear --entrada_json request.json --salida_json`
