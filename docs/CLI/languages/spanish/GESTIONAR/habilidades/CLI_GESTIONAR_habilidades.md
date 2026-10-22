<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar habilidades

Ciclo de vida del almacén de habilidades: inscribir, reconstruir y conciliar. `reconstruir` planifica el INDEX.md del almacén y nunca una ruta del anfitrión. `conciliar` planifica la instantánea validada del contexto de habilidades del almacén, informa si cada interfaz de anfitrión contiene el mismo conjunto de enlaces y aplica la instantánea a la base de datos de control una vez confirmado el hash del plan. Editar fuentes de habilidades es trabajo de ADAPTAR perteneciente a un plan.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Informa el estado de validación y de enlaces de cada habilidad del almacén en los anfitriones, o solo de las habilidades indicadas. Úselo al comprobar qué habilidades son válidas y están enlazadas. | [CLI_GESTIONAR_habilidades_buscar.md](CLI_GESTIONAR_habilidades_buscar.md) |
| `inscribir` | Planifica, o aplica sobre el hash del plan confirmado, los enlaces que exponen las habilidades del almacén a Codex, a Claude Code o a ambos, para una habilidad o para todas, o con acción estado informa los enlaces actuales. Úselo cuando una habilidad deba quedar disponible para un anfitrión. | [CLI_GESTIONAR_habilidades_inscribir.md](CLI_GESTIONAR_habilidades_inscribir.md) |
| `reconstruir` | Planifica, o aplica sobre el hash del plan confirmado, el INDEX.md del almacén de habilidades para una habilidad o para todas; nunca escribe una ruta del anfitrión. Úselo después de agregar, renombrar o quitar una habilidad del almacén. | [CLI_GESTIONAR_habilidades_reconstruir.md](CLI_GESTIONAR_habilidades_reconstruir.md) |
| `conciliar` | Planifica, o aplica sobre el hash del plan confirmado, la instantánea validada del contexto de habilidades del almacén en la base de datos de control, e informa si cada interfaz de anfitrión contiene el mismo conjunto de enlaces. Úselo después de que cambien las habilidades, cuando `verificar habilidad comprobar` informe que la instantánea no está vigente. | [CLI_GESTIONAR_habilidades_conciliar.md](CLI_GESTIONAR_habilidades_conciliar.md) |
