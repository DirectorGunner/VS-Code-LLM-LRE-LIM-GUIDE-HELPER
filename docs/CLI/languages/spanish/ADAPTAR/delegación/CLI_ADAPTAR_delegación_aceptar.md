<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar delegación aceptar

Lea el [flujo de trabajo del área y los requisitos previos compartidos](CLI_ADAPTAR_delegaci%C3%B3n.md) antes de utilizar este comando.

Registra la respuesta de un agente trabajador contra el paquete de solicitud original, lo que marca la solicitud como respondida. Úselo cuando un agente trabajador delegado devuelva su resultado; el agente principal aún revisa el alcance, los cambios y la evidencia, y los comprueba con `verificar delegación comprobar`, antes de completar cualquier tarea.

Pase el ID del paquete de solicitud original mediante --id y proporcione un archivo de resultado:
    kaizen.py adaptar delegación aceptar --id REQUEST_PACKET_ID --entrada_json result.json
result.json:
    {
      "título": "Resultado de almacenamiento",
      "resumen": "Se completaron los cambios de almacenamiento solicitados.",
      "cuerpo": "Archivos modificados: ... Aprobado: ... Fallido: ... No ejecutado: ..."
    }
El resultado copia el destino y la identidad de origen de la solicitud. Su cuerpo debe respetar delegation.body_character_limit, configurado en 81920 caracteres. Varios resultados pueden responder a la misma solicitud.
El primer resultado hace que la solicitud quede respondida y la elimina del informe de delegaciones abiertas. La aceptación registra una respuesta; el agente principal aún revisa el alcance, los cambios y la evidencia de verificación antes de completar tareas. La finalización de tareas y de planes son operaciones separadas.

Revise los resultados registrados: kaizen.py adaptar delegación devolver --ayuda.
Compruebe la evidencia de revisión: kaizen.py verificar delegación comprobar --ayuda.
Después de la verificación, consulte los detalles de finalización de tareas: kaizen.py adaptar tarea completar --ayuda.

Uso: `kaizen.py adaptar delegación aceptar [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--entrada_json` | opción | archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea) |
| `--id` | opción | ID del registro que se leerá o modificará |
| `título` | campo obligatorio | nombre obligatorio del paquete en una línea |
| `resumen` | campo obligatorio | el resumen del paquete |
| `cuerpo` | campo obligatorio | texto obligatorio de la asignación o del resultado; el cuerpo final almacenado debe respetar delegation.body_character_limit |
| `contenido_json` | campo opcional | objeto opcional de metadatos de quien invoca el comando; los nombres de campos generados de delegación están reservados |

Ejemplo: `kaizen.py adaptar delegación aceptar --id REQUEST_PACKET_ID --entrada_json request.json --salida_json`
