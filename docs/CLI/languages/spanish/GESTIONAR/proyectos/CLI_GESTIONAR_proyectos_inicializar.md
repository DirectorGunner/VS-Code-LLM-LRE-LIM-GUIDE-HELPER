<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar proyectos inicializar

[Índice del área y verbos disponibles](CLI_GESTIONAR_proyectos.md).

Ejecutado desde dentro de una carpeta de proyecto en DEVROOT: crea o repara la carpeta de Kaizen del proyecto en DEVROOT/PROJECTS con sus carpetas, la configuración básica de Claude Code y Codex, los documentos iniciales y una nueva base de datos de control, la registra y vincula una carpeta de proyecto reemplazada con la carpeta de Kaizen existente. Úselo al comenzar a usar Kaizen en un proyecto, después de que su carpeta de Kaizen haya perdido partes o cuando un comando se rechace porque la carpeta del proyecto fue reemplazada.

La carpeta de Kaizen contiene db, work, docs, generation, user, runtime, lint y graph. Al volver a ejecutarse, crea solo lo que falta; tras un rechazo por discrepancia, vincula esta carpeta con la carpeta de Kaizen existente. No se escribe nada en la carpeta del proyecto.

Uso: `kaizen.py gestionar proyectos inicializar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |

Ejemplo: `kaizen.py gestionar proyectos inicializar --salida_json`
