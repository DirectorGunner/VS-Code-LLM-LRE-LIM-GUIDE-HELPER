<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar perfil devolver

[Índice del área y verbos disponibles](CLI_GESTIONAR_perfil.md).

Devuelve un perfil de modo del propietario por nombre con su modo de permisos, sus raíces de escritura y su resumen. Úselo al comprobar lo que permite un perfil.

Uso: `kaizen.py gestionar perfil devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py gestionar perfil devolver --id ID --salida_json`
