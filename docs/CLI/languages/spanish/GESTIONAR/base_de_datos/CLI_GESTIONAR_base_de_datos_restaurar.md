<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar base_de_datos restaurar

[Índice del área y verbos disponibles](CLI_GESTIONAR_base_de_datos.md).

Planifica la restauración de la base de datos de control desde una carpeta de copia de seguridad, que es la opción por defecto, o aplica exactamente ese plan una vez confirmado su hash, tomando antes una instantánea de rescate de la base de datos actual. Úselo cuando la base de datos deba volver a un estado respaldado.

Uso: `kaizen.py gestionar base_de_datos restaurar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `acción` | campo opcional | planificar\|aplicar; planificar si se omite. Valores admitidos: planificar \| aplicar. |
| `directorio_de_respaldo` | campo opcional | el directorio de respaldo desde el que se restaurará |
| `confirmar_plan` | campo opcional | aplicar: el hash del plan informado en el paso de planificación |
| `aceptar_rescate_faltante` | campo opcional | aplicar: true para continuar cuando no se puede tomar una instantánea de rescate de la base de datos actual |
| `motivo` | campo opcional | por qué se ejecuta la restauración |

Ejemplo: `kaizen.py gestionar base_de_datos restaurar --entrada_json request.json --salida_json`
