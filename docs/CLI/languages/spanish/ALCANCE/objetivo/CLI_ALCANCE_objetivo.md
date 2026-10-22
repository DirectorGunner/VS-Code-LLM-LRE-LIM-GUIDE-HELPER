<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py alcance objetivo

Una declaración duradera y acotada de la intención del usuario y los criterios de aceptación, cuyo registro enumera las investigaciones, los planes y los programas que componen su trabajo, independientemente de cualquier sesión. `crear` y `revisar` aceptan work_ids, los ids de esos registros, que deben existir; el estado del objetivo sigue el de esos registros y nada bajo un objetivo conoce el objetivo.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Busca objetivos por texto o enumera todos en orden. Úselo para localizar un objetivo existente antes de crear uno o de vincularle trabajo. | [CLI_ALCANCE_objetivo_buscar.md](CLI_ALCANCE_objetivo_buscar.md) |
| `devolver` | Devuelve un objetivo por id con su declaración, su alcance, sus supuestos, sus criterios de aceptación, el trabajo que enumera y su id de revisión actual. Úselo cuando se necesite la intención exacta del objetivo o su id de revisión. | [CLI_ALCANCE_objetivo_devolver.md](CLI_ALCANCE_objetivo_devolver.md) |
| `crear` | Crea un objetivo: una declaración duradera de la intención del usuario, con alcance, supuestos y criterios de aceptación opcionales, que enumera los planes, programas y registros de investigación que componen su trabajo. Úselo cuando el usuario declare un resultado que abarque uno o más planes y deba sobrevivir a cualquier sesión. | [CLI_ALCANCE_objetivo_crear.md](CLI_ALCANCE_objetivo_crear.md) |
| `revisar` | Revisa el texto, el alcance, los supuestos, los criterios de aceptación o el trabajo enumerado de un objetivo, protegido por su id de revisión actual. Úselo cuando cambie la intención del usuario o nuevos planes, programas o registros de investigación se sumen al objetivo. | [CLI_ALCANCE_objetivo_revisar.md](CLI_ALCANCE_objetivo_revisar.md) |
