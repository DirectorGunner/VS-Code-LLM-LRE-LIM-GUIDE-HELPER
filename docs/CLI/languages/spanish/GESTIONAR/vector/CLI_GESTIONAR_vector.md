<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar vector

Generaciones de almacenes vectoriales: reconstruir, activar, conciliar y depurar. Reconstruir escribe vectores de archivos completos y fragmentos de fuentes en contenido consultable, con límites opcionales de selección de archivos. La cobertura parcial puede reanudarse; la activación requiere perfiles completos y compatibles y confirmación del propietario. Depurar elimina las filas de vectores y estado de un perfil inactivo.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Informa el estado de construcción, perfil y capacidad del almacén de vectores de código con sus advertencias, o las filas que coinciden con un texto; no busca en el código. Úselo al comprobar la cobertura vectorial antes de confiar en la búsqueda de vectores de código. | [CLI_GESTIONAR_vector_buscar.md](CLI_GESTIONAR_vector_buscar.md) |
| `reconstruir` | Incrusta los archivos del proyecto como vectores de archivos completos y de fragmentos de fuentes en contenido consultable, opcionalmente acotado por un prefijo de ruta o un límite de archivos, y reanuda la cobertura parcial. Úselo después de cambios en el código, cuando `gestionar vector buscar` informe cobertura faltante o desactualizada. | [CLI_GESTIONAR_vector_reconstruir.md](CLI_GESTIONAR_vector_reconstruir.md) |
| `activar` | Sondea y activa una revisión exacta del modelo reordenador para la búsqueda de vectores de código, la revisión configurada cuando no se indica ninguna. Úselo después de instalar una nueva revisión del reordenador. | [CLI_GESTIONAR_vector_activar.md](CLI_GESTIONAR_vector_activar.md) |
| `conciliar` | Hace converger la partición vectorial con el inventario de control: elimina el contenido y las filas de estado de los archivos que salieron de él, agrega las filas de estado que faltan y borra un marcador obsoleto de interrupción de construcción. Úselo cuando `gestionar vector buscar` informe desviaciones entre la partición y el inventario. | [CLI_GESTIONAR_vector_conciliar.md](CLI_GESTIONAR_vector_conciliar.md) |
| `depurar` | Elimina las filas de incrustación y de estado de un perfil vectorial inactivo; se rechaza el perfil activo. Úselo cuando los vectores de un perfil de incrustación sustituido ya no se necesiten. | [CLI_GESTIONAR_vector_depurar.md](CLI_GESTIONAR_vector_depurar.md) |
