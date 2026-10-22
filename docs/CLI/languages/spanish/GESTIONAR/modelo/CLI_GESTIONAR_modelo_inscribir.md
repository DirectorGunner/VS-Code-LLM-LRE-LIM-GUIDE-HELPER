<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar modelo inscribir

[Índice del área y verbos disponibles](CLI_GESTIONAR_modelo.md).

Vuelve a vincular un modelo local en el catálogo del espacio de trabajo o, dados campos de punto de conexión, registra un punto de conexión remoto compatible con OpenAI con los carriles que sirve y una prioridad de conmutación por fallo. Úselo al agregar una fuente de modelos.

Uso: `kaizen.py gestionar modelo inscribir [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `acción` | campo opcional | volver_a_vincular\|comprobar\|eliminar; volver_a_vincular si se omite. Valores admitidos: comprobar \| volver_a_vincular \| eliminar. |
| `id_del_destino` | campo opcional | ollama\|llama_cpp\|transformers: el destino del modelo local |
| `id_de_modelo` | campo opcional | el modelo sobre el que se actuará dentro del destino |
| `ruta` | campo opcional | la ruta del modelo bajo la raíz de modelos |
| `raíz_del_espacio_de_trabajo` | campo opcional | el espacio de trabajo cuyo catálogo se escribe |
| `url_base` | campo opcional | punto de conexión remoto: su URL base compatible con OpenAI, https o http en la interfaz de bucle local o tailnet. Indicar cualquier campo de punto de conexión registra uno en lugar de volver a vincular un modelo local |
| `carriles` | campo opcional | punto de conexión remoto: los canales que ofrece, como una lista no vacía de vectorizar, texto, evaluar y reordenar. Valores admitidos: vectorizar \| texto \| evaluar \| reordenar. |
| `modelo` | campo opcional | punto de conexión remoto: el modelo que sirve |
| `prioridad` | campo opcional | punto de conexión remoto: su orden de conmutación por fallo, un entero no negativo, comenzando por el menor; 100 si se omite |
| `id_del_nodo` | campo opcional | punto de conexión remoto: el nodo de flota que lo anuncia |
| `resumen` | campo opcional | punto de conexión remoto: por qué se registra; si se omite, una línea que indica su URL y sus carriles |

Ejemplo: `kaizen.py gestionar modelo inscribir --entrada_json request.json --salida_json`
