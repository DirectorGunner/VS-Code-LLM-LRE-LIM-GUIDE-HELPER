<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance respuesta

Respuestas a preguntas de alcance: cree una con el ID de la pregunta y revísela. Una respuesta fija la revisión actual del objetivo, programa, plan o registro de investigación al que se formuló la pregunta y registra answered_by como owner, model o joint, además del turno de sesión cuando se conoce. `buscar` enumera las preguntas respondidas de un registro.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Enumera las preguntas respondidas de un objetivo, programa, plan o registro de investigación, o busca respuestas por texto. Úselo al revisar las decisiones ya registradas de un registro antes de definir el alcance de su trabajo o delegarlo. | [CLI_ALCANCE_respuesta_buscar.md](CLI_ALCANCE_respuesta_buscar.md) |
| `devolver` | Devuelve una respuesta por el id de su pregunta con su texto, su atribución, la revisión fijada del registro y su evidencia. Úselo cuando deba leerse con exactitud una decisión registrada durante la especificación, por ejemplo antes de construir sobre ella. | [CLI_ALCANCE_respuesta_devolver.md](CLI_ALCANCE_respuesta_devolver.md) |
| `sin_responder` | Enumera cada pregunta abierta de todos los objetivos, programas, planes y registros de investigación, primero las formuladas más recientemente, una página a la vez en una terminal, o guarda la más reciente o la más antigua de ellas como un informe Markdown en generation/reports. Úselo al buscar decisiones aún pendientes antes de que el trabajo pueda continuar. | [CLI_ALCANCE_respuesta_sin_responder.md](CLI_ALCANCE_respuesta_sin_responder.md) |
| `crear` | Guarda la respuesta a una pregunta de alcance y fija la revisión actual del objetivo, programa, plan o registro de investigación al que se formuló, con atribución opcional a propietario, modelo o conjunto, el turno de sesión y una cita de evidencia. Úselo cuando el usuario o el modelo respondan una pregunta surgida durante la especificación. | [CLI_ALCANCE_respuesta_crear.md](CLI_ALCANCE_respuesta_crear.md) |
| `revisar` | Reemplaza la respuesta registrada a una pregunta de alcance, protegida opcionalmente por la revisión del registro y el hash del contenido de la pregunta leídos. Úselo cuando el usuario cambie una decisión o una respuesta se haya registrado mal. | [CLI_ALCANCE_respuesta_revisar.md](CLI_ALCANCE_respuesta_revisar.md) |
