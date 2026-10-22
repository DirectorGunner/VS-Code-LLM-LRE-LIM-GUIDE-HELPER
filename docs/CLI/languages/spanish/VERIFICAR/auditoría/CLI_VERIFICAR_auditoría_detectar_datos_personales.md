<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py verificar auditoría detectar_datos_personales

[Índice del área y verbos disponibles](CLI_VERIFICAR_auditor%C3%ADa.md).

Examina texto, dado en línea o como archivo, en busca de secretos y datos personales, registra el análisis y responde con sus hallazgos. Úselo antes de guardar en un registro, un informe o un paquete de delegación un texto que pueda contener credenciales, claves o datos personales.

Uso: `kaizen.py verificar auditoría detectar_datos_personales [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--informe` | opción | escribe la respuesta completa en un archivo de informe bajo work/, cualquiera sea su longitud, y devuelve las cantidades y su ruta |
| `instrucción` | campo opcional | el texto que se analizará |
| `cuerpo` | campo opcional | el texto que se analizará, leído cuando instrucción no está presente |
| `ruta` | campo opcional | un archivo con el texto que se analizará, leído cuando instrucción y cuerpo no están presentes |
| `id_de_tarea` | campo opcional | la tarea indicada por el registro del análisis |
| `id_del_rastreo` | campo opcional | el rastreo indicado por el registro del análisis |
| `resumen` | campo opcional | lo que abarcó el análisis; si se omite, la cantidad de coincidencias |

Ejemplo: `kaizen.py verificar auditoría detectar_datos_personales --entrada_json request.json --salida_json`
