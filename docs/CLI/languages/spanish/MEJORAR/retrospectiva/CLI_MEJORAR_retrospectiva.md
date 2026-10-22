<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py mejorar retrospectiva

El registro especulativo del proceso: `crear` abre uno sobre el registro al que se refiere y `revisar` agrega la versión siguiente, dejando una fila vigente. Una retrospectiva se redacta para comprender algo en lugar de informar, y puede contener ninguna, una o varias hipótesis y cambios propuestos. Informar lo realizado y observado corresponde a `gestionar informe`, y no abre nada por sí mismo: lo cita el objetivo que el propietario crea en Alcance.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Busca retrospectivas por texto o las enumera en orden. Úselo antes de abrir una retrospectiva sobre un registro, para continuar una existente en lugar de comenzar otra. | [CLI_MEJORAR_retrospectiva_buscar.md](CLI_MEJORAR_retrospectiva_buscar.md) |
| `devolver` | Devuelve una retrospectiva por id con su anclaje, sus notas, sus hipótesis y sus cambios propuestos. Úselo al continuar o revisar una retrospectiva. | [CLI_MEJORAR_retrospectiva_devolver.md](CLI_MEJORAR_retrospectiva_devolver.md) |
| `crear` | Abre una retrospectiva sobre el registro al que se refiere: notas sobre lo que se ha comprendido hasta ahora, con hipótesis sin verificar y cambios propuestos opcionales. Úselo al averiguar por qué ocurrió algo o cómo podría mejorar un proceso; un informe de lo realizado corresponde a `gestionar informe`. | [CLI_MEJORAR_retrospectiva_crear.md](CLI_MEJORAR_retrospectiva_crear.md) |
| `revisar` | Agrega la versión siguiente de una retrospectiva con nuevas notas, hipótesis o cambios propuestos, dejando una sola versión vigente. Úselo cuando el razonamiento de una retrospectiva avance. | [CLI_MEJORAR_retrospectiva_revisar.md](CLI_MEJORAR_retrospectiva_revisar.md) |
| `purgar` | Elimina las retrospectivas indicadas sin copia de seguridad; se rechaza una versión cuyo reemplazo no se indique también, de modo que una cadena se purga entera desde la versión indicada en adelante. Úselo solo cuando el propietario pida eliminar esas retrospectivas. | [CLI_MEJORAR_retrospectiva_purgar.md](CLI_MEJORAR_retrospectiva_purgar.md) |
