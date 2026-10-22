<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance plan mostrar_borrador

[Índice del área y verbos disponibles](CLI_ALCANCE_plan.md).

Escribe DRAFT_REVIEW.md junto al borrador: su estado, cada problema y cada línea en el orden en que promover_borrador la coloca. Úselo para entregar el borrador al propietario para su revisión.

Uso: `kaizen.py alcance plan mostrar_borrador [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py alcance plan mostrar_borrador --id <wa_... o p_...> --salida_json`
