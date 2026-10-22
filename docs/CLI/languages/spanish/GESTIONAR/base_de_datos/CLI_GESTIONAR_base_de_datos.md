<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar base_de_datos

Administra el ciclo de vida de la base de datos de control y la documentación generada de su esquema.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `conciliar` | Inicializa la base de datos de control y sus carpetas administradas, o lleva una base de datos existente a las declaraciones actuales. Úselo en la primera instalación, después de una actualización o cuando un comando se rechace por el estado del esquema. | [CLI_GESTIONAR_base_de_datos_conciliar.md](CLI_GESTIONAR_base_de_datos_conciliar.md) |
| `purgar` | Planifica la eliminación de los registros raíz indicados, o aplica exactamente ese plan guardado una vez confirmado su plan_sha256. Úselo cuando el propietario pida eliminar registros concretos de la base de datos de control. | [CLI_GESTIONAR_base_de_datos_purgar.md](CLI_GESTIONAR_base_de_datos_purgar.md) |
| `respaldar` | Crea una copia de seguridad recuperable de la base de datos de control en su carpeta de copias de seguridad, con un manifiesto de hashes. Úselo cuando el propietario pida una copia de seguridad. | [CLI_GESTIONAR_base_de_datos_respaldar.md](CLI_GESTIONAR_base_de_datos_respaldar.md) |
| `restaurar` | Planifica la restauración de la base de datos de control desde una carpeta de copia de seguridad, que es la opción por defecto, o aplica exactamente ese plan una vez confirmado su hash, tomando antes una instantánea de rescate de la base de datos actual. Úselo cuando la base de datos deba volver a un estado respaldado. | [CLI_GESTIONAR_base_de_datos_restaurar.md](CLI_GESTIONAR_base_de_datos_restaurar.md) |
| `depurar` | Elimina las asignaciones de trabajo registradas cuyas carpetas no contienen ningún archivo, borrando cada fila y su carpeta vacía; las carpetas que contienen algún archivo y las carpetas que ninguna asignación registra se conservan. Úselo cuando `gestionar arnés estatus` cuente asignaciones de trabajo sin vincular que nunca se usaron. | [CLI_GESTIONAR_base_de_datos_depurar.md](CLI_GESTIONAR_base_de_datos_depurar.md) |
| `esquema` | Regenera o comprueba docs/DB_SCHEMA_KAIZEN.md contra las declaraciones del esquema sin cambiar la base de datos activa; con --proyectos, ejecutado desde Kaizen, también lleva la base de datos de control de cada proyecto registrado al esquema actual y escribe sus páginas de esquema. Úselo después de que cambie una declaración del esquema. | [CLI_GESTIONAR_base_de_datos_esquema.md](CLI_GESTIONAR_base_de_datos_esquema.md) |
