<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar aprendizaje crear

[Índice del área y verbos disponibles](CLI_ADAPTAR_aprendizaje.md).

Registra un APRENDIZAJE: un problema observado del desempeño de un modelo de IA con su evidencia de escritura única, como el comando que lo reveló, el código de salida, un extracto del error y los pasos para reproducirlo. Úselo cuando un modelo, incluido el que trabaja, haya cometido un error que valga la pena prevenir; un problema del código es en cambio un impedimento.

Uso: `kaizen.py adaptar aprendizaje crear [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `título` | campo obligatorio | nombre del APRENDIZAJE en una línea |
| `resumen` | campo obligatorio | el problema observado de desempeño del modelo de IA en un párrafo |
| `cuerpo` | campo obligatorio | detalle adicional al resumen |
| `categoría` | campo opcional | error_de_código\|falla_de_prueba\|compilación_y_empaquetado\|herramientas\|rendimiento\|integridad_de_datos\|experiencia_de_usuario\|comportamiento\|proceso_y_flujo\|desajuste_documental\|entorno\|seguridad\|conducta_del_agente\|externo; comportamiento si se omite. Valores admitidos: error_de_código \| falla_de_prueba \| compilación_y_empaquetado \| herramientas \| rendimiento \| integridad_de_datos \| experiencia_de_usuario \| comportamiento \| proceso_y_flujo \| desajuste_documental \| entorno \| seguridad \| conducta_del_agente \| externo. |
| `prioridad` | campo opcional | baja\|normal\|alta\|crítica: la urgencia del problema; normal si se omite. Valores admitidos: baja \| normal \| alta \| crítica. |
| `detectado_por_comando` | campo opcional | el comando cuya ejecución reveló el problema; evidencia que se escribe una sola vez |
| `código_de_salida` | campo opcional | el código de salida de ese comando, como entero; evidencia que se escribe una sola vez |
| `extracto_del_error` | campo opcional | el texto del error, dentro del límite de caracteres configurado; evidencia que se escribe una sola vez |
| `reproducción` | campo opcional | los pasos que reproducen el problema; evidencia que se escribe una sola vez |
| `rutas_de_evidencia` | campo opcional | rutas del repositorio de archivos que contienen la evidencia, como un registro completo, como un arreglo; cada uno se lee, se calcula su hash y se registra; evidencia que se escribe una sola vez |

Ejemplo: `kaizen.py adaptar aprendizaje crear --entrada_json request.json --salida_json`
