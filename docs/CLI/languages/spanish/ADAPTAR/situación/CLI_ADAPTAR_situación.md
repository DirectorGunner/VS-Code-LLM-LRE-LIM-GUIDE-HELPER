<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar situación

El estado actual del ciclo ADAPTAR alrededor de un objetivo, programa, plan o registro de investigación, calculado a partir de los estados de los registros en una sola lectura y sin almacenarse en ningún lugar.

`informar` recorre la jerarquía desde el id proporcionado: el estado del registro, sus elementos contados por estado, el último elemento completado según el orden, el siguiente elemento abierto, la transición de estado que puede realizar el registro, la ruta superior y los impedimentos abiertos y las lecciones activas de las tareas inferiores; un registro sobre un elemento de trabajo anida el informe de ese elemento. `buscar` enumera los registros que acepta el informe, comenzando por los modificados más recientemente, para quien ya no conserva el id. El informe no incluye decisiones ni autorización: estas permanecen en los cuerpos de los registros y en la raíz de trabajo.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Enumera los registros que acepta el informe de situación, primero los modificados más recientemente. Úselo cuando ya no se conozca el id del registro sobre el que informar. | [CLI_ADAPTAR_situación_buscar.md](CLI_ADAPTAR_situaci%C3%B3n_buscar.md) |
| `informar` | Informa el estado actual del ciclo ADAPTAR alrededor de un objetivo, programa, plan o registro de investigación, calculado en una sola lectura y sin almacenarse en ningún lugar: su estado, sus elementos por estado, el último elemento completado y el siguiente abierto, la transición de estado que puede tomar, la ruta de registros que lo contienen, y los impedimentos abiertos y las lecciones activas de las tareas que tiene debajo. Úselo al reanudar el trabajo o al comprobar el avance de un registro. | [CLI_ADAPTAR_situación_informar.md](CLI_ADAPTAR_situaci%C3%B3n_informar.md) |
