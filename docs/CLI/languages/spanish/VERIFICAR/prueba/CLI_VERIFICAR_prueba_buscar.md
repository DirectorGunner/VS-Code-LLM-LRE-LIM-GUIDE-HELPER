<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py verificar prueba buscar

[Índice del área y verbos disponibles](CLI_VERIFICAR_prueba.md).

Enumera los carriles de pruebas y cada módulo de pruebas registrado con su selector, su carril y sus sujetos, o los que coinciden con un texto, junto con los hallazgos del registro, como un miembro de carril sin declaraciones. Úselo al elegir qué destino de pruebas cubre un cambio o al comprobar que cada miembro de carril está registrado.

Uso: `kaizen.py verificar prueba buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py verificar prueba buscar --consulta "tema" --salida_json`
