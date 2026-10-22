<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py mejorar caso_de_laboratorio devolver

[Índice del área y verbos disponibles](CLI_MEJORAR_caso_de_laboratorio.md).

Devuelve un caso del laboratorio por id con su categoría, su alcance, su estatus, su ruta de datos de prueba y su comportamiento esperado. Úselo al leer lo que espera un caso antes de proponer o evaluar variantes.

Uso: `kaizen.py mejorar caso_de_laboratorio devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py mejorar caso_de_laboratorio devolver --id qe_... --salida_json`
