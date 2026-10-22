# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish source intake and selection guidance for kaizen_components."""

PACK = {'intake.assets': 'restaure los recursos de origen fijados o prepare una nueva generación antes de '
                  'continuar',
 'intake.identity': 'indique el almacén registrado exacto, la clave del objeto y una generación expresada '
                    'como entero positivo',
 'intake.lineage': 'proporcione from_store_id, candidate_id y verification_id exactos para la admisión en '
                   'síntesis',
 'intake.ownership': 'seleccione una revisión de investigación y tareas o preguntas pertenecientes a ese '
                     'registro de investigación',
 'intake.package_conflict': 'utilice una nueva generación; el paquete y el linaje existentes son '
                            'inmutables',
 'intake.package_invalid': 'proporcione un paquete youtube-v1 íntegro con los campos tipados exactos y los '
                           'hashes canónicos de unidades y paquete',
 'intake.package_missing': 'indique una clave de objeto exacta existente y una generación positiva',
 'intake.selection': 'proporcione un enunciado redactado, una relación support|contradiction|context, una '
                     'justificación y entre 1..100 claves de unidades existentes y distintas',
 'intake.selector': 'proporcione offset >= 0, limit 1..500, kind caption|frame y un tiempo finito no '
                    'negativo',
 'intake.source.changed': 'vuelva a intentar cuando los archivos de origen dejen de cambiar y revise los '
                          'nuevos hashes de origen',
 'intake.source.invalid': 'vuelva a enviar una transcripción de YouTube o un manifiesto de fotogramas '
                          'válido con el campo indicado corregido',
 'intake.source.path': 'seleccione archivos de origen existentes dentro de la misma carpeta de canal/video '
                       'de generation/transcriptor/YT_transcripts, sin enlaces ni recorridos hacia '
                       'directorios superiores',
 'intake.source.read': 'restaure archivos de origen legibles en las rutas declaradas y vuelva a intentar',
 'intake.store_io': 'inspeccione el acceso al almacén y vuelva a intentar la misma solicitud después de '
                    'resolver el error del sistema de archivos o de SQLite',
 'intake.store_location': 'registre el almacén de incorporación en db/ingest.db o el almacén de síntesis '
                          'en db/digest.db',
 'intake.store_missing': 'prepare o admita un paquete antes de leer este almacén',
 'intake.store_role': 'indique un almacén de contenido de incorporación o síntesis',
 'intake.store_schema': 'registre un nuevo almacén de contenido compatible; inspeccione la base de datos '
                        'existente sin cambiar su finalidad'}
