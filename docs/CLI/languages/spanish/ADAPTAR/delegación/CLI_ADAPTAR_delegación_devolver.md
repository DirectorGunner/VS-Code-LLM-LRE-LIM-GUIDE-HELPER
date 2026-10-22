<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar delegación devolver

Lea el [flujo de trabajo del área y los requisitos previos compartidos](CLI_ADAPTAR_delegaci%C3%B3n.md) antes de utilizar este comando.

Devuelve un paquete guardado de solicitud o de respuesta con su cuerpo, sus fuentes, sus datos de integridad y sus paquetes vinculados. Úselo al entregar una asignación a un agente trabajador o al revisar lo que respondió.

Lea el cuerpo guardado, los metadatos de quien invoca el comando, las rutas de fuentes, los datos de integridad y los enlaces entre solicitudes y resultados. Una solicitud enumera sus respuestas registradas; una respuesta identifica su solicitud.

Entregue la asignación guardada a un agente trabajador mediante su anfitrión de agentes. El anfitrión inicia al trabajador. Para un programa, abra el núcleo e índice de cada miembro antes de ejecutarlo. Abra los archivos condicionales completos cuando se cumplan sus condiciones de lectura.
El paquete conserva sus fuentes originales después de cambios posteriores del plan o de las preguntas y respuestas. Compruebe content_hash_verified y cualquier source_integrity_ok/source_problems antes de confiar en él; se informan los archivos administrados modificados o faltantes.

Para registrar la respuesta del trabajador: kaizen.py adaptar delegación aceptar --ayuda.

Uso: `kaizen.py adaptar delegación devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--id` | opción | ID del registro que se leerá o modificará |

Ejemplo: `kaizen.py adaptar delegación devolver --id PACKET_ID --salida_json`
