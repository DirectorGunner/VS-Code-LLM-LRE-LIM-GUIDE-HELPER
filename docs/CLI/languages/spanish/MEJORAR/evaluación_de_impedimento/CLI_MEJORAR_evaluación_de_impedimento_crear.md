<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py mejorar evaluación_de_impedimento crear

[Índice del área y verbos disponibles](CLI_MEJORAR_evaluaci%C3%B3n_de_impedimento.md).

Registra una investigación de un impedimento del código, vinculada a su evento actual y a la revisión de su tarea: la pregunta, el método, las observaciones, los hallazgos y las limitaciones, con los archivos probados y la evidencia registrada, cada uno comprobado contra su sha256. No ejecuta comprobaciones y nunca resuelve el impedimento. Úselo después de reproducir o comprobar la condición de un impedimento y registrar la evidencia, antes de `adaptar impedimento resolver`, que necesita el id de la investigación.

Primero consulte el impedimento para obtener su task_revision_id y current_event_id. Ejecute la reproducción o comprobación pertinente y guarde su salida como archivos de evidencia. Este comando registra la investigación; no ejecuta comprobaciones.

Utilice evaluation.json con esta estructura y reemplace los identificadores y hashes por los valores consultados:
    {
      "id_de_impedimento": "BLOCKER_ID", "id_de_evento_esperado": "CURRENT_EVENT_ID",
      "id_de_revisión_de_tarea": "TASK_REVISION_ID",
      "pregunta": "¿La reproducción que fallaba alcanza ahora el estado requerido?",
      "método": "Describa el comando o la inspección exactos realizados.",
      "observaciones": "Registre lo ocurrido, incluidos los intentos incompletos.",
      "hallazgos": "Explique qué respaldan esas observaciones.",
      "limitaciones": "Indique las condiciones no probadas.",
      "sujetos": [{"path": "SUBJECT_PATH", "sha256": "SUBJECT_SHA256"}],
      "evidencia": [{"path": "EVIDENCE_PATH", "sha256": "EVIDENCE_SHA256"}]
    }
    kaizen.py mejorar evaluación_de_impedimento crear --entrada_json evaluation.json --salida_json

Los hallazgos pueden ser negativos o no concluyentes. Una nueva investigación puede indicar id_de_evaluación_anterior; cada registro permanece inmutable.

Después de decidir que la evidencia respalda la resolución, utilice adaptar impedimento resolver con estado_esperado, id_de_evento_esperado, resumen y id_de_evaluación. La resolución vuelve a comprobar los bytes de los elementos y de la evidencia y vincula la evaluación a esa ocurrencia. Un impedimento reabierto requiere una nueva investigación. Las comprobaciones de archivos describen instantáneas observadas y no bloquean el sistema de archivos.

Uso: `kaizen.py mejorar evaluación_de_impedimento crear [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `id_de_impedimento` | campo obligatorio | el impedimento del código al que se refiere esta investigación |
| `id_de_evento_esperado` | campo obligatorio | el evento actual exacto del impedimento; se rechazan las ocurrencias desactualizadas |
| `id_de_revisión_de_tarea` | campo obligatorio | la revisión exacta de la tarea perteneciente al impedimento |
| `pregunta` | campo obligatorio | la condición que impide avanzar o el criterio de resolución que se investiga |
| `método` | campo obligatorio | las comprobaciones y el razonamiento utilizados para investigar la condición |
| `sujetos` | campo obligatorio | elementos probados como objetos con path y sha256; los bytes actuales deben coincidir |
| `observaciones` | campo obligatorio | lo observado durante la investigación, incluidos los intentos incompletos |
| `hallazgos` | campo obligatorio | los hallazgos respaldados por la evidencia |
| `evidencia` | campo obligatorio | archivos de evidencia como objetos con path y sha256, cada uno leído, comprobado y registrado al escribir la investigación |
| `limitaciones` | campo opcional | lo que la evidencia no demuestra |
| `id_de_evaluación_anterior` | campo opcional | una investigación anterior del mismo impedimento |

Ejemplo: `kaizen.py mejorar evaluación_de_impedimento crear --entrada_json request.json --salida_json`
