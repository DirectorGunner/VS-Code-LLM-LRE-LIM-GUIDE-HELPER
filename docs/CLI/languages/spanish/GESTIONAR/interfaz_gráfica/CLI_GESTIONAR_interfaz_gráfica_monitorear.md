<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar interfaz_gráfica monitorear

[Índice del área y verbos disponibles](CLI_GESTIONAR_interfaz_gr%C3%A1fica.md).

Abre una ventana de monitor: con --reprose, el avance de una campaña, sus reservas activas y sus controles; con --modelo, el estado de la GPU, los modelos en ejecución, las llamadas recientes a modelos y una parada de emergencia. Úselo cuando el propietario pida vigilar una campaña o los modelos locales.

Uso: `kaizen.py gestionar interfaz_gráfica monitorear [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--reprose` | opción | selecciona la ventana de progreso de Reprose: avance de campaña, reservas activas y controles |
| `--modelo` | opción | selecciona la ventana de monitoreo de modelos: estado de GPU, modelos en ejecución, llamadas recientes a modelos de Kaizen y una detención de emergencia confirmada |
| `--raíz-de-campaña` | opción | directorio que contiene campaign.json, leído por la ventana abierta |

Ejemplo: `kaizen.py gestionar interfaz_gráfica monitorear --reprose --raíz-de-campaña <ruta>`
