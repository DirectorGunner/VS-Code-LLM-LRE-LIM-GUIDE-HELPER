<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar programa punto_de_control

[Índice del área y verbos disponibles](CLI_ADAPTAR_programa.md).

Registra la nota de reanudación de un programa, lo que una sesión que regresa necesita saber primero, de 8192 bytes UTF-8 como máximo, protegida por el último punto de control visto. Úselo en un punto de parada de un programa, antes de que una sesión termine o se compacte, para que la siguiente sesión reanude correctamente.

Uso: `kaizen.py adaptar programa punto_de_control [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--id` | opción | ID del registro que se leerá o modificará |
| `id_del_punto_de_control_esperado` | campo obligatorio | el último punto de control observado por quien invoca el comando, o null explícito de JSON antes del primero |
| `contexto_de_reanudación` | campo obligatorio | la nota de reanudación: lo primero que debe saber una sesión que retoma el trabajo, de hasta 8192 bytes UTF-8 |

Ejemplo: `kaizen.py adaptar programa punto_de_control --id prg_... --entrada_json request.json --salida_json`
