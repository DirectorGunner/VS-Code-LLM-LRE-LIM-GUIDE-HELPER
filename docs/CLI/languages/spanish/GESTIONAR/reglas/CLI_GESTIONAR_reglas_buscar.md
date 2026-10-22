<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar reglas buscar

Lea el [flujo de trabajo del área y los requisitos previos compartidos](CLI_GESTIONAR_reglas.md) antes de utilizar este comando.

Busca reglas publicadas por palabra clave, frase, id, archivo o categoría, o borradores e historial con --estado. Úselo al comprobar qué reglas rigen un cambio o al localizar una regla que editar.

Utilice --distinguir_mayúsculas para respetar exactamente mayúsculas y minúsculas. Los resultados permiten navegación acotada; `gestionar reglas devolver` recupera el texto exacto.

Uso: `kaizen.py gestionar reglas buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--repositorio` | opción | carpeta que contiene las fuentes de doctrina sobre las que se trabajará; por defecto, la carpeta de Kaizen del proyecto seleccionado, que es $KAIZEN para Kaizen; el alcance máquina utiliza $KAIZEN, la instalación actual de Kaizen |
| `--alcance` | opción | proyecto (predeterminado) o máquina; máquina se aplica solo a reglas. Valores admitidos: proyecto \| máquina. |
| `--consulta` | opción | palabra clave o frase literal; sin distinción de mayúsculas por defecto; omítala para enumerar elementos admisibles hasta el límite |
| `--id` | opción | ID del registro que se leerá o modificará |
| `--id_de_documento` | opción | califica un elemento por la identidad permanente del documento; por sí solo en devolver, selecciona ese documento publicado |
| `--archivo` | opción | filtra la búsqueda por la ruta del documento almacenada, relativa al repositorio |
| `--categoría` | opción | filtra la búsqueda por un nombre exacto de categoría, sin distinguir mayúsculas |
| `--estado` | opción | publicado (predeterminado), borrador o historial; los IDs exactos de revisión pueden seleccionar contenido histórico. Valores admitidos: publicado \| borrador \| historial. |
| `--distinguir_mayúsculas` | opción | hace coincidir la palabra clave o frase literal respetando las mayúsculas del texto redactado; por defecto no las distingue |
| `--similar_a` | opción | informa coincidencias orientativas de copia exacta o aproximada con una entidad o revisión seleccionada; sin dictamen semántico |
| `--límite` | opción | máximo de elementos coincidentes; valor predeterminado 20, intervalo aceptado entre 1 y 100 |

Ejemplo: `kaizen.py gestionar reglas buscar --consulta "tema" --salida_json`
