<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar grafo devolver

[Índice del área y verbos disponibles](CLI_GESTIONAR_grafo.md).

Lee un nodo del grafo de fuentes por id en la revisión más reciente o en una revisión dada: su texto, sus llamadas con su evidencia, los sitios de llamada sin resolver y su vigencia respecto del árbol de fuentes. Úselo al inspeccionar una función, clase o archivo que encontró `gestionar grafo buscar`.

La respuesta también indica la instantánea leída con su cobertura de lenguajes y vacíos de extracción. Se rechaza una copia de trabajo sin grafo, indicando `gestionar grafo seleccionar` como acción obligatoria, y se rechaza un almacén cuyos datos de construcción no coinciden con su registro, indicando cada comprobación fallida y `gestionar grafo reconstruir`. Una discrepancia del contrato de relaciones requiere `gestionar grafo conciliar` antes de leer.

Uso: `kaizen.py gestionar grafo devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--repositorio` | opción | carpeta cuyo grafo se construye o se lee, conservado en la carpeta de Kaizen del proyecto en el que se ejecuta kaizen.py; Git es opcional; una ruta relativa se toma desde la raíz de la herramienta; por defecto, la carpeta de ese proyecto; un árbol de trabajo vinculado es una copia de trabajo propia |
| `--id` | opción | ID exacto de nodo del grafo de fuentes que se leerá |
| `--revisión` | opción | número de la revisión almacenada en la que se leerá, desde 1 hasta la cantidad informada por la instantánea; la más reciente si se omite |

Ejemplo: `kaizen.py gestionar grafo devolver --id kaizen_components/manage/schema_doc.py::write --revisión 1 --salida_json`
