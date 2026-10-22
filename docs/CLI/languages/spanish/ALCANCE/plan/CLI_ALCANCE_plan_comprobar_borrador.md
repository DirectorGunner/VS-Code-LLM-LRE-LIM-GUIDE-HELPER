<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance plan comprobar_borrador

[Índice del área y verbos disponibles](CLI_ALCANCE_plan.md).

Enumera todos los problemas de un borrador a la vez, cada uno con su línea, su clave, su regla y su corrección, llamando a las comprobaciones que llaman la creación de planes y de tareas. Úselo tras editar un borrador a mano o por script, y antes de promover.

Uso: `kaizen.py alcance plan comprobar_borrador [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py alcance plan comprobar_borrador --id <wa_... o p_...> --salida_json`
