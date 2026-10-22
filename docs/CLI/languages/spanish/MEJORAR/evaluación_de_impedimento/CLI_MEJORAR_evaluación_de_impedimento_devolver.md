<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py mejorar evaluación_de_impedimento devolver

[Índice del área y verbos disponibles](CLI_MEJORAR_evaluaci%C3%B3n_de_impedimento.md).

Devuelve una investigación de impedimento por id con su pregunta, su método, sus observaciones, sus hallazgos, sus limitaciones, sus sujetos y su evidencia. Úselo al resolver un impedimento o al revisar por qué se despejó.

Uso: `kaizen.py mejorar evaluación_de_impedimento devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py mejorar evaluación_de_impedimento devolver --id bev_... --salida_json`
