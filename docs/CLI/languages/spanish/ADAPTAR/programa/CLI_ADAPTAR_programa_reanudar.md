<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar programa reanudar

[Índice del área y verbos disponibles](CLI_ADAPTAR_programa.md).

Deduce el siguiente miembro ready de un programa y la siguiente tarea ready de ese miembro a partir de los estados de los registros, y devuelve la nota del punto de control más reciente. Úselo al comenzar o retomar la ejecución de un programa.

Uso: `kaizen.py adaptar programa reanudar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py adaptar programa reanudar --id prg_... --salida_json`
