<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance investigación crear

[Índice del área y verbos disponibles](CLI_ALCANCE_investigaci%C3%B3n.md).

Crea un registro de investigación en dos llamadas: --inicializar asigna su carpeta de trabajo, y luego los archivos PLAN_INITIALIZE.json y TASKLIST.json escritos allí lo crean con sus tareas ordenadas, como preguntas, obtención y evaluación de fuentes, e incorporación, y las reglas y definiciones publicadas que sigue. Úselo cuando parte de una especificación deba establecerse antes de planificar el trabajo.

Un registro de investigación se crea en dos llamadas. --inicializar <words> asigna work/<yyyyMMddHHmm>_<words>/ bajo la raíz de datos del proyecto y responde las rutas de PLAN_INITIALIZE.json y TASKLIST.json que deben escribirse allí. Después, --entrada_json <esa carpeta>/PLAN_INITIALIZE.json crea el registro, lee TASKLIST.json junto a él en la misma llamada y guarda la carpeta como work_path del registro. Se rechaza cualquier otra ruta de solicitud, y también una carpeta que ya contiene un registro. TASKLIST.json contiene al menos una tarea, y cada tarea incluye título, resumen, acción y destino, con ruta_destino para un move.

Un registro de investigación sigue las reglas y definiciones publicadas del proyecto, que constituyen su especificación de diseño; por eso ids_doctrinales debe indicar al menos una mediante su identificador visible, como KAI-001. Una solicitud sin ids_doctrinales o con una lista vacía se rechaza con DENIED_REQUIRED_FIELDS y no escribe nada. Solo se puede indicar una regla o definición publicada; un borrador que nunca se haya publicado se rechaza. La lista puede revisarse para hacerla más completa antes de implementar la investigación. Cada identificador se guarda junto con el identificador permanente del elemento, tal como eran al escribir el registro, y `devolver` muestra los identificadores guardados. Agrega --ids_permanentes para indicar identificadores permanentes en lugar de visibles.

Uso: `kaizen.py alcance investigación crear [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--ids_permanentes` | opción | usa identificadores permanentes de doctrina en lugar de identificadores visibles: los indicados al crear y revisar, y los mostrados al devolver |
| `--inicializar` | opción | tres o cuatro palabras en minúsculas unidas por guiones bajos, de 35 caracteres como máximo, que nombran el plan; asigna work/<yyyyMMddHHmm>_<words>/ bajo la raíz de datos del proyecto, registra la asignación y responde las rutas de PLAN_INITIALIZE.json y TASKLIST.json que deben escribirse; se rechaza junto con --entrada_json |
| `título` | campo obligatorio | nombre de la investigación en una línea |
| `resumen` | campo obligatorio | lo que establece la investigación |
| `ids_doctrinales` | campo obligatorio | las reglas y definiciones publicadas que sigue el trabajo del registro, como una matriz de identificadores visibles, por ejemplo KAI-001, o permanentes con --ids_permanentes. Cada elemento debe estar publicado. Para crear el registro se requiere al menos uno. Al revisar se conserva la lista si se omite el campo y se rechaza una lista vacía |
| `cuerpo` | campo opcional | el texto de investigación: la parte de la especificación que define, sus preguntas, fuentes e incorporación, y los cambios de pruebas o ensayos que incluye |
| `id_del_grupo_de_planes` | campo opcional | el grupo al que pertenece este registro de investigación. Un grupo contiene un programa, admitido cuando se crea el segundo registro de plan o investigación del grupo; los registros del grupo son sus miembros |
| `ejecutor` | campo opcional | propietario\|modelo\|cualquiera; sin asignar si se omite. Valores admitidos: propietario \| modelo \| cualquiera. |
| `vínculos_de_habilidades` | campo opcional | entradas de direcciones de habilidades, como máximo 32 y de hasta 512 bytes JSON cada una: objetos con habilidad, ruta relativo al almacén de habilidades, sha256_del_contenido, el sha256 hexadecimal de 64 caracteres en minúsculas del archivo o de su intervalo de líneas, y motivo, además de línea_inicial y línea_final opcionales indicados juntos, y fuente_de_descubrimiento opcional, donde se encontró el vínculo |
| `ruta_de_especificación_de_diseño` | campo opcional | ruta a un manifiesto de especificación; la omisión hereda el vínculo de la revisión y null lo elimina |

Ejemplo: `kaizen.py alcance investigación crear --entrada_json request.json --salida_json`
