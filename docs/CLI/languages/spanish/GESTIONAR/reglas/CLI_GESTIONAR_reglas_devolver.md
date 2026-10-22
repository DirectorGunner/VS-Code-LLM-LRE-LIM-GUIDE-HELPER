<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar reglas devolver

Lea el [flujo de trabajo del área y los requisitos previos compartidos](CLI_GESTIONAR_reglas.md) antes de utilizar este comando.

Devuelve el texto exacto, los hashes, el linaje y los metadatos de una revisión guardada de una regla, por id de entidad, de revisión o visible, o la revisión publicada de un documento con --id_de_documento. Úselo cuando se necesite el texto exacto de una regla, por ejemplo antes de editarla o citarla.

Utilice --id con una entidad, revisión o ID visible calificado por documento; --estado borrador o historial selecciona revisiones no publicadas o históricas. --id_de_documento por sí solo devuelve la revisión publicada de ese documento: ruta, metadatos, estructura envolvente, file_sha256 y miembros ordenados.

Uso: `kaizen.py gestionar reglas devolver [opciones]`

| Argumento | Requiere | Significado |
| --- | --- | --- |
| `--salida_json` | opción | emite exactamente un documento JSON legible por máquina en stdout |
| `--repositorio` | opción | carpeta que contiene las fuentes de doctrina sobre las que se trabajará; por defecto, la carpeta de Kaizen del proyecto seleccionado, que es $KAIZEN para Kaizen; el alcance máquina utiliza $KAIZEN, la instalación actual de Kaizen |
| `--alcance` | opción | proyecto (predeterminado) o máquina; máquina se aplica solo a reglas. Valores admitidos: proyecto \| máquina. |
| `--id` | opción | ID del registro que se leerá o modificará |
| `--id_de_documento` | opción | califica un elemento por la identidad permanente del documento; por sí solo en devolver, selecciona ese documento publicado |
| `--estado` | opción | publicado (predeterminado), borrador o historial; los IDs exactos de revisión pueden seleccionar contenido histórico. Valores admitidos: publicado \| borrador \| historial. |

Ejemplo: `kaizen.py gestionar reglas devolver --id ENTITY_OR_REVISION_ID --salida_json`
