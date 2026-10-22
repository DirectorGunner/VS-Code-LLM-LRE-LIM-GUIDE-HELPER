<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar sesión_del_proveedor buscar

[Índice del área y verbos disponibles](CLI_GESTIONAR_sesi%C3%B3n_del_proveedor.md).

Busca sesiones de proveedores importadas cuyos registros contengan un texto, o enumera las sesiones lógicas más recientes, opcionalmente por estado o proveedor. Úselo al buscar la sesión en la que ocurrió algo.

Uso: `kaizen.py gestionar sesión_del_proveedor buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto que se buscará en el contenido de registros importados; sin él, se enumeran las sesiones lógicas más recientes |
| `--estatus` | opción | activo\|sellado; conserva solo las sesiones en este estado. Valores admitidos: activo \| sellado. |
| `--proveedor` | opción | claude\|codex; selecciona el plano de proveedor en el que lee o escribe el comando |
| `--por_id_de_sesión` | opción | id exacto de sesión de origen o de grupo lógico en el que buscar |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py gestionar sesión_del_proveedor buscar --consulta "embudo vectorial" --estatus sellado --límite 20 --salida_json`
