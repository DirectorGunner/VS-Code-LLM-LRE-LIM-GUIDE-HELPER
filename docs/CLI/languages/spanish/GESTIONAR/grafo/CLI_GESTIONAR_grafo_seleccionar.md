<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar grafo seleccionar

[Índice del área y verbos disponibles](CLI_GESTIONAR_grafo.md).

Abre el grafo de fuentes de la copia de trabajo seleccionada, cargando su almacén registrado o construyéndolo, e informa su identidad, su cobertura, su vigencia y el comando de conciliación que lo actualiza. Úselo antes de `gestionar grafo buscar` o `gestionar grafo devolver` en un proyecto, para cargar su grafo.

El informe también indica la identidad del proyecto y del árbol de trabajo, la ruta de la página y la página de selección que enumera cada copia de trabajo registrada cuya página comparte su carpeta graph/knowledge.

La vigencia compara el manifiesto de archivos actuales seleccionado y los hashes de las fuentes analizadas independientemente de Git. La disponibilidad de Git y el historial se informan por separado, con estado de cabecera y modificaciones desconocido cuando no está disponible. No se inicia nada. La carpeta seleccionada es --repositorio o, en su defecto, el proyecto activo al que sirve el arnés.

Un grafo registrado se carga solo cuando su registro identifica esa carpeta y su propia ruta de almacén, y el almacén coincide con el registro por proyecto de construcción, marca de construcción, cabecera, indicador de modificaciones, sha256 de entrada y sha256 del almacén; de lo contrario se rechaza la selección, indicando cada comprobación fallida y gestionar grafo reconstruir. Un grafo almacenado que requiere actualizar el contrato de relaciones se rechaza con gestionar grafo conciliar como acción obligatoria. La vigencia de la huella de fuentes se comprueba por separado.

Una página cuya ubicación registrada difiere, que falta o que no coincide con su sha256 registrado se genera de nuevo a partir del almacén verificado y se publica en la misma llamada, restaurando la página de estado. Una carpeta en otra unidad se muestra bajo la raíz declarada que la contiene; los comandos sugeridos entrecomillan su ruta de repositorio como una sola palabra de la terminal.

Uso: `kaizen.py gestionar grafo seleccionar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--repositorio` | opción | carpeta cuyo grafo se construye o se lee, conservado en la carpeta de Kaizen del proyecto en el que se ejecuta kaizen.py; Git es opcional; una ruta relativa se toma desde la raíz de la herramienta; por defecto, la carpeta de ese proyecto; un árbol de trabajo vinculado es una copia de trabajo propia |

Ejemplo: `kaizen.py gestionar grafo seleccionar --repositorio ../other-project --salida_json`
