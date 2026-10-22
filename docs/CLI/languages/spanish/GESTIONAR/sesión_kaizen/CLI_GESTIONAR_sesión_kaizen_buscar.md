<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar sesión_kaizen buscar

[Índice del área y verbos disponibles](CLI_GESTIONAR_sesi%C3%B3n_kaizen.md).

Busca sesiones de Kaizen cuyo texto de mensajes coincida, primero las más recientes, o enumera las más recientes, opcionalmente por estado o arnés. Úselo al buscar la sesión en la que se dijo o hizo algo.

Uso: `kaizen.py gestionar sesión_kaizen buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto que se buscará en los mensajes de sesión; sin él, se enumeran las sesiones más recientes |
| `--estatus` | opción | abierto\|cerrado\|cancelado\|fallido; conserva solo las sesiones en este estado. Valores admitidos: abierto \| cerrado \| cancelado \| fallido. |
| `--por_id_de_sesión` | opción | id exacto de sesión o una lista separada por comas de hasta 42 |
| `--id` | opción | un id de arnés como codex o claude; solo se leen las sesiones controladas por ese arnés |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py gestionar sesión_kaizen buscar --consulta "desviación del esquema" --estatus abierto --límite 20 --salida_json`
