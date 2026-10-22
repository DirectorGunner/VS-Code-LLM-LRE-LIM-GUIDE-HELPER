<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar cli comandos

[Índice del área y verbos disponibles](CLI_GESTIONAR_cli.md).

Regenera o comprueba la referencia de comandos generada del idioma activo contra las declaraciones de comandos: docs/CLI/ para inglés y docs/CLI/languages/<language>/ para los demás idiomas. Úselo después de que cambien un comando, sus argumentos o su texto de ayuda, o para confirmar que las páginas están al día.

La referencia contiene la raíz, las páginas de familias y las carpetas de áreas que contienen un índice del área y una página completa por verbo. La regeneración elimina archivos ajenos a la generación solo del árbol seleccionado y conserva los árboles de otros idiomas y sus carpetas vacías. Se rechazan rutas inseguras y colisiones de nombres de archivo antes de cualquier escritura.

Seleccione una acción: --regenerar o --comprobar. Sin acción se muestra esta ayuda. Las dos acciones no pueden combinarse.

Uso: `kaizen.py gestionar cli comandos [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--regenerar` | opción | escribe las páginas del idioma activo y elimina sus archivos ajenos a la generación: docs/CLI/ para inglés y docs/CLI/languages/<language>/ en los demás casos; conserva los árboles de otros idiomas |
| `--comprobar` | opción | comprueba las páginas del idioma activo contra las declaraciones: docs/CLI/ para inglés y docs/CLI/languages/<language>/ en los demás casos; no escribe nada |
| `--idioma` | opción | paquete de idioma para estas páginas generadas de la CLI, como english o spanish; si se omite utiliza cli.language_pack; no cambia la configuración |

Ejemplo: `kaizen.py gestionar cli comandos --comprobar --salida_json`
