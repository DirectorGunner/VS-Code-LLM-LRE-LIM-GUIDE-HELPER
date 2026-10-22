# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish recovery diagnostics and recovery messages for kaizen_components/reprose_engine/controllers."""

PACK = {'recovery.controller.activation': 'El estado de activación del controlador {index} está mal formado',
 'recovery.controller.bound': 'La evidencia de los controladores excede el límite del lanzador',
 'recovery.controller.contiguous': 'Los índices de los controladores no son contiguos',
 'recovery.controller.index': 'El índice del controlador no está disponible, no es válido o está duplicado',
 'recovery.controller.log': 'La ruta del registro del controlador {index} no está disponible o está mal '
                            'formada',
 'recovery.controller.malformed': 'La evidencia del controlador está mal formada',
 'recovery.controller.pending': 'La propiedad pendiente del controlador {index} está mal formada',
 'recovery.controller.pid': 'El PID del controlador {index} no es válido',
 'recovery.creator.active': 'El PID creador {pid} está activo con un registro vacío',
 'recovery.creator.capture': 'Identidad del creador no disponible: resultado de captura mal formado',
 'recovery.creator.identity': 'La identidad del PID creador {pid} está mal formada',
 'recovery.creator.reason': 'Identidad del PID creador {pid} no disponible: {reason}',
 'recovery.creator.unavailable': 'Identidad del creador no disponible: {error_name}: {error}',
 'recovery.finding.exception': 'La conciliación falló: {error_name}: {error}',
 'recovery.finding.invalid': '{path} (PIDs: {pids}; registro de recuperación no válido)',
 'recovery.finding.problem': '{path} (PIDs: {pids}; {problem})',
 'recovery.finding.refused': 'Admisión del lanzador rechazada por recuperación sin resolver: {findings}',
 'recovery.finding.retained': 'Propiedad conservada dentro del proceso (PIDs: {pids})',
 'recovery.finding.unreadable': '{path} (PIDs: desconocidos; ilegible: {error_name})',
 'recovery.group.active': 'El grupo de procesos está activo',
 'recovery.group.exception': 'Ausencia del grupo no disponible: {error_name}: {error}',
 'recovery.identity.activated': 'El PID {pid} fue activado; la ausencia dentro de la contención de Windows '
                                'no está demostrada',
 'recovery.identity.active': 'El PID {pid} está activo',
 'recovery.identity.birth': 'La identidad de creación del PID {pid} no está disponible o está mal formada',
 'recovery.identity.capture': 'Identidad del PID {pid} no disponible: resultado de captura mal formado',
 'recovery.identity.descendants': 'Permanecen descendientes del PID {pid}: {descendants}',
 'recovery.identity.duplicate': 'El PID {pid} está duplicado entre los controladores',
 'recovery.identity.exception': 'Identidad del PID {pid} no disponible: {error_name}: {error}',
 'recovery.identity.group': 'La evidencia del grupo de procesos del PID {pid} está mal formada',
 'recovery.identity.group_exception': 'Ausencia del grupo del PID {pid} no disponible: {error_name}: '
                                      '{error}',
 'recovery.identity.group_unproven': 'El grupo de procesos del PID {pid} permanece o su ausencia no está '
                                     'demostrada: {detail}',
 'recovery.identity.mismatch': 'La identidad de creación del PID {pid} no coincide',
 'recovery.identity.missing_pid': 'El PID del controlador no está disponible',
 'recovery.identity.reason': 'Identidad del PID {pid} no disponible: {reason}',
 'recovery.identity.table': 'El PID {pid} permanece en la tabla de procesos',
 'recovery.identity.windows_group': 'El PID {pid} tiene evidencia de grupo de procesos de Windows no '
                                    'válida',
 'recovery.interrupted.chronology': 'La cronología del registro de inicio interrumpido es incoherente',
 'recovery.interrupted.contradiction': 'La comprobación de contradicciones de ejecución del inicio '
                                       'interrumpido está mal formada',
 'recovery.interrupted.controller': 'El controlador del inicio interrumpido está mal formado',
 'recovery.interrupted.empty_evidence': 'La prueba del controlador del inicio interrumpido no vincula '
                                        'evidencia de lanzamiento vacía',
 'recovery.interrupted.identity': 'La identidad o el inventario del lanzamiento de inicio interrumpido '
                                  'está mal formado',
 'recovery.interrupted.inventory': 'El inventario de la prueba de inicio interrumpido está incompleto',
 'recovery.interrupted.launch': 'El inicio interrumpido requiere un lanzamiento incompleto de Windows v4',
 'recovery.interrupted.ownership': 'La propiedad o la cronología del controlador del inicio interrumpido '
                                   'está mal formada',
 'recovery.interrupted.path': 'La ruta de campaña del inicio interrumpido no es absoluta y canónica',
 'recovery.interrupted.proof_controller': 'La prueba del controlador del inicio interrumpido está mal '
                                          'formada',
 'recovery.interrupted.proof_identity': 'La identidad o las observaciones de la prueba de inicio '
                                        'interrumpido están mal formadas',
 'recovery.join': '{left}; {right}',
 'recovery.native.errno': '[Errno {errno}] {message}',
 'recovery.native.toolhelp': '{call} falló con el error de Win32 {error}',
 'recovery.proof.absence_kind': 'El tipo de prueba de ausencia al finalizar no es válido',
 'recovery.proof.admission_controllers': 'La prueba de conciliación de admisión no tiene evidencia de los '
                                         'controladores',
 'recovery.proof.admission_identity': 'La prueba de ausencia para la admisión carece de identidades '
                                      'exactas de los controladores',
 'recovery.proof.adoption_completion': 'La prueba de adopción del controlador incumple las condiciones de '
                                       'finalización del inicio',
 'recovery.proof.adoption_incomplete': 'La prueba de adopción del controlador está incompleta',
 'recovery.proof.adoption_malformed': 'La prueba de adopción del controlador está mal formada',
 'recovery.proof.creator': 'La prueba de ausencia del creador está mal formada',
 'recovery.proof.creator_stale': 'La prueba de ausencia del creador carece de evidencia exacta del creador '
                                 'anterior',
 'recovery.proof.creator_successor': 'La prueba de ausencia del creador tiene evidencia inesperada de un '
                                     'sucesor',
 'recovery.proof.inventory': 'El inventario de la prueba de finalización está mal formado',
 'recovery.proof.mixed_malformed': 'La prueba de inicio mixta está mal formada',
 'recovery.proof.mixed_outcome': 'La prueba de inicio mixta no tiene un resultado único',
 'recovery.proof.status_kind': 'El estado final o el tipo de prueba no es válido',
 'recovery.proof.timestamp': 'La prueba de finalización no está disponible o tiene una marca de tiempo no '
                             'válida',
 'recovery.proof.windows_containment': 'Los controladores activados en Windows carecen de una prueba '
                                       'estable de contención',
 'recovery.record.controllers': 'Los controladores están mal formados',
 'recovery.record.invalid': 'Registro de recuperación no válido',
 'recovery.record.object': 'El registro de recuperación no es un objeto',
 'recovery.record.retained_ownership': 'El registro conservado del lanzador tiene controladores cuya '
                                       'propiedad no está resuelta',
 'recovery.record.status': 'Estado de recuperación no válido',
 'recovery.refusal.absence': 'La ausencia del controlador que rechazó el inicio no está disponible',
 'recovery.refusal.binding': 'La evidencia de rechazo del inicio no vincula el lanzamiento',
 'recovery.refusal.console': 'La consola de rechazo del inicio no es válida',
 'recovery.refusal.evidence': 'La evidencia de rechazo del inicio está mal formada',
 'recovery.refusal.inventory': 'El inventario de la prueba de rechazo del inicio no es válido',
 'recovery.table.empty': 'Tabla de procesos no disponible: el lector devolvió una tabla vacía',
 'recovery.table.entries': 'Tabla de procesos no disponible: el lector devolvió entradas mal formadas',
 'recovery.table.exception': 'Tabla de procesos no disponible: {error_name}: {error}',
 'recovery.table.missing': 'Tabla de procesos no disponible: el lector no devolvió ninguna tabla',
 'recovery.table.platform': 'La tabla de procesos no está disponible en esta plataforma',
 'recovery.table.rows': 'Tabla de procesos no disponible: el lector no devolvió filas de procesos',
 'recovery.table.unavailable': 'Tabla de procesos no disponible: {error}',
 'recovery.transaction.active': 'El lanzador sigue activo; el inicio no se ha confirmado',
 'recovery.transaction.binding': 'La vinculación del trabajo de inicio de Windows no es válida',
 'recovery.transaction.cleanup': 'La limpieza del trabajo del controlador abandonado {index} no está '
                                 'demostrada: {observed}',
 'recovery.transaction.commit_binding': 'La confirmación del inicio no corresponde a este controlador',
 'recovery.transaction.commit_timeout': 'El lanzador no confirmó el inicio del controlador dentro del '
                                        'límite de inicio',
 'recovery.transaction.contract': 'El contrato de propiedad del inicio de Windows no es válido',
 'recovery.transaction.count': 'La observación del trabajo activo carece de su cantidad de procesos',
 'recovery.transaction.creator': 'La identidad del lanzador no está disponible; el abandono del inicio no '
                                 'está demostrado',
 'recovery.transaction.creator_ended': 'El lanzador terminó antes de confirmar el inicio del controlador',
 'recovery.transaction.identities': 'El inicio confirmado carece de identidades de controladores activados',
 'recovery.transaction.index': 'El índice de propiedad del inicio de Windows no es válido',
 'recovery.transaction.inventory': 'El inventario de propiedad del inicio de Windows no es válido',
 'recovery.transaction.journal_bound': 'El registro de inicio excede su límite de bytes',
 'recovery.transaction.observation': 'La observación del trabajo del controlador está mal formada',
 'recovery.transaction.proof': 'La prueba de inicio contenido está mal formada',
 'recovery.transaction.proof_creator': 'La prueba de inicio contenido carece de la ausencia del creador',
 'recovery.transaction.proof_empty': 'La prueba de inicio contenido carece de un trabajo propio vacío',
 'recovery.transaction.proof_inventory': 'El inventario de la prueba de inicio contenido está incompleto',
 'recovery.transaction.query': 'Consulta del trabajo del controlador {index} no disponible: {observed}',
 'recovery.transaction.token': 'El token de propiedad del inicio de Windows no es válido',
 'recovery.unknown': 'desconocidos'}
