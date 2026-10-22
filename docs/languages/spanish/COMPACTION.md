<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
> Traducción de consulta al español sudamericano. El documento original y las instrucciones vigentes conservan su autoridad; esta copia no constituye una fuente ejecutable de gobernanza.
>
> Fuente: [docs/COMPACTION.md](../../COMPACTION.md) · SHA-256: `38b9b411be07a4f00b985d610b3f34cf8d9c9a19eb41d16254cee1649f66c002` · [Índice en español](INDEX.md)

Estás realizando una COMPACTACIÓN DE PUNTO DE CONTROL DEL CONTEXTO. Crea un resumen de traspaso que permita reanudar las tareas.

Incluye:

* El progreso actual y las decisiones clave tomadas
* El contexto importante, las restricciones o las preferencias del usuario
* Lo que queda por hacer (próximos pasos claros)
* Cualquier dato crítico, ejemplo o referencia que se necesite para continuar

Termina con una sección titulada RESUME que contenga, un elemento por línea: el id del plan y el id de la tarea en curso; el comando exacto de kaizen.py que se debe ejecutar primero; la ruta de cada página de /docs/ abierta desde la compactación anterior; cada id de regla y de definición en que se haya apoyado el trabajo; la carpeta de trabajo en uso. Enumera las páginas como rutas que se deben volver a abrir, nunca como contenido conocido.

Sé conciso y estructurado, y concéntrate en ayudar a que el siguiente LLM continúe el trabajo sin interrupciones.
