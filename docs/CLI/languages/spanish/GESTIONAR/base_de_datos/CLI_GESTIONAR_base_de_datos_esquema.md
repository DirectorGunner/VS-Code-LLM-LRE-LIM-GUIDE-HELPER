<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar base_de_datos esquema

[Índice del área y verbos disponibles](CLI_GESTIONAR_base_de_datos.md).

Regenera o comprueba docs/DB_SCHEMA_KAIZEN.md contra las declaraciones del esquema sin cambiar la base de datos activa; con --proyectos, ejecutado desde Kaizen, también lleva la base de datos de control de cada proyecto registrado al esquema actual y escribe sus páginas de esquema. Úselo después de que cambie una declaración del esquema.

Seleccione una acción: --regenerar o --comprobar. Sin acción se muestra esta ayuda. Las dos acciones no pueden combinarse.

Uso: `kaizen.py gestionar base_de_datos esquema [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--regenerar` | opción | regenera el archivo de referencia a partir de sus declaraciones |
| `--comprobar` | opción | comprueba si el archivo de referencia coincide con sus declaraciones; no escribe nada |
| `--proyectos` | opción | solo se ejecuta en KAIZEN: además lleva en su lugar la base de datos de control de cada proyecto registrado al esquema actual y escribe sus dos páginas de esquema, o con --comprobar informa la desviación de cada proyecto sin escribir nada |

Ejemplo: `kaizen.py gestionar base_de_datos esquema --comprobar --salida_json`
