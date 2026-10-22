<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar delegación preparar

Lea el [flujo de trabajo del área y los requisitos previos compartidos](CLI_ADAPTAR_delegaci%C3%B3n.md) antes de utilizar este comando.

Guarda un paquete de asignación para un programa, plan, registro de investigación, tarea o tareas elegidas, vinculado a la especificación de diseño acordada con el usuario y a sus revisiones de origen. Úselo al entregar trabajo acotado a un subagente u otro agente trabajador, una vez registradas las decisiones del usuario y vinculada la especificación al plan.

Antes de preparar:
Registre las decisiones del usuario mediante alcance pregunta preguntar y alcance respuesta crear. Las fuentes vinculantes deben ser preguntas respondidas atribuidas a owner o joint; el material producido solo por el modelo es evidencia de apoyo.
El agente principal organiza esas decisiones en un núcleo y archivos condicionales completos dentro de su directorio asignado en work/. La CLI comprueba y conserva el paquete.

El manifiesto de especificación es un archivo JSON que contiene:
    format: 1
    core: {path, sha256}
    sections: [{key, path, sha256, covers, load_when}]
    sources: [{id, content_hash, record_id, revision_id, role}]
    coverage: [{source_id, requirement, targets}]
Las rutas son relativas al manifiesto. Cada sección indica qué abarca y cuándo debe leerse. Una fuente identifica su fila de preguntas y respuestas, la revisión y el hash coincidentes y el rol binding o supporting. La cobertura asigna cada requisito de fuente vinculante a core o a las claves de secciones.

Vincule el manifiesto al plan; reemplace los IDs de ejemplo y la ruta WORK:
    kaizen.py alcance plan revisar --id PLAN_ID --entrada_json binding.json
binding.json:
    {
      "id_de_revisión_esperada": "CURRENT_PLAN_REVISION_ID",
      "ruta_de_especificación_de_diseño": "work/WORK/design.json"
    }
Utilice alcance investigación revisar para un registro de investigación. Consulte alcance plan revisar --ayuda o alcance investigación revisar --ayuda para ver otros campos.
Los programas utilizan las revisiones de miembros fijadas en su manifiesto de programa. Después de vincular la especificación de un miembro, actualice la lista de miembros del programa a esa revisión cuando sea necesario: kaizen.py alcance programa revisar --ayuda.

Redacte la asignación en request.json:
    {
      "título": "Trabajo de almacenamiento",
      "resumen": "Implemente los cambios de almacenamiento acordados.",
      "cuerpo": "Archivos permitidos: ... Archivos prohibidos: ... Comprobaciones obligatorias: ...",
      "contenido_json": {"verification": {"required_checks": ["unit_tests"]}}
    }
El identificador puede designar un programa, plan, registro de investigación o tarea. Para seleccionar varias tareas, proporcione el ID de su plan o registro de investigación y agregue ids_de_tareas: ["t_...", "t_..."].
Una solicitud de plan o tarea incluye el núcleo de la especificación y los enlaces condicionales. Una solicitud de programa enumera enlaces al núcleo e índice de cada miembro, que deben abrirse antes de trabajar en él.
El cuerpo final ensamblado, incluido el texto generado, debe respetar delegation.body_character_limit, configurado en 81920 caracteres. Reduzca el contenido inmediato mediante detalle progresivo cuando sea demasiado extenso.
La lista opcional verification.required_checks de contenido_json identifica las comprobaciones que el agente principal debe respaldar con evidencia antes de que un resultado pueda aprobar verificar delegación comprobar.
La preparación devuelve un ID de paquete de solicitud y conserva las revisiones de origen seleccionadas. Siguiente: kaizen.py adaptar delegación devolver --ayuda.

Uso: `kaizen.py adaptar delegación preparar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--id` | opción | ID del registro que se leerá o modificará |
| `título` | campo obligatorio | nombre obligatorio del paquete en una línea |
| `resumen` | campo obligatorio | el resumen del paquete |
| `cuerpo` | campo obligatorio | texto obligatorio de la asignación o del resultado; el cuerpo final almacenado debe respetar delegation.body_character_limit |
| `ids_de_tareas` | campo opcional | subconjunto opcional no vacío de tareas pertenecientes al plan o registro de investigación seleccionado |
| `contenido_json` | campo opcional | objeto opcional de metadatos de quien invoca el comando; los nombres de campos generados de delegación están reservados |

Ejemplo: `kaizen.py adaptar delegación preparar --id PROGRAM_PLAN_RESEARCH_OR_TASK_ID --entrada_json request.json --salida_json`
