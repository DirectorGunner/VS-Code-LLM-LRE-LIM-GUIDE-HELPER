<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar base_de_datos conciliar

[Índice del área y verbos disponibles](CLI_GESTIONAR_base_de_datos.md).

Inicializa la base de datos de control y sus carpetas administradas, o lleva una base de datos existente a las declaraciones actuales. Úselo en la primera instalación, después de una actualización o cuando un comando se rechace por el estado del esquema.

Uso: `kaizen.py gestionar base_de_datos conciliar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `reparar_planificacion_vacia` | campo opcional | true elimina explícitamente columnas obligatorias sobrantes que bloquean inserciones en tablas de planificación vacías; rechaza si existen registros de planificación relacionados; false por defecto |

Ejemplo: `kaizen.py gestionar base_de_datos conciliar --entrada_json request.json --salida_json`
