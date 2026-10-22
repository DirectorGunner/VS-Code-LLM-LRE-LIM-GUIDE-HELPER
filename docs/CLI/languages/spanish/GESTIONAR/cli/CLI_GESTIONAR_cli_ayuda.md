<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar cli ayuda

[Índice del área y verbos disponibles](CLI_GESTIONAR_cli.md).

Imprime cada página de ayuda de la CLI en orden jerárquico: la raíz, las familias, las áreas y los verbos. Úselo cuando deba leerse toda la superficie de comandos a la vez, por ejemplo para buscar en ella desde una terminal.

Uso: `kaizen.py gestionar cli ayuda [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |

Ejemplo: `kaizen.py gestionar cli ayuda --salida_json`
