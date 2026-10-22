<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py verificar lección

Registros de LECCIÓN: se crean a partir de un APRENDIZAJE cuya causa raíz quedó establecida mediante investigación suficiente; incluyen esa causa raíz, la explicación que descarta la evidencia y los archivos que permiten distinguirlas, cada uno leído y con su hash calculado al promoverlo. Una LECCIÓN se redacta para que la revise el propietario y se convierte en PRECAUCIÓN solo por decisión suya. `rastrear` recorre la cadena registrada de una lección.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Busca LECCIONES por texto o estado exacto, o enumera todas en orden. Úselo antes de promover un APRENDIZAJE, para encontrar una lección que repita, o al revisar las lecciones que esperan al propietario. | [CLI_VERIFICAR_lección_buscar.md](CLI_VERIFICAR_lecci%C3%B3n_buscar.md) |
| `devolver` | Devuelve una LECCIÓN por id con su causa raíz, la alternativa descartada, su evidencia y su estatus. Úselo cuando una fila de búsqueda, una traza o un informe mencione una lección y se necesite su detalle. | [CLI_VERIFICAR_lección_devolver.md](CLI_VERIFICAR_lecci%C3%B3n_devolver.md) |
| `crear` | Promueve un APRENDIZAJE a una LECCIÓN cuando la investigación ha establecido su causa raíz, y registra esa causa, la explicación que la evidencia descarta y los archivos que distinguen ambas, cada uno leído y con su hash calculado al promoverlo. Úselo cuando se demuestre la causa de un problema de desempeño del modelo; la lección espera entonces al propietario y se convierte en PRECAUCIÓN solo por decisión suya. | [CLI_VERIFICAR_lección_crear.md](CLI_VERIFICAR_lecci%C3%B3n_crear.md) |
| `rastrear` | Devuelve en una sola lectura una LECCIÓN con el APRENDIZAJE del que se promovió y la PRECAUCIÓN promovida a partir de ella cuando existe. Úselo al comprobar de dónde proviene una lección o si el propietario la promovió. | [CLI_VERIFICAR_lección_rastrear.md](CLI_VERIFICAR_lecci%C3%B3n_rastrear.md) |
