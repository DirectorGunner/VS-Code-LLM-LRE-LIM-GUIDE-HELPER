<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar flota

Registro de flota: registra y concilia máquinas. Las concesiones, los latidos y las épocas del coordinador permanecen internos. Cada verbo de flota se ejecuta solo cuando la variable de entorno KAIZEN_DIST_MODE vale observe o active. Con el valor predeterminado, off, cada uno responde DENIED_DIST_MODE_OFF.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Enumera la lista de nodos de la flota, o los nodos que coinciden con un texto. Úselo al buscar un id de nodo o comprobar qué máquinas están registradas. | [CLI_GESTIONAR_flota_buscar.md](CLI_GESTIONAR_flota_buscar.md) |
| `devolver` | Devuelve un nodo de la lista de la flota por id de nodo. Úselo cuando se necesiten el rol, las capacidades o el último latido de un nodo. | [CLI_GESTIONAR_flota_devolver.md](CLI_GESTIONAR_flota_devolver.md) |
| `inscribir` | Registra esta máquina como nodo de la flota con su rol, su nombre visible y sus capacidades. Úselo cuando una máquina se una a la flota como coordinador, trabajador, concentrador o servidor_de_modelos. | [CLI_GESTIONAR_flota_inscribir.md](CLI_GESTIONAR_flota_inscribir.md) |
| `conciliar` | Obtiene los registros de flota del concentrador y los concilia con los de esta máquina, o con acción depurar determina qué nodos quedaron obsoletos por la antigüedad de su latido, o con acción estado informa el estado de la flota sin escribir. Úselo después de que cambie el concentrador o cuando una máquina deje de responder. | [CLI_GESTIONAR_flota_conciliar.md](CLI_GESTIONAR_flota_conciliar.md) |
