<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar modelo

Modelos locales y puntos de conexión remotos de modelos. `inscribir` vuelve a vincular un modelo local en el catálogo del espacio de trabajo o registra un punto de conexión remoto con los carriles que sirve y una prioridad de conmutación por fallo. `buscar` y `devolver` leen puntos de conexión, `sondear` mide backends locales y puntos de conexión, `purgar` elimina un punto de conexión y `conciliar` comprueba el catálogo. La identidad del modelo se mide mediante sondeo y nunca se acepta solo por declaración de quien invoca.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Enumera los puntos de conexión de modelos registrados, o los que coinciden con un texto. Úselo al buscar un id de punto de conexión o revisar qué puntos de conexión sirven cada carril. | [CLI_GESTIONAR_modelo_buscar.md](CLI_GESTIONAR_modelo_buscar.md) |
| `devolver` | Devuelve un punto de conexión de modelo registrado por id con sus carriles, su modelo, su prioridad, su salud y su último sondeo. Úselo al comprobar la configuración o la salud de un punto de conexión. | [CLI_GESTIONAR_modelo_devolver.md](CLI_GESTIONAR_modelo_devolver.md) |
| `inscribir` | Vuelve a vincular un modelo local en el catálogo del espacio de trabajo o, dados campos de punto de conexión, registra un punto de conexión remoto compatible con OpenAI con los carriles que sirve y una prioridad de conmutación por fallo. Úselo al agregar una fuente de modelos. | [CLI_GESTIONAR_modelo_inscribir.md](CLI_GESTIONAR_modelo_inscribir.md) |
| `sondear` | Sondea la disponibilidad de modelos y guarda la salud y los modelos anunciados de cada punto de conexión: uno con --id o, si no, los backends locales configurados, cargando pesos donde haga falta, y cada punto de conexión habilitado. Úselo después de registrar un punto de conexión o cuando falle un carril de modelo. | [CLI_GESTIONAR_modelo_sondear.md](CLI_GESTIONAR_modelo_sondear.md) |
| `conciliar` | Comprueba el catálogo local de modelos del espacio de trabajo, o con acción volver_a_vincular o eliminar cambia la entrada de un modelo local. Úselo cuando los archivos de modelos locales se hayan movido o una llamada a un modelo no encuentre sus pesos. | [CLI_GESTIONAR_modelo_conciliar.md](CLI_GESTIONAR_modelo_conciliar.md) |
| `purgar` | Elimina por id un punto de conexión remoto de modelo registrado. Úselo cuando se retire un punto de conexión. | [CLI_GESTIONAR_modelo_purgar.md](CLI_GESTIONAR_modelo_purgar.md) |
