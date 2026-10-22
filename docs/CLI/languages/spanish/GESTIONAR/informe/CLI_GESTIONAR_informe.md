<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar informe

Crea y recupera informes generados sobre el trabajo registrado, por clase de registro, período o tema.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Busca informes guardados por clase o texto, primero los más recientes, con el id, la ruta, el resumen y el hash de cada informe, sin generar ninguno. Úselo antes de crear un informe, para encontrar uno existente. | [CLI_GESTIONAR_informe_buscar.md](CLI_GESTIONAR_informe_buscar.md) |
| `devolver` | Devuelve el id, la clase, el alcance, la ruta, el resumen y el hash de un informe guardado; su contenido está en el archivo de esa ruta. Úselo cuando se cite un informe por id. | [CLI_GESTIONAR_informe_devolver.md](CLI_GESTIONAR_informe_devolver.md) |
| `crear` | Genera un informe a partir del trabajo registrado: un inventario de tareas, el libro de registro, lecciones, evidencia, casos del laboratorio, fuentes o antipatrones, un período semanal, mensual o anual, o un tema, y guarda su ruta y su hash. Úselo cuando el propietario pida un resumen del trabajo registrado. | [CLI_GESTIONAR_informe_crear.md](CLI_GESTIONAR_informe_crear.md) |
