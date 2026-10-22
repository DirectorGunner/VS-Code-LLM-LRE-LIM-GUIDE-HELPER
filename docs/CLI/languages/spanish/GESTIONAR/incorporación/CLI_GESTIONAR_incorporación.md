<!-- kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"documentation"} -->
# kaizen.py gestionar incorporación

Registra almacenes de contenido, prepara subtítulos estructurados de YouTube y referencias a fotogramas y admite paquetes verificados con linaje de origen. Los originales permanecen en generation/transcriptor/YT_transcripts. Vuelva a intentar la misma solicitud completa después de una interrupción. Esta área está en desarrollo. Hasta que se diseñe la función, cada invocación responde DENIED_UNDER_DEVELOPMENT.

Abra la página de un verbo para consultar su referencia completa de comandos.

| Verbo | Propósito | Abrir |
| --- | --- | --- |
| `buscar` | Busca almacenes de contenido registrados. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT. | [CLI_GESTIONAR_incorporación_buscar.md](CLI_GESTIONAR_incorporaci%C3%B3n_buscar.md) |
| `devolver` | Devuelve un almacén de contenido registrado. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT. | [CLI_GESTIONAR_incorporación_devolver.md](CLI_GESTIONAR_incorporaci%C3%B3n_devolver.md) |
| `inscribir` | Registra un almacén de contenido: la incorporación de YouTube usa youtube-ingest/v1 en db/ingest.db y la síntesis usa youtube-digest/v1 en db/digest.db. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT. | [CLI_GESTIONAR_incorporación_inscribir.md](CLI_GESTIONAR_incorporaci%C3%B3n_inscribir.md) |
| `preparar_entrega` | Importa unidades exactas de subtítulos y referencias opcionales a fotogramas desde una carpeta de video de YouTube a un almacenamiento estructurado, y devuelve la identidad y los hashes del paquete para su selección y verificación posteriores. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT. | [CLI_GESTIONAR_incorporación_preparar_entrega.md](CLI_GESTIONAR_incorporaci%C3%B3n_preparar_entrega.md) |
| `admitir` | Admite un paquete de origen exacto en un almacén de síntesis tras un comprobante de conformidad de fuente aceptable, y persiste unidades estructuradas y el linaje de admisión mientras conserva las rutas originales de los recursos. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT. | [CLI_GESTIONAR_incorporación_admitir.md](CLI_GESTIONAR_incorporaci%C3%B3n_admitir.md) |
| `conciliar` | Compara los vínculos de paquetes registrados con el contenido almacenado y los recursos de origen actuales, y devuelve las desviaciones y las identidades de las solicitudes pendientes. En desarrollo: cada invocación responde DENIED_UNDER_DEVELOPMENT. | [CLI_GESTIONAR_incorporación_conciliar.md](CLI_GESTIONAR_incorporaci%C3%B3n_conciliar.md) |

Para la incorporación de YouTube, registre el almacén `youtube-ingest/v1` en `db/ingest.db` y el almacén `youtube-digest/v1` en `db/digest.db`; cada archivo contiene filas tipadas. Prepare un JSON de transcripción de `generation/transcriptor/YT_transcripts/<channel>/<video>/`, indicando opcionalmente su manifiesto de fotogramas. La clave predeterminada del paquete es `youtube/<video_id>/<track>/<language>`.

`adaptar fuente adecuar` devuelve unidades acotadas con filtros opcionales de clase, texto y tiempo. Los intervalos temporales de subtítulos incluyen su inicio y excluyen su fin; los tiempos de fotogramas coinciden exactamente. `adaptar fuente presentar` registra un enunciado, una relación support/contradiction/context, una justificación y 1..100 claves de unidades distintas bajo una revisión exacta de investigación, con pertenencia opcional a una tarea o pregunta.

`verificar fuente comprobar` comprueba los hashes del paquete y los recursos actuales. La admisión requiere un comprobante de conformidad de fuente `VERIFIED_ACCEPTABLE` sin hallazgos que identifique `candidate_id`, `object_sha256`, `to_store_id` y `object_key`. La admisión conserva los datos estructurados y el linaje; los recursos de origen permanecen en sus rutas originales. La superposición temporal y la fidelidad de la fuente no demuestran apoyo semántico. `gestionar incorporación conciliar` informa desviaciones y solicitudes pendientes sin reintentarlas.
