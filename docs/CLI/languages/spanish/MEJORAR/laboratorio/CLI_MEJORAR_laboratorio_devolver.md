<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py mejorar laboratorio devolver

[Índice del área y verbos disponibles](CLI_MEJORAR_laboratorio.md).

Devuelve una propuesta del laboratorio por id con el texto de su variante, el dictamen y la prioridad del propietario, y el par sugerido por el evaluador. Úselo al revisar una propuesta antes de registrar una decisión sobre ella.

Uso: `kaizen.py mejorar laboratorio devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py mejorar laboratorio devolver --id ip_... --salida_json`
