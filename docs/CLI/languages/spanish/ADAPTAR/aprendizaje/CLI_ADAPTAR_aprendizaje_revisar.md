<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar aprendizaje revisar

[Índice del área y verbos disponibles](CLI_ADAPTAR_aprendizaje.md).

Cambia el texto, la categoría, la prioridad o el estatus de un APRENDIZAJE mientras su evidencia permanece tal como se registró. Úselo cuando la descripción de un problema observado del modelo necesite corrección o cambie su clasificación.

Uso: `kaizen.py adaptar aprendizaje revisar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--id` | opción | ID del registro que se leerá o modificará |
| `estatus` | campo opcional | activo\|sustituido. Valores admitidos: activo \| sustituido. |
| `resumen` | campo opcional | el resumen de reemplazo |
| `cuerpo` | campo opcional | el cuerpo de reemplazo |
| `categoría` | campo opcional | error_de_código\|falla_de_prueba\|compilación_y_empaquetado\|herramientas\|rendimiento\|integridad_de_datos\|experiencia_de_usuario\|comportamiento\|proceso_y_flujo\|desajuste_documental\|entorno\|seguridad\|conducta_del_agente\|externo; comportamiento si se omite. Valores admitidos: error_de_código \| falla_de_prueba \| compilación_y_empaquetado \| herramientas \| rendimiento \| integridad_de_datos \| experiencia_de_usuario \| comportamiento \| proceso_y_flujo \| desajuste_documental \| entorno \| seguridad \| conducta_del_agente \| externo. |
| `prioridad` | campo opcional | baja\|normal\|alta\|crítica: la urgencia del problema; normal si se omite. Valores admitidos: baja \| normal \| alta \| crítica. |

Ejemplo: `kaizen.py adaptar aprendizaje revisar --id l_... --entrada_json request.json --salida_json`
