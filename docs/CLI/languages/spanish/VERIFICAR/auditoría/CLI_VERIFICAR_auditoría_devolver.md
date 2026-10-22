<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py verificar auditoría devolver

[Índice del área y verbos disponibles](CLI_VERIFICAR_auditor%C3%ADa.md).

Devuelve los hallazgos de una ejecución de análisis registrada por su id de ejecución. Úselo cuando `verificar auditoría buscar` o un informe mencione una ejecución de análisis y se necesiten sus hallazgos.

Uso: `kaizen.py verificar auditoría devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py verificar auditoría devolver --id <id-de-ejecución-de-auditoría> --salida_json`
