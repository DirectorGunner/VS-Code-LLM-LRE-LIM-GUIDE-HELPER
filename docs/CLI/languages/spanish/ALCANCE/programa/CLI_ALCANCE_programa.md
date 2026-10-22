<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance programa

Un registro propio cuyo contenido es el manifiesto ordenado de ejecución de los registros exactos de plan e investigación de un grupo de planes, conservado por revisión. Cada miembro es una revisión exacta y fijada de un plan, y los miembros forman un arreglo ordenado: el execution_order de un miembro es su posición en la lista escrita, nunca una entrada, y `reordenar` mueve los miembros.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Busca programas por texto o enumera todos en orden. Úselo para localizar un programa existente antes de crear uno. | [CLI_ALCANCE_programa_buscar.md](CLI_ALCANCE_programa_buscar.md) |
| `devolver` | Devuelve un programa por id con su texto, sus miembros en orden de ejecución con sus revisiones fijadas y su id de revisión actual. Úselo al leer el manifiesto del programa o su id de revisión antes de revisarlo. | [CLI_ALCANCE_programa_devolver.md](CLI_ALCANCE_programa_devolver.md) |
| `crear` | Crea un programa: el manifiesto ordenado de ejecución de los registros de plan e investigación de un grupo de planes, cada uno fijado en una revisión exacta. Úselo cuando varios planes o registros de investigación deban ejecutarse en un orden establecido como un solo conjunto de trabajo. | [CLI_ALCANCE_programa_crear.md](CLI_ALCANCE_programa_crear.md) |
| `revisar` | Revisa el texto de un programa o el manifiesto de sus miembros, protegido por su id de revisión actual. Úselo cuando cambie la descripción del programa o un miembro deba fijarse a una revisión más reciente de su plan. | [CLI_ALCANCE_programa_revisar.md](CLI_ALCANCE_programa_revisar.md) |
| `reordenar` | Establece un nuevo orden de ejecución para todos los miembros de un programa, dado cada id de plan miembro una vez, y cada miembro conserva su revisión fijada. Úselo cuando los planes del programa deban ejecutarse en un orden distinto. | [CLI_ALCANCE_programa_reordenar.md](CLI_ALCANCE_programa_reordenar.md) |
| `recalcular_hash` | Vuelve a calcular los hashes de revisión almacenados de un programa y los hashes del manifiesto de sus miembros a partir de su contenido almacenado; las aprobaciones ancladas en un hash recalculado quedan obsoletas. Úselo cuando el content_hash_verified de un programa indique false aunque su contenido sea correcto. | [CLI_ALCANCE_programa_recalcular_hash.md](CLI_ALCANCE_programa_recalcular_hash.md) |
