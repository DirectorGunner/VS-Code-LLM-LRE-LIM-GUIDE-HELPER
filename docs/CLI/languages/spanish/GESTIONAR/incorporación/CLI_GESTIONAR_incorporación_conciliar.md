<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar incorporación conciliar

Lea el [flujo de trabajo del área y los requisitos previos compartidos](CLI_GESTIONAR_incorporaci%C3%B3n.md) antes de utilizar este comando.

Compara los vínculos de paquetes registrados con el contenido almacenado y los recursos de origen actuales, y devuelve las desviaciones y las identidades de las solicitudes pendientes. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT.

Uso: `kaizen.py gestionar incorporación conciliar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |

Ejemplo: `kaizen.py gestionar incorporación conciliar --salida_json`
