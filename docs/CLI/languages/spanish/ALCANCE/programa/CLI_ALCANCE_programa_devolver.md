<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance programa devolver

[Índice del área y verbos disponibles](CLI_ALCANCE_programa.md).

Devuelve un programa por id con su texto, sus miembros en orden de ejecución con sus revisiones fijadas y su id de revisión actual. Úselo al leer el manifiesto del programa o su id de revisión antes de revisarlo.

Uso: `kaizen.py alcance programa devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py alcance programa devolver --id prg_... --salida_json`
