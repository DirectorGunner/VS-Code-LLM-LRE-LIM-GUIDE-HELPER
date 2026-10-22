<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar precaución

Registros de PRECAUCIÓN, el último paso del proceso de lecciones: `crear` promueve una LECCIÓN, y tanto `crear` como `revisar` proceden únicamente con permiso explícito del propietario del proyecto, confirmado mediante una pregunta. `purgar` elimina por instrucción del propietario.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Busca PRECAUCIONES por texto o estado exacto, o enumera todas en orden. Úselo al revisar las lecciones que protegen el trabajo o al buscar una que revisar. | [CLI_GESTIONAR_precaución_buscar.md](CLI_GESTIONAR_precauci%C3%B3n_buscar.md) |
| `devolver` | Devuelve una PRECAUCIÓN por id con su lección y su estatus. Úselo cuando una fila de búsqueda o un informe mencione una PRECAUCIÓN y se necesite su texto completo. | [CLI_GESTIONAR_precaución_devolver.md](CLI_GESTIONAR_precauci%C3%B3n_devolver.md) |
| `crear` | Promueve una LECCIÓN a una PRECAUCIÓN con un título, un resumen, un cuerpo y un plan de corrección opcional, solo después de que el propietario confirme el permiso ante una pregunta. Úselo cuando el propietario decida que una lección validada debe proteger el trabajo futuro. | [CLI_GESTIONAR_precaución_crear.md](CLI_GESTIONAR_precauci%C3%B3n_crear.md) |
| `revisar` | Cambia el estatus, el resumen, el cuerpo o el plan de corrección de una PRECAUCIÓN, solo después de que el propietario confirme el permiso ante una pregunta. Úselo cuando el propietario resuelva, sustituya o reformule una PRECAUCIÓN. | [CLI_GESTIONAR_precaución_revisar.md](CLI_GESTIONAR_precauci%C3%B3n_revisar.md) |
| `purgar` | Elimina las PRECAUCIONES indicadas con sus revisiones y sus vínculos con sesiones, sin copia de seguridad. Úselo solo cuando el propietario pida eliminar esas PRECAUCIONES. | [CLI_GESTIONAR_precaución_purgar.md](CLI_GESTIONAR_precauci%C3%B3n_purgar.md) |
