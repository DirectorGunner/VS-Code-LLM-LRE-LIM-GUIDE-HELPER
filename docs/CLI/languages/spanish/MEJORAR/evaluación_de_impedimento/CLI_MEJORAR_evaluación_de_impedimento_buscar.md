<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py mejorar evaluación_de_impedimento buscar

[Índice del área y verbos disponibles](CLI_MEJORAR_evaluaci%C3%B3n_de_impedimento.md).

Enumera las investigaciones de un impedimento, dado su id, primero las más recientes. Úselo antes de investigar de nuevo un impedimento, para leer lo que encontraron las investigaciones anteriores.

Uso: `kaizen.py mejorar evaluación_de_impedimento buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py mejorar evaluación_de_impedimento buscar --id blk_... --salida_json`
