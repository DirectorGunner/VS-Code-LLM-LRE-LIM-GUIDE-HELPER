<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar flujo_de_trabajo

Registro de flujos de trabajo: inscribir y conciliar. Ejecutar un flujo de trabajo corresponde a ADAPTAR.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Enumera los flujos de trabajo registrados, o los que coinciden con un texto. Úselo al buscar un id de flujo de trabajo para ejecutar o inspeccionar. | [CLI_GESTIONAR_flujo_de_trabajo_buscar.md](CLI_GESTIONAR_flujo_de_trabajo_buscar.md) |
| `devolver` | Devuelve un flujo de trabajo registrado por id con su ruta, su hash y sus notas. Úselo al inspeccionar un flujo de trabajo antes de ejecutarlo. | [CLI_GESTIONAR_flujo_de_trabajo_devolver.md](CLI_GESTIONAR_flujo_de_trabajo_devolver.md) |
| `inscribir` | Registra un archivo JSON de grafo de prompt de ComfyUI como artefacto de flujo de trabajo con hash después de comprobar que se analiza correctamente, opcionalmente vinculado a una tarea. Úselo cuando un nuevo flujo de trabajo de imagen o de medios deba poder ejecutarse. | [CLI_GESTIONAR_flujo_de_trabajo_inscribir.md](CLI_GESTIONAR_flujo_de_trabajo_inscribir.md) |
| `conciliar` | Sondea el punto de conexión de ComfyUI y valida cada grafo de flujo de trabajo registrado contra su inventario de nodos activo, e informa cada grafo que el servidor rechaza. Úselo después de actualizar ComfyUI o sus nodos personalizados. | [CLI_GESTIONAR_flujo_de_trabajo_conciliar.md](CLI_GESTIONAR_flujo_de_trabajo_conciliar.md) |
