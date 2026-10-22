<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar incorporación preparar_entrega

Lea el [flujo de trabajo del área y los requisitos previos compartidos](CLI_GESTIONAR_incorporaci%C3%B3n.md) antes de utilizar este comando.

Importa unidades exactas de subtítulos y referencias opcionales a fotogramas desde una carpeta de video de YouTube a un almacenamiento estructurado, y devuelve la identidad y los hashes del paquete para su selección y verificación posteriores. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT.

Uso: `kaizen.py gestionar incorporación preparar_entrega [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |

Ejemplo: `kaizen.py gestionar incorporación preparar_entrega --salida_json`
