<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar evidencia devolver

[Índice del área y verbos disponibles](CLI_GESTIONAR_evidencia.md).

Devuelve un comprobante, caso o ejecución de evidencia conservada por su id, con su procedencia original sin cambios. Úselo cuando un registro cite evidencia por id y se necesite su contenido.

Uso: `kaizen.py gestionar evidencia devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py gestionar evidencia devolver --id <qv_..., qe_... o qr_...> --salida_json`
