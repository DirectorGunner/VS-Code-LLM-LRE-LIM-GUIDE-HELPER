<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar arnés

El registro duradero de interfaces de control capaces de administrar un ciclo de conversación. `conciliar` es el único escritor del registro. `estatus` devuelve el estado del arnés: desviaciones de doctrina, los documentos definitorios cuyos bytes ya no coinciden con la sincronización de doctrina servida y el trabajo pendiente como cantidades de objetivos, programas y planes ready, registros activos de APRENDIZAJE, LECCIÓN y PRECAUCIÓN e impedimentos abiertos, en una sola lectura sin escrituras. Una opción de sección amplía su cantidad a los registros pendientes como id y título, y las opciones pueden combinarse.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Busca arneses registrados por texto o los enumera en orden. Úselo al consultar qué arneses están registrados. | [CLI_GESTIONAR_arnés_buscar.md](CLI_GESTIONAR_arn%C3%A9s_buscar.md) |
| `devolver` | Devuelve un arnés registrado por id con sus datos medidos. Úselo cuando se necesiten la versión o las capacidades registradas de un arnés. | [CLI_GESTIONAR_arnés_devolver.md](CLI_GESTIONAR_arn%C3%A9s_devolver.md) |
| `conciliar` | Sondea cada interfaz de control conocida capaz de administrar un ciclo de conversación, como Kaizen, Claude Code y Codex, y registra sus datos medidos; es el único escritor del registro de arneses. Úselo después de instalar o actualizar un arnés. | [CLI_GESTIONAR_arnés_conciliar.md](CLI_GESTIONAR_arn%C3%A9s_conciliar.md) |
| `estatus` | Informa las desviaciones de doctrina, los documentos definitorios cuyos bytes ya no coinciden con la doctrina servida, los archivos de paquete de idioma cuyos textos recurren al inglés o a sus nombres canónicos y las claves que ningún archivo de paquete declara, y el trabajo pendiente como cantidades de objetivos, programas y planes ready, lecciones activas e impedimentos abiertos, en una sola lectura que no escribe ningún registro; una opción de sección enumera los registros de esa sección. Úselo al comenzar una sesión y siempre que deba decidir en qué trabajar a continuación. | [CLI_GESTIONAR_arnés_estatus.md](CLI_GESTIONAR_arn%C3%A9s_estatus.md) |
