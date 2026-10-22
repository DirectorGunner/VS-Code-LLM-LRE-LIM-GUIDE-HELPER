<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py adaptar delegación

Delegue programas, planes, investigaciones, tareas o tareas seleccionadas mediante el diseño acordado con el usuario. Conserve cada asignación y sus respuestas vinculadas como paquetes recuperables.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Busca paquetes de delegación por destino exacto, por texto o por estado respondido o sin_responder. Úselo para seguir qué asignaciones aún esperan la respuesta de un agente trabajador. | [CLI_ADAPTAR_delegación_buscar.md](CLI_ADAPTAR_delegaci%C3%B3n_buscar.md) |
| `devolver` | Devuelve un paquete guardado de solicitud o de respuesta con su cuerpo, sus fuentes, sus datos de integridad y sus paquetes vinculados. Úselo al entregar una asignación a un agente trabajador o al revisar lo que respondió. | [CLI_ADAPTAR_delegación_devolver.md](CLI_ADAPTAR_delegaci%C3%B3n_devolver.md) |
| `preparar` | Guarda un paquete de asignación para un programa, plan, registro de investigación, tarea o tareas elegidas, vinculado a la especificación de diseño acordada con el usuario y a sus revisiones de origen. Úselo al entregar trabajo acotado a un subagente u otro agente trabajador, una vez registradas las decisiones del usuario y vinculada la especificación al plan. | [CLI_ADAPTAR_delegación_preparar.md](CLI_ADAPTAR_delegaci%C3%B3n_preparar.md) |
| `aceptar` | Registra la respuesta de un agente trabajador contra el paquete de solicitud original, lo que marca la solicitud como respondida. Úselo cuando un agente trabajador delegado devuelva su resultado; el agente principal aún revisa el alcance, los cambios y la evidencia, y los comprueba con `verificar delegación comprobar`, antes de completar cualquier tarea. | [CLI_ADAPTAR_delegación_aceptar.md](CLI_ADAPTAR_delegaci%C3%B3n_aceptar.md) |

Flujo de trabajo:

1. Acuerde el diseño con el usuario; registre las decisiones mediante alcance pregunta preguntar y alcance respuesta crear.
2. Organice el diseño en un núcleo pequeño y archivos condicionales completos, cada uno con una condición de lectura.
3. Vincule esa especificación a una revisión de plan. La ayuda de preparación explica el manifiesto y el vínculo.
4. Prepare una asignación para el destino elegido; mantenga su cuerpo final dentro del límite de caracteres configurado.
5. Recupere la solicitud guardada y entréguela a un agente trabajador. Su anfitrión de agentes inicia al trabajador.
6. Siga las solicitudes sin responder mediante buscar o adaptar situación informar para toda la jerarquía.
7. Acepte la respuesta del trabajador, vinculada a la solicitud original.
8. Revise el alcance, los cambios y la evidencia; utilice verificar delegación comprobar antes de completar el trabajo.

Abra únicamente los detalles del paso que necesita:
    kaizen.py adaptar delegación preparar --ayuda
    kaizen.py adaptar delegación devolver --ayuda
    kaizen.py adaptar delegación buscar --ayuda
    kaizen.py adaptar delegación aceptar --ayuda
    kaizen.py verificar delegación comprobar --ayuda
