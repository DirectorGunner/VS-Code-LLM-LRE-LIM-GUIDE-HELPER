<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar grafo wiki

[Índice del área y verbos disponibles](CLI_GESTIONAR_grafo.md).

Regenera o comprueba la wiki del código: una página por cada carpeta que contiene código, a partir del grafo de fuentes registrado de la copia de trabajo seleccionada, bajo docs/codebase_wiki/ de la raíz de datos del proyecto, desde una página raíz hacia abajo por el árbol de carpetas. Úselo después de `gestionar grafo conciliar` para dar a los lectores un mapa del código, o para confirmar que las páginas están al día.

Cada página indica para qué sirve su carpeta según el docstring del paquete, enlaza la página de cada subcarpeta con la primera oración de su docstring, lista los archivos de la carpeta con la primera oración de cada docstring, nombra las áreas de comandos cuyo manejador alcanza la carpeta mediante llamadas resueltas y cuenta las llamadas que hace a otras carpetas y las que recibe de ellas, todo según la revisión más reciente del grafo. Solo las carpetas cuyo árbol contiene código tienen página, y la página raíz CODEBASE_WIKI.md lleva a las carpetas superiores. Una construcción deja la carpeta de la wiki fuera del grafo, de modo que el grafo nunca la vuelve a leer.

Un grafo que falta o que no coincide con su registro se rechaza como lo rechaza gestionar grafo buscar; la respuesta da la vigencia del grafo junto a las páginas, así que ejecuta gestionar grafo conciliar primero cuando está desactualizado. La comprobación nombra las páginas desviadas, faltantes y ajenas.

Seleccione una acción: --regenerar o --comprobar. Sin acción se muestra esta ayuda. Las dos acciones no pueden combinarse.

Uso: `kaizen.py gestionar grafo wiki [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--regenerar` | opción | escribe cada página bajo docs/codebase_wiki/ de la raíz de datos del proyecto y elimina cualquier otro archivo allí |
| `--comprobar` | opción | compara las páginas bajo docs/codebase_wiki/ con lo que genera el grafo registrado; no escribe nada |

Ejemplo: `kaizen.py gestionar grafo wiki --comprobar --salida_json`
