<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance plan corregir_borrador

[Índice del área y verbos disponibles](CLI_ALCANCE_plan.md).

Reescribe el borrador solo con saltos de línea, sin marca de orden de bytes y con una clave en cada línea, y deja como está una línea que no se puede analizar. Úselo cuando comprobar_borrador informa de esos problemas.

Uso: `kaizen.py alcance plan corregir_borrador [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py alcance plan corregir_borrador --id <wa_... o p_...> --salida_json`
