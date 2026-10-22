<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar grafo buscar

[Índice del área y verbos disponibles](CLI_GESTIONAR_grafo.md).

Recorre el grafo de fuentes desde un nodo semilla, siguiendo las llamadas en ambos sentidos en modo vecindad o las llamadas entrantes en modo impacto, y enumera los nodos y las aristas con cada límite y omisión. Úselo al explorar cómo se conecta el código o qué podría afectar un cambio.

El recorrido comienza en la revisión más reciente o en --revisión. --consulta resuelve según la regla de selección inicial y --id identifica un ID exacto de nodo del grafo de fuentes.

El modo de vecindad sigue las llamadas hasta la profundidad configurada y omite nodos centrales solo cuando knowledge_graph.skip_hubs está habilitado, indicando cada omisión; el modo de impacto sigue las llamadas entrantes, nunca omite y marca cada ruta como resuelta o candidata: efectos posibles, sin garantía de exhaustividad.

La respuesta enumera una fila por nodo y por arista, todos los límites y omisiones, la instantánea leída con su cobertura de lenguajes y vacíos de extracción, y su vigencia frente al árbol de fuentes de la copia de trabajo.

Se rechaza una copia de trabajo sin grafo, indicando `gestionar grafo seleccionar` como acción obligatoria, y se rechaza un almacén cuyos datos de construcción no coinciden con su registro, indicando cada comprobación fallida y `gestionar grafo reconstruir`. Una discrepancia del contrato de relaciones requiere `gestionar grafo conciliar` antes de leer.

Uso: `kaizen.py gestionar grafo buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--repositorio` | opción | carpeta cuyo grafo se construye o se lee, conservado en la carpeta de Kaizen del proyecto en el que se ejecuta kaizen.py; Git es opcional; una ruta relativa se toma desde la raíz de la herramienta; por defecto, la carpeta de ese proyecto; un árbol de trabajo vinculado es una copia de trabajo propia |
| `--consulta` | opción | texto que la regla de selección inicial resuelve en orden: un id de nodo exacto, una etiqueta única, un sufijo de ruta único, una subcadena única y luego sus palabras buscadas en etiquetas, nombres y docstrings y ordenadas por relevancia; los últimos cuatro se buscan entre los nodos vigentes en la revisión leída; si hay varias coincidencias, enumera los candidatos y no recorre nada |
| `--id` | opción | ID exacto de nodo del grafo de fuentes desde el que se recorrerá; no se aplica la regla de selección inicial por texto |
| `--modo` | opción | vecindad (predeterminado) sigue llamadas en ambas direcciones hasta la profundidad configurada; impacto sigue llamadas entrantes, nunca omite nodos centrales y marca cada ruta como resuelta o candidata. Valores admitidos: vecindad \| impacto. |
| `--límite` | opción | máximo de nodos enumerados; knowledge_graph.rows si se omite, nunca superior a knowledge_graph.rows_limit |
| `--revisión` | opción | número de la revisión almacenada en la que se leerá, desde 1 hasta la cantidad informada por la instantánea; la más reciente si se omite |

Ejemplo: `kaizen.py gestionar grafo buscar --consulta "schema_doc.py" --modo impacto --salida_json`
