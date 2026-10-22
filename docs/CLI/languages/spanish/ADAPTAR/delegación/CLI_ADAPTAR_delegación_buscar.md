<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar delegación buscar

Lea el [flujo de trabajo del área y los requisitos previos compartidos](CLI_ADAPTAR_delegaci%C3%B3n.md) antes de utilizar este comando.

Busca paquetes de delegación por destino exacto, por texto o por estado respondido o sin_responder. Úselo para seguir qué asignaciones aún esperan la respuesta de un agente trabajador.

--id coincide con el destino exacto de programa, plan, investigación o tarea. --consulta busca en el texto de los paquetes; los resultados contienen metadatos acotados. --límite establece el máximo de filas devueltas.
--estatus sin_responder o respondido selecciona solo solicitudes. sin_responder significa que no hay un resultado registrado; respondido significa que hay al menos uno. Estos estados describen respuestas almacenadas, no si el trabajador sigue activo ni la aprobación de la verificación.

Busque solicitudes sin responder para un destino:
    kaizen.py adaptar delegación buscar --id TARGET_ID --estatus sin_responder --límite 20
Incluya un objetivo, programa o plan y todos sus descendientes:
    kaizen.py adaptar situación informar --id GOAL_PROGRAM_OR_PLAN_ID
El informe omite los cuerpos de paquetes y omite la lista de delegación cuando está vacía. historical_unlinked marca solicitudes cuyo vínculo anterior nunca se registró; no demuestra que haya trabajo inconcluso.

Lea un paquete seleccionado: kaizen.py adaptar delegación devolver --ayuda.

Uso: `kaizen.py adaptar delegación buscar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--consulta` | opción | texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista |
| `--estatus` | opción | conserva únicamente las filas cuyo estado coincide exactamente con este valor. Valores admitidos: sin_responder \| respondido. |
| `--id` | opción | ID del registro que se leerá o modificará |
| `--límite` | opción | máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando |

Ejemplo: `kaizen.py adaptar delegación buscar --consulta "tema" --salida_json`
