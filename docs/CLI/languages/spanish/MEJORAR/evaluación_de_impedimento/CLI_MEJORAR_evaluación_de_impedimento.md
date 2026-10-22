<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py mejorar evaluación_de_impedimento

Investigue un impedimento del código con observaciones, evidencia, hallazgos y limitaciones inmutables. La búsqueda requiere un ID de impedimento. Registrar hallazgos nunca resuelve el impedimento.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Enumera las investigaciones de un impedimento, dado su id, primero las más recientes. Úselo antes de investigar de nuevo un impedimento, para leer lo que encontraron las investigaciones anteriores. | [CLI_MEJORAR_evaluación_de_impedimento_buscar.md](CLI_MEJORAR_evaluaci%C3%B3n_de_impedimento_buscar.md) |
| `devolver` | Devuelve una investigación de impedimento por id con su pregunta, su método, sus observaciones, sus hallazgos, sus limitaciones, sus sujetos y su evidencia. Úselo al resolver un impedimento o al revisar por qué se despejó. | [CLI_MEJORAR_evaluación_de_impedimento_devolver.md](CLI_MEJORAR_evaluaci%C3%B3n_de_impedimento_devolver.md) |
| `crear` | Registra una investigación de un impedimento del código, vinculada a su evento actual y a la revisión de su tarea: la pregunta, el método, las observaciones, los hallazgos y las limitaciones, con los archivos probados y la evidencia registrada, cada uno comprobado contra su sha256. No ejecuta comprobaciones y nunca resuelve el impedimento. Úselo después de reproducir o comprobar la condición de un impedimento y registrar la evidencia, antes de `adaptar impedimento resolver`, que necesita el id de la investigación. | [CLI_MEJORAR_evaluación_de_impedimento_crear.md](CLI_MEJORAR_evaluaci%C3%B3n_de_impedimento_crear.md) |
