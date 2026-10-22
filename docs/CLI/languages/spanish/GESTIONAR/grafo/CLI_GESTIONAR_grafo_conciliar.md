<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar grafo conciliar

[Índice del área y verbos disponibles](CLI_GESTIONAR_grafo.md).

Actualiza el grafo de fuentes almacenado de una carpeta de proyecto: vuelve a extraer los archivos actuales y, con Git, agrega los commits que faltan de la ventana configurada. Úselo después de cambios en el código, cuando `gestionar grafo seleccionar` o `gestionar grafo buscar` informen que el grafo está desactualizado.

Los archivos actuales siempre se vuelven a extraer bajo la política de fuentes configurada. Cuando Git está disponible, se conservan los commits almacenados aún presentes, se agregan los commits faltantes de la ventana configurada y ese historial combinado se ordena por ascendencia: un commit cuyo cuadro almacenado hizo el mismo extractor se lee del almacén, y cada otro commit se extrae. Cuando Git o un objeto de commit conservado no están disponibles, se preservan los cuadros de commits almacenados y su historial se marca como no verificado. La conciliación también aplica el contrato de relaciones entre fuentes y llamadas a los cuadros conservados, y el informe indica el intervalo conservado y los límites.

Uso: `kaizen.py gestionar grafo conciliar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--repositorio` | opción | carpeta cuyo grafo se construye o se lee, conservado en la carpeta de Kaizen del proyecto en el que se ejecuta kaizen.py; Git es opcional; una ruta relativa se toma desde la raíz de la herramienta; por defecto, la carpeta de ese proyecto; un árbol de trabajo vinculado es una copia de trabajo propia |

Ejemplo: `kaizen.py gestionar grafo conciliar --salida_json`
