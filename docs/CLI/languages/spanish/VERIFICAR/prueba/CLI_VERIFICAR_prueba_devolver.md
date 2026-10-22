<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py verificar prueba devolver

[Índice del área y verbos disponibles](CLI_VERIFICAR_prueba.md).

Devuelve un módulo de pruebas registrado, identificado por identidad del registro, selector o elemento declarado, con su carril, su efecto, sus sujetos, los segundos de su última ejecución registrada como last_seconds y la clase de duración, fast o verbose, derivada de ellos. Úselo al elegir un destino de pruebas para un cambio o al comprobar cómo está declarado un módulo de pruebas.

Uso: `kaizen.py verificar prueba devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py verificar prueba devolver --id <identidad-de-prueba> --salida_json`
