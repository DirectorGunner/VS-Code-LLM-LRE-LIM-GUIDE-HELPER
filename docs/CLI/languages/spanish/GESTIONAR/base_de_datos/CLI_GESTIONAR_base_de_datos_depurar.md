<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar base_de_datos depurar

[Índice del área y verbos disponibles](CLI_GESTIONAR_base_de_datos.md).

Elimina las asignaciones de trabajo registradas cuyas carpetas no contienen ningún archivo, borrando cada fila y su carpeta vacía; las carpetas que contienen algún archivo y las carpetas que ninguna asignación registra se conservan. Úselo cuando `gestionar arnés estatus` cuente asignaciones de trabajo sin vincular que nunca se usaron.

Seleccione una acción: --trabajo_abandonado. Sin acción se muestra esta ayuda.

Uso: `kaizen.py gestionar base_de_datos depurar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--trabajo_abandonado` | opción | elimina cada asignación de trabajo no vinculada cuya carpeta no contiene ningún archivo, junto con su fila |

Ejemplo: `kaizen.py gestionar base_de_datos depurar --salida_json`
