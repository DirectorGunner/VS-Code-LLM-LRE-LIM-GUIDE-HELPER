<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar modelo conciliar

[Índice del área y verbos disponibles](CLI_GESTIONAR_modelo.md).

Comprueba el catálogo local de modelos del espacio de trabajo, o con acción volver_a_vincular o eliminar cambia la entrada de un modelo local. Úselo cuando los archivos de modelos locales se hayan movido o una llamada a un modelo no encuentre sus pesos.

Uso: `kaizen.py gestionar modelo conciliar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `acción` | campo opcional | comprobar\|volver_a_vincular\|eliminar; comprobar si se omite. Valores admitidos: comprobar \| volver_a_vincular \| eliminar. |
| `id_del_destino` | campo opcional | ollama\|llama_cpp\|transformers: el destino del modelo local |
| `id_de_modelo` | campo opcional | el modelo sobre el que se actuará dentro del destino |
| `ruta` | campo opcional | la ruta del modelo bajo la raíz de modelos |
| `raíz_del_espacio_de_trabajo` | campo opcional | el espacio de trabajo cuyo catálogo se escribe |

Ejemplo: `kaizen.py gestionar modelo conciliar --entrada_json request.json --salida_json`
