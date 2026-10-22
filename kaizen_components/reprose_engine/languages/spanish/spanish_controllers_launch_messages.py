# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish launch diagnostics and recovery messages for kaizen_components/reprose_engine/controllers."""

PACK = {'launcher.acquisition.no_outcome': 'La adquisición del lanzador terminó sin un proceso del sistema '
                                    'operativo ni un error',
 'launcher.acquisition.rejected': 'Se rechazó el inicio del trabajador de adquisición del lanzador',
 'launcher.attributes.bind': 'No se pueden vincular los atributos de creación del controlador '
                             'independiente',
 'launcher.attributes.initialize': 'No se pueden inicializar los atributos del controlador independiente',
 'launcher.attributes.size': 'No se puede determinar el tamaño de los atributos del controlador '
                             'independiente',
 'launcher.binding.birth': 'La identidad de creación del controlador independiente no está disponible',
 'launcher.binding.descent': 'El controlador no desciende de su proceso raíz de inicio exacto',
 'launcher.binding.failed': 'Falló el vínculo de inicio del controlador independiente: {error}',
 'launcher.binding.journal_bound': 'El registro de inicio supera su límite de bytes',
 'launcher.binding.journal_malformed': 'El registro de inicio está mal formado',
 'launcher.binding.malformed': 'El vínculo de inicio del controlador independiente está mal formado',
 'launcher.binding.redirected': 'La ruta del registro de inicio está redirigida',
 'launcher.binding.root_identity': 'La identidad o la activación del proceso raíz del inicio no está '
                                   'disponible',
 'launcher.binding.token': 'El token del registro de inicio no corresponde a este controlador',
 'launcher.campaign.missing': 'No se encontró el archivo de campaña: {path}',
 'launcher.controllers.bound': 'La cantidad de controladores debe estar entre 1 y 64',
 'launcher.environment.invalid': 'El entorno del controlador independiente no es válido',
 'launcher.identity.capture': 'No se pudo obtener la identidad del proceso del controlador independiente '
                              '{pid}',
 'launcher.job.close': 'No se puede cerrar el objeto de trabajo del controlador independiente',
 'launcher.job.close_collision': 'No se puede cerrar el objeto de trabajo del controlador independiente '
                                 'cuyo nombre ya existe',
 'launcher.job.close_inherited': 'No se puede cerrar el identificador heredado del objeto de trabajo del '
                                 'controlador independiente',
 'launcher.job.create': 'No se puede crear el objeto de trabajo del controlador independiente',
 'launcher.job.exists': 'El nombre del objeto de trabajo del controlador independiente ya existe',
 'launcher.job.identity': 'La identidad del objeto de trabajo del controlador independiente está mal '
                          'formada',
 'launcher.job.name': 'El nombre del objeto de trabajo del controlador independiente está mal formado',
 'launcher.job.native': '{action}: {error}',
 'launcher.job.ownership': 'No se puede establecer la propiedad del objeto de trabajo del controlador '
                           'independiente',
 'launcher.job.windows': 'Los objetos de trabajo de controladores independientes requieren Windows',
 'launcher.max_files.bound': 'max_files debe ser un entero positivo',
 'launcher.process.create_contained': 'No se puede crear el controlador independiente dentro de su '
                                      'contención',
 'launcher.process.missing': 'El controlador iniciado no tiene un proceso',
 'launcher.receipt.binding': 'El comprobante del lanzador no está vinculado al registro actual',
 'launcher.receipt.conflict': 'El comprobante del lanzador entra en conflicto con el registro terminal',
 'launcher.receipt.controllers': 'El inventario de controladores del comprobante del lanzador está mal '
                                 'formado',
 'launcher.receipt.identity': 'El comprobante del lanzador cambia la identidad del inicio de origen',
 'launcher.receipt.malformed': 'El comprobante del lanzador está mal formado',
 'launcher.receipt.proof': 'La prueba del comprobante del lanzador no es válida: {problem}',
 'launcher.receipt.terminal': 'El registro terminal del comprobante del lanzador está mal formado',
 'launcher.recovery.action': 'Revise recovery_findings para identificar el registro exacto, los PIDs y la '
                             'evidencia de propiedad faltante; no elimine el registro ni repita los '
                             'inicios a ciegas. Los traspasos conservados válidos se concilian '
                             'automáticamente al iniciar; {flag_dry_run} comprueba la misma evidencia sin '
                             'modificarla',
 'launcher.recovery.controller_index': 'El registro del lanzador no tiene el índice de controlador {index}',
 'launcher.recovery.creator': 'La identidad del creador del lanzador no está disponible',
 'launcher.recovery.directory': 'El almacenamiento conservado del lanzador no es un directorio regular',
 'launcher.recovery.outside': 'El almacenamiento conservado del lanzador sale de su directorio de procesos',
 'launcher.spawn.rollback': 'Falló la creación del proceso del controlador ({primary}); falló la reversión '
                            '({cleanup})',
 'launcher.spawn.shape': 'La forma de creación del controlador independiente con contención no es '
                         'compatible',
 'launcher.startup.attributes': 'Los atributos de inicio del controlador independiente no son compatibles',
 'launcher.startup.rollback': 'Falló el inicio del controlador ({startup}); falló la reversión '
                              '({rollback}); {recovery}',
 'launcher.terminal.controllers': 'Se rechaza el registro terminal mal formado: controllers',
 'launcher.terminal.malformed': 'Se rechaza el registro terminal mal formado: {problem}',
 'launcher.thread.close': 'No se puede cerrar el hilo del controlador independiente',
 'launcher.workers.capacity': '{controllers} controladores x {workers} trabajadores, con {held} trabajadores '
                              'que ya ocupan controladores activos, supera reprose_engine.max_total_workers '
                              '({maximum}); reduzca {flag_controllers} o {flag_workers}, o espere a que termine '
                              'un controlador'}
