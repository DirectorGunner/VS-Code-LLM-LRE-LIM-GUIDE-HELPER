<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar arranque generar

[Índice del área y verbos disponibles](CLI_GESTIONAR_arranque.md).

Escribe AGENTS.md y CLAUDE.md a partir de las secciones de la generación de arranque más reciente, el texto de las reglas de la generación de doctrina más reciente y la lista de divulgación progresiva, y se rechaza nombrando la diferencia cuando las reglas citadas y las reglas aprobadas marcadas para cada sesión no coinciden. Úselo después de registrar una nueva generación de arranque o de doctrina, para actualizar los archivos de instrucciones.

Uso: `kaizen.py gestionar arranque generar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |

Ejemplo: `kaizen.py gestionar arranque generar --salida_json`
