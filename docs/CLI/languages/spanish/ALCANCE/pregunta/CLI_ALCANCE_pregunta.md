<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance pregunta

Preguntas de alcance surgidas durante la especificación y formuladas a un objetivo, programa, plan o registro de investigación: preguntar y revisar. `preguntar` identifica el registro mediante record_id y fija su revisión actual; `buscar` enumera las preguntas formuladas a un registro. Las respuestas son registros propios bajo el área `respuesta`.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Enumera las preguntas formuladas a un objetivo, programa, plan o registro de investigación, o busca preguntas por texto o estado. Úselo al revisar lo que sigue abierto en un registro antes de seguir definiendo el alcance. | [CLI_ALCANCE_pregunta_buscar.md](CLI_ALCANCE_pregunta_buscar.md) |
| `devolver` | Devuelve una pregunta de alcance por id con su texto, su estado, su hash del contenido y la revisión del registro a la que está fijada. Úselo cuando responder, revisar o sustituir una pregunta requiera su forma actual exacta. | [CLI_ALCANCE_pregunta_devolver.md](CLI_ALCANCE_pregunta_devolver.md) |
| `preguntar` | Registra una pregunta de alcance formulada a un objetivo, programa, plan o registro de investigación y fija la revisión actual de ese registro. Úselo cuando el trabajo de especificación necesite una decisión del usuario, para que la pregunta y luego su respuesta queden unidas al registro. | [CLI_ALCANCE_pregunta_preguntar.md](CLI_ALCANCE_pregunta_preguntar.md) |
| `revisar` | Reformula una pregunta de alcance, o la sustituye con un motivo, protegida por la revisión del registro y el hash del contenido de la pregunta. Úselo cuando una pregunta se haya formulado mal o ya no se aplique. | [CLI_ALCANCE_pregunta_revisar.md](CLI_ALCANCE_pregunta_revisar.md) |
