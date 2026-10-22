<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar configuración

Registra lo que contiene `configuration.toml` como generaciones (`sincronizar`) y elimina todas salvo la más reciente (`depurar`). El archivo sigue siendo la única autoridad; las generaciones registradas permiten a un operador ver el valor anterior de una opción.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Enumera las generaciones de configuración registradas, primero la más reciente. Úselo al elegir una generación para leer o comparar. | [CLI_GESTIONAR_configuración_buscar.md](CLI_GESTIONAR_configuraci%C3%B3n_buscar.md) |
| `devolver` | Devuelve una generación de configuración registrada por id con cada valor que contenía o, dada una clave de ajuste, el valor de esa clave en cada generación. Úselo al comprobar cuál era antes el valor de un ajuste. | [CLI_GESTIONAR_configuración_devolver.md](CLI_GESTIONAR_configuraci%C3%B3n_devolver.md) |
| `sincronizar` | Registra lo que contiene ahora configuration.toml como una nueva generación; el archivo sigue siendo la única autoridad. Úselo después de editar configuration.toml, cuando `verificar configuración comprobar` informe que el archivo difiere de la generación más reciente. | [CLI_GESTIONAR_configuración_sincronizar.md](CLI_GESTIONAR_configuraci%C3%B3n_sincronizar.md) |
| `depurar` | Elimina todas las generaciones de configuración registradas salvo la más reciente, con sus ajustes. Úselo cuando el historial registrado de configuration.toml ya no se necesite. | [CLI_GESTIONAR_configuración_depurar.md](CLI_GESTIONAR_configuraci%C3%B3n_depurar.md) |
