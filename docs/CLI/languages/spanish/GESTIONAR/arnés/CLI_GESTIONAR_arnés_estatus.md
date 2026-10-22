<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar arnés estatus

[Índice del área y verbos disponibles](CLI_GESTIONAR_arn%C3%A9s.md).

Informa las desviaciones de doctrina, los documentos definitorios cuyos bytes ya no coinciden con la doctrina servida, los archivos de paquete de idioma cuyos textos recurren al inglés o a sus nombres canónicos y las claves que ningún archivo de paquete declara, y el trabajo pendiente como cantidades de objetivos, programas y planes ready, lecciones activas e impedimentos abiertos, en una sola lectura que no escribe ningún registro; una opción de sección enumera los registros de esa sección. Úselo al comenzar una sesión y siempre que deba decidir en qué trabajar a continuación.

Uso: `kaizen.py gestionar arnés estatus [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--objetivos` | opción | amplía goals_ready a los objetivos ready con id y título |
| `--programas` | opción | amplía programs_ready a los programas ready con id y título |
| `--programas_en_curso` | opción | amplía programs_progressing a los programas con trabajo en curso, con id y título |
| `--planes` | opción | amplía plans_ready a los planes ready con id y título |
| `--planes_en_curso` | opción | amplía plans_progressing a los planes con trabajo en curso, con id y título |
| `--aprendizaje` | opción | amplía learning_issues a los registros activos de APRENDIZAJE con id y título |
| `--lección` | opción | amplía learned_issues a los registros activos de LECCIÓN con id y título |
| `--precaución` | opción | amplía gotcha_issues a los registros activos de PRECAUCIÓN con id y título |
| `--impedimentos` | opción | amplía open_blockers a los impedimentos abiertos con id y título |
| `--asignaciones` | opción | amplía work_allocations_unbound a las carpetas de trabajo inicializadas que ningún plan contiene, con id y ruta de trabajo |

Ejemplo: `kaizen.py gestionar arnés estatus --salida_json`
