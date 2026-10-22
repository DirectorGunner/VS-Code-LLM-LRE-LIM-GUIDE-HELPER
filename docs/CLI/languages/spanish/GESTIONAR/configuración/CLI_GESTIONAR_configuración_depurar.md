<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar configuración depurar

[Índice del área y verbos disponibles](CLI_GESTIONAR_configuraci%C3%B3n.md).

Elimina todas las generaciones de configuración registradas salvo la más reciente, con sus ajustes. Úselo cuando el historial registrado de configuration.toml ya no se necesite.

Uso: `kaizen.py gestionar configuración depurar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |

Ejemplo: `kaizen.py gestionar configuración depurar --salida_json`
