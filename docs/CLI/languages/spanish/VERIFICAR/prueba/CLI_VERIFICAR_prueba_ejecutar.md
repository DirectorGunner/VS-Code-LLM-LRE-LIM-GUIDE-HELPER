<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py verificar prueba ejecutar

[Índice del área y verbos disponibles](CLI_VERIFICAR_prueba.md).

Ejecuta un destino de pruebas, un carril, que ejecuta los módulos fast del carril, el destino verbose, que ejecuta cada módulo verbose de ambos carriles, una identidad del registro, un elemento declarado o tests.<module>, registra los segundos de cada módulo y responde OK o FAILED con el código de salida y el final de la salida del ejecutor. Con destinos resuelve varios destinos antes de ejecutar ninguno, ejecuta cada uno como se ejecuta un destino y responde el resultado de cada uno, OK solo cuando todos pasaron. Úselo después de cambiar código, para ejecutar las pruebas que lo cubren.

Uso: `kaizen.py verificar prueba ejecutar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--límite` | opción | máximo de caracteres de la salida del ejecutor conservados en output_tail; 4000 si se omite |
| `destino` | campo opcional | un carril, verbose, una identidad del registro, un elemento declarado o tests.<module>; se rechaza junto con destinos |
| `destinos` | campo opcional | varios destinos de las formas que admite destino, como una lista, ejecutados en una sola llamada, cada uno con su propio resultado; se rechaza junto con destino |

Ejemplo: `kaizen.py verificar prueba ejecutar --entrada_json request.json --salida_json`
