<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar motores

Crea, renombra, elimina y ejecuta campañas de Reprose sobre directorios de documentos. Los archivos de una campaña residen en generation/reprose/campaigns/<campaign ID>/ y su trabajo en work/<campaign ID>/. Exactamente una opción de acción selecciona lo que sucede, por lo que aquí nada acepta un archivo de contenido ni selecciona un registro por ID.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `reprose` | Reformula y adapta documentación para modelos de inferencia: los manuales técnicos pasan a ser referencia de habilidades, y la documentación se adecua a los modelos cuando la recuperación y las relaciones del grafo eligen qué archivo cargan en su contexto. Crea, renombra, elimina, enumera, busca y ejecuta campañas de Reprose, cuyos trabajadores de Codex o Claude Code bajo un controlador de IA reescriben una carpeta de documentos Markdown y la adaptan en una habilidad cuyos nombres de carpeta y archivo dicen qué contiene cada archivo; apaga, detiene y recupera sus lanzamientos, y previsualiza y activa sus plantillas de contenido. Úselo para reformular o adaptar documentación o controlar campañas en curso. | [CLI_GESTIONAR_motores_reprose.md](CLI_GESTIONAR_motores_reprose.md) |
