<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar perfil

Perfiles de modo del propietario: crear, revisar y seleccionar.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Enumera los perfiles de modo del propietario con sus modos de permisos y sus raíces de escritura, o los que coinciden con un texto. Úselo al elegir o revisar perfiles. | [CLI_GESTIONAR_perfil_buscar.md](CLI_GESTIONAR_perfil_buscar.md) |
| `devolver` | Devuelve un perfil de modo del propietario por nombre con su modo de permisos, sus raíces de escritura y su resumen. Úselo al comprobar lo que permite un perfil. | [CLI_GESTIONAR_perfil_devolver.md](CLI_GESTIONAR_perfil_devolver.md) |
| `crear` | Ejecuta la acción del cuerpo sobre los perfiles de modo del propietario: establecer guarda el modo de permisos de un perfil, sus raíces de escritura bajo la raíz de datos, nunca db/, y su resumen, mientras listar y mostrar leen perfiles; `gestionar perfil revisar` y `gestionar perfil seleccionar` hacen lo mismo. Úselo cuando el propietario defina un nuevo perfil de modo. | [CLI_GESTIONAR_perfil_crear.md](CLI_GESTIONAR_perfil_crear.md) |
| `revisar` | Ejecuta la acción del cuerpo sobre los perfiles de modo del propietario: establecer cambia el modo de permisos de un perfil, sus raíces de escritura bajo la raíz de datos, nunca db/, o su resumen, mientras listar y mostrar leen perfiles; `gestionar perfil crear` y `gestionar perfil seleccionar` hacen lo mismo. Úselo cuando el propietario cambie un perfil existente. | [CLI_GESTIONAR_perfil_revisar.md](CLI_GESTIONAR_perfil_revisar.md) |
| `seleccionar` | Ejecuta la acción del cuerpo sobre los perfiles de modo del propietario: enumerarlos, mostrar uno o establecer uno, exactamente como `gestionar perfil crear` y `gestionar perfil revisar`. Úselo al leer o establecer el perfil que indique el propietario. | [CLI_GESTIONAR_perfil_seleccionar.md](CLI_GESTIONAR_perfil_seleccionar.md) |
