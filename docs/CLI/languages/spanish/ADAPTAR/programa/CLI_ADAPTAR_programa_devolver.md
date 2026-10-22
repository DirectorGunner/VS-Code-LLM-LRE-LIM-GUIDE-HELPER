<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar programa devolver

[Índice del área y verbos disponibles](CLI_ADAPTAR_programa.md).

Devuelve un programa por id con su estado, sus miembros y su id de revisión actual. Úselo cuando se necesite el registro completo del programa o su id de revisión.

Uso: `kaizen.py adaptar programa devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py adaptar programa devolver --id prg_... --salida_json`
