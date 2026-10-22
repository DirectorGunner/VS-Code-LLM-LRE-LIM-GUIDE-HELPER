<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar configuración sincronizar

[Índice del área y verbos disponibles](CLI_GESTIONAR_configuraci%C3%B3n.md).

Registra lo que contiene ahora configuration.toml como una nueva generación; el archivo sigue siendo la única autoridad. Úselo después de editar configuration.toml, cuando `verificar configuración comprobar` informe que el archivo difiere de la generación más reciente.

Uso: `kaizen.py gestionar configuración sincronizar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |

Ejemplo: `kaizen.py gestionar configuración sincronizar --salida_json`
