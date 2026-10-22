<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py verificar auditoría analizar

[Índice del área y verbos disponibles](CLI_VERIFICAR_auditor%C3%ADa.md).

Comprueba archivos de código contra los límites declarados de longitud de archivo, longitud de línea, comentarios, nombres y rutas, con --tokens el límite de tokens del archivo completo, y comprueba los tipos de los archivos Python con Pyrefly. Dada una ruta, o rutas para varias en una sola llamada, responde sus hallazgos y registra el registro de análisis de cada archivo comprobado, su hash, su hora y su número de hallazgos, con el que se completa una tarea de ejecución que nombra ese archivo; sin ninguna, comprueba todo el código y registra la ejecución y cada hallazgo. Úselo después de escribir o refactorizar código, y antes de completar una tarea que cambió archivos de código.

Uso: `kaizen.py verificar auditoría analizar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--tokens` | opción | con una ruta que comprobar, también comprueba el límite de tokens del archivo completo. Requiere el tokenizador de auditoría fijado; sin esta opción se omite ese límite y el resultado lo indica |
| `--informe` | opción | escribe la respuesta completa en un archivo de informe bajo work/, cualquiera sea su longitud, y devuelve las cantidades y su ruta |
| `ruta` | campo opcional | un archivo o directorio que comprobar, devolviendo cada hallazgo y registrando el registro de análisis de cada archivo comprobado, su hash, su hora y su número de hallazgos; si se omiten ruta y rutas, abarca todo el código y registra la ejecución y cada hallazgo |
| `rutas` | campo opcional | archivos o directorios que comprobar en una sola llamada, como una lista de rutas del repositorio, devolviendo cada hallazgo y registrando el registro de análisis de cada archivo comprobado; se rechaza junto con ruta |
| `reubicaciones` | campo opcional | solo sin ruta: cada archivo o directorio movido desde el último análisis registrado, como un par "old=new" de rutas del repositorio. Proporcionar la lista, aunque esté vacía, registra como eliminación o adición cada otro archivo que haya desaparecido o aparecido |

Ejemplo: `kaizen.py verificar auditoría analizar --entrada_json request.json --salida_json`
