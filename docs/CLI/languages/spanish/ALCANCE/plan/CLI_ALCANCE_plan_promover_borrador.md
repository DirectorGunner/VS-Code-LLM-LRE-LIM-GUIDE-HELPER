<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance plan promover_borrador

[Índice del área y verbos disponibles](CLI_ALCANCE_plan.md).

Comprueba de nuevo el borrador y lo rechaza ante cualquier problema; después crea el plan a partir de PLAN_INITIALIZE.json y de las líneas con la aprobación del propietario registrada, o crea la tarea de cada línea en su plan en su lugar. Úselo una vez que el propietario haya aprobado el borrador.

Uso: `kaizen.py alcance plan promover_borrador [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |
| `--asignar` | opción | par clave=valor repetible, declarado solo por comandos con efectos cuyo contenido consta únicamente de escalares de texto; mutuamente excluyente con --entrada_json |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `aprobación` | campo opcional | las palabras del propietario que aprueban las tareas redactadas, registradas como respuesta a una pregunta de aprobación en el plan; obligatoria para un plan nuevo |

Ejemplo: `kaizen.py alcance plan promover_borrador --id <wa_... o p_...> --entrada_json request.json --salida_json`
