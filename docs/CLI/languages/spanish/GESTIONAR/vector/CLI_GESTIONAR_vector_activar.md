<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar vector activar

[Índice del área y verbos disponibles](CLI_GESTIONAR_vector.md).

Sondea y activa una revisión exacta del modelo reordenador para la búsqueda de vectores de código, la revisión configurada cuando no se indica ninguna. Úselo después de instalar una nueva revisión del reordenador.

Uso: `kaizen.py gestionar vector activar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `revisión_del_reordenador` | campo opcional | la revisión del modelo reordenador; la configurada si se omite |
| `raíz_del_espacio_de_trabajo` | campo opcional | el espacio de trabajo cuyo almacén se activa |
| `raíz_de_desarrollo` | campo opcional | la carpeta que contiene el entorno Python compartido, dentro de DEVROOT; DEVROOT si se omite, y se rechaza mientras DEVROOT no esté declarado |

Ejemplo: `kaizen.py gestionar vector activar --entrada_json request.json --salida_json`
