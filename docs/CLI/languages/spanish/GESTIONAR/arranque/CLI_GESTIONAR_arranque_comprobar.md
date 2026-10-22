<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar arranque comprobar

[Índice del área y verbos disponibles](CLI_GESTIONAR_arranque.md).

Comprueba los documentos fuente publicados, docs/BOOTSTRAP.md y las salidas gestionadas frente a sus generaciones registradas; excluye los archivos locales AGENTS.md y CLAUDE.md y no escribe nada. Úselo tras cambios en las fuentes o la plantilla para revisar diferencias y recuperaciones de publicación pendientes.

Uso: `kaizen.py gestionar arranque comprobar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |

Ejemplo: `kaizen.py gestionar arranque comprobar --salida_json`
