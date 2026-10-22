<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar vector reconstruir

[Índice del área y verbos disponibles](CLI_GESTIONAR_vector.md).

Incrusta los archivos del proyecto como vectores de archivos completos y de fragmentos de fuentes en contenido consultable, opcionalmente acotado por un prefijo de ruta o un límite de archivos, y reanuda la cobertura parcial. Úselo después de cambios en el código, cuando `gestionar vector buscar` informe cobertura faltante o desactualizada.

Uso: `kaizen.py gestionar vector reconstruir [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--límite` | opción | límite opcional positivo de selección de archivos; omítalo para abarcar todo el alcance; equivale a max_files, nunca proporcione ambos |
| `revisión_del_modelo` | campo opcional | la revisión del modelo de representaciones vectoriales; la configurada si se omite |
| `confirmar_proyección` | campo opcional | la confirmación de proyección informada en la pasada anterior |
| `token_de_concesión` | campo opcional | el token de concesión de construcción informado en la pasada anterior |
| `tamaño_del_lote` | campo opcional | fragmentos de fuentes vectorizados por lote, entre 1 y 64; 16 si se omite; los archivos completos se vectorizan individualmente |
| `ruta` | campo opcional | un prefijo de ruta que acota la pasada |
| `máximo_de_archivos` | campo opcional | límite opcional positivo de selección de archivos; omítalo para abarcar todo el alcance; equivale a --límite, nunca proporcione ambos |
| `raíz_del_espacio_de_trabajo` | campo opcional | el espacio de trabajo que se vectoriza |
| `raíz_de_desarrollo` | campo opcional | la carpeta que contiene el entorno Python compartido, dentro de DEVROOT; DEVROOT si se omite, y se rechaza mientras DEVROOT no esté declarado |

Ejemplo: `kaizen.py gestionar vector reconstruir --entrada_json request.json --salida_json`
