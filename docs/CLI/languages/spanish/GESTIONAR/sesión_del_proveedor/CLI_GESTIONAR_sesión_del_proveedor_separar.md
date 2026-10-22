<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar sesión_del_proveedor separar

[Índice del área y verbos disponibles](CLI_GESTIONAR_sesi%C3%B3n_del_proveedor.md).

Previsualiza o, con aplicar true y el hash de la vista previa, aplica la reubicación de las pertenencias existentes a campañas en evidencia de campaña separada. Úselo cuando transcripciones de campaña registradas como sesiones ordinarias deban pasar a evidencia exclusiva de campañas.

Uso: `kaizen.py gestionar sesión_del_proveedor separar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `aplicar` | campo opcional | booleano; false u omisión previsualiza, true reubica las fuentes de campañas registradas y toda su evidencia |
| `resumen_de_vista_previa` | campo opcional | resumen criptográfico devuelto por una vista previa actual; obligatorio cuando aplicar es true |

Ejemplo: `kaizen.py gestionar sesión_del_proveedor separar --entrada_json separation.json --salida_json`
