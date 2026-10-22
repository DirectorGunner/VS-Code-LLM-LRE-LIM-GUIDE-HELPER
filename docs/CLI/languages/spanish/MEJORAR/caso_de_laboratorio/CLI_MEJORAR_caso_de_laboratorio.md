<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py mejorar caso_de_laboratorio

Casos pertenecientes al laboratorio de mejora. Cree un caso, inspecciónelo o busque su rúbrica; la evaluación de propuestas permanece en mejorar laboratorio ejecutar.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Busca casos del laboratorio por texto o estatus exacto, o enumera todos en orden. Úselo antes de crear un caso, para encontrar uno existente, o al elegir los casos que deben cumplir las variantes de un contrato. | [CLI_MEJORAR_caso_de_laboratorio_buscar.md](CLI_MEJORAR_caso_de_laboratorio_buscar.md) |
| `devolver` | Devuelve un caso del laboratorio por id con su categoría, su alcance, su estatus, su ruta de datos de prueba y su comportamiento esperado. Úselo al leer lo que espera un caso antes de proponer o evaluar variantes. | [CLI_MEJORAR_caso_de_laboratorio_devolver.md](CLI_MEJORAR_caso_de_laboratorio_devolver.md) |
| `crear` | Registra un caso del laboratorio: un título y un resumen con una categoría, un alcance, un estatus, una ruta de datos de prueba y un comportamiento esperado en JSON opcionales, contra el que `mejorar laboratorio ejecutar` evalúa las propuestas. Úselo cuando un contrato de tarea necesite un caso concreto que sus variantes deban resolver. | [CLI_MEJORAR_caso_de_laboratorio_crear.md](CLI_MEJORAR_caso_de_laboratorio_crear.md) |
