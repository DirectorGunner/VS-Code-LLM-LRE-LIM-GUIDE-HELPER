<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py verificar lección rastrear

[Índice del área y verbos disponibles](CLI_VERIFICAR_lecci%C3%B3n.md).

Devuelve en una sola lectura una LECCIÓN con el APRENDIZAJE del que se promovió y la PRECAUCIÓN promovida a partir de ella cuando existe. Úselo al comprobar de dónde proviene una lección o si el propietario la promovió.

Uso: `kaizen.py verificar lección rastrear [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py verificar lección rastrear --id ld_... --salida_json`
