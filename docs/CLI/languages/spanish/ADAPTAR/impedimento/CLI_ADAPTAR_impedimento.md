<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar impedimento

Impedimentos del trabajo del plan al que pertenecen: `crear` abre uno cuando algo en el código detiene la tarea, y `resolver`, `reabrir` y `sustituir` cambian su estado a medida que cambia el trabajo. Un impedimento se corrige en el código y nunca ingresa al proceso de lecciones.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Busca impedimentos por texto o enumera todos en orden. Úselo antes de abrir un impedimento, para comprobar si el problema del código ya está registrado, o al retomar trabajo bloqueado. | [CLI_ADAPTAR_impedimento_buscar.md](CLI_ADAPTAR_impedimento_buscar.md) |
| `devolver` | Devuelve un impedimento por id con su tarea, su categoría, su estado y sus eventos. Úselo cuando una fila de búsqueda, un informe de situación o una tarea mencione un impedimento y se necesite su detalle. | [CLI_ADAPTAR_impedimento_devolver.md](CLI_ADAPTAR_impedimento_devolver.md) |
| `crear` | Abre un impedimento sobre una revisión de tarea cuando algo en el código detiene la tarea. Úselo cuando el trabajo no pueda continuar por un defecto, una pieza faltante o una dependencia que falla en el código; un problema del desempeño propio de un modelo de IA es en cambio un APRENDIZAJE, y un impedimento se corrige en el código. | [CLI_ADAPTAR_impedimento_crear.md](CLI_ADAPTAR_impedimento_crear.md) |
| `resolver` | Resuelve la ocurrencia actual de un impedimento con el motivo; un impedimento de categoría falla_terminal además necesita el id_de_evaluación de la investigación y el evento más reciente visto, las demás categorías conservan su autoridad de resolución existente y los hallazgos por sí solos nunca lo resuelven. Úselo cuando el problema del código que detuvo una tarea se haya corregido y verificado. | [CLI_ADAPTAR_impedimento_resolver.md](CLI_ADAPTAR_impedimento_resolver.md) |
| `reabrir` | Reabre un impedimento después de haberse resuelto o sustituido, con el motivo, protegido por el evento de impedimento más reciente visto. Úselo cuando el problema del código que registró vuelva o su corrección resulte incompleta. | [CLI_ADAPTAR_impedimento_reabrir.md](CLI_ADAPTAR_impedimento_reabrir.md) |
| `sustituir` | Marca un impedimento como sustituido con el motivo, protegido por el evento de impedimento más reciente visto. Úselo cuando un impedimento más reciente o un trabajo modificado reemplace el problema que describía. | [CLI_ADAPTAR_impedimento_sustituir.md](CLI_ADAPTAR_impedimento_sustituir.md) |
