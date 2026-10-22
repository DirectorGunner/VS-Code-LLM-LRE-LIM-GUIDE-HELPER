<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar precaución devolver

[Índice del área y verbos disponibles](CLI_ADAPTAR_precauci%C3%B3n.md).

Devuelve una PRECAUCIÓN por id: una LECCIÓN que el usuario promovió y que puede orientar cambios del entorno y del código que atienden un problema verificado de ejecución del modelo. Úselo cuando una fila de búsqueda o un informe mencione una PRECAUCIÓN y se necesite su lección completa antes del trabajo que protege.

Uso: `kaizen.py adaptar precaución devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py adaptar precaución devolver --id got_... --salida_json`
