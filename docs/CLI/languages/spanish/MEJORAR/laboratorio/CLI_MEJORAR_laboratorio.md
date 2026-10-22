<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py mejorar laboratorio

Experimentos del laboratorio de mejora: proponer, ejecutar dentro de una superficie de escritura declarada y registrar.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Enumera las propuestas del laboratorio, primero las de mayor prioridad y luego las más antiguas, con los dictámenes del propietario y del evaluador, o las que coinciden con un texto o un estatus exacto. Úselo al elegir qué propuesta evaluar, decidir o promover. | [CLI_MEJORAR_laboratorio_buscar.md](CLI_MEJORAR_laboratorio_buscar.md) |
| `devolver` | Devuelve una propuesta del laboratorio por id con el texto de su variante, el dictamen y la prioridad del propietario, y el par sugerido por el evaluador. Úselo al revisar una propuesta antes de registrar una decisión sobre ella. | [CLI_MEJORAR_laboratorio_devolver.md](CLI_MEJORAR_laboratorio_devolver.md) |
| `proponer` | Registra una variante candidata de un contrato de tarea como propuesta de mejora, con estatus proposed y sin dictamen ni prioridad; no se aplica nada. Úselo cuando una idea para realizar mejor la tarea de un contrato deba evaluarse contra los casos del laboratorio. | [CLI_MEJORAR_laboratorio_proponer.md](CLI_MEJORAR_laboratorio_proponer.md) |
| `ejecutar` | Pide al backend de texto configurado que evalúe las propuestas de un contrato contra sus casos del laboratorio, 50 como máximo o el límite indicado, opcionalmente de una sola categoría, y guarda un sí o no orientativo por propuesta con la prioridad más fuerte que sugirió algún caso. Nunca cambia el estatus de una propuesta ni el dictamen del propietario. Úselo después de proponer variantes para un contrato, para obtener la opinión del evaluador antes de que decida el propietario. | [CLI_MEJORAR_laboratorio_ejecutar.md](CLI_MEJORAR_laboratorio_ejecutar.md) |
| `registrar` | Establece juntos el dictamen del propietario, sí o no, y la prioridad de una propuesta del laboratorio, separados de la sugerencia del evaluador. Úselo cuando el propietario decida una propuesta después de leer el juicio orientativo del laboratorio. | [CLI_MEJORAR_laboratorio_registrar.md](CLI_MEJORAR_laboratorio_registrar.md) |
