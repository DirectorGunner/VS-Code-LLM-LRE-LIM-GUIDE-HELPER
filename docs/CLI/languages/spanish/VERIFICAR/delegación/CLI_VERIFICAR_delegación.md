<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py verificar delegación

Compruebe si un resultado de delegación tiene fuentes íntegras, evidencia coincidente, comprobaciones completadas y revisión registrada del agente principal. El dictamen es orientativo; la finalización de la tarea permanece separada.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `comprobar` | Comprueba un paquete de resultado de delegación: si sus fuentes están íntegras, si sus hashes de evidencia coinciden, si sus comprobaciones requeridas pasaron y si hay una revisión registrada del agente principal, y responde passed, failed o needs_review. El dictamen es orientativo y la comprobación no ejecuta pruebas. Úselo después de aceptar y revisar el resultado de un agente trabajador, antes de completar las tareas delegadas. | [CLI_VERIFICAR_delegación_comprobar.md](CLI_VERIFICAR_delegaci%C3%B3n_comprobar.md) |
| `registrar` | Registra la revisión del agente principal sobre un resultado delegado, vinculada a la solicitud, el resultado y los archivos comprobados exactos, con su conclusión, sus hallazgos y sus soluciones; el comando no ejecuta las comprobaciones indicadas. Úselo después de ejecutar las comprobaciones requeridas de una delegación y guardar sus archivos de evidencia, para que `verificar delegación comprobar` pueda aprobar el resultado. | [CLI_VERIFICAR_delegación_registrar.md](CLI_VERIFICAR_delegaci%C3%B3n_registrar.md) |
