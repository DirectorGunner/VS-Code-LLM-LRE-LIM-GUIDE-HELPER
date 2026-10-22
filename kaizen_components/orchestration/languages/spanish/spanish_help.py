# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish daemon help, layout labels and admission guidance for orchestration."""

PACK = {
    'daemon.answers.action': 'indique {flag} con un objeto JSON UTF-8 de hasta 256 KiB',
    'daemon.answers.shape': 'el archivo de respuestas debe contener un objeto JSON con ids de preguntas de '
                          'tipo texto',
    'daemon.answers.size': 'el archivo de respuestas supera los 256 KiB',
    'daemon.approve.action': 'indique solo {approval}, o indique tanto {correlation} como {session}',
    'daemon.arguments': 'argumentos',
    'daemon.command_metavar': 'COMANDO',
    'daemon.commands': 'comandos',
    'daemon.description': 'Demonio supervisor de Kaizen: mantiene la propiedad verificable de los procesos de '
                        'proveedores y ofrece comandos de control en vivo.',
    'daemon.error.action': 'ejecute {command} {help}, corrija el argumento indicado y vuelva a intentarlo',
    'daemon.error.message': 'Los argumentos del comando del demonio no son válidos.',
    'daemon.help': 'mostrar esta ayuda y salir',
    'daemon.help.command.approve': 'resolver una aprobación pendiente por la interfaz de bucle local',
    'daemon.help.command.attach': 'conectar una sesión entre máquinas por la interfaz de bucle local',
    'daemon.help.command.cancel': 'cancelar una ejecución con un estado verificable por la interfaz de bucle '
                                'local',
    'daemon.help.command.dispatch-poll': 'ejecutar un ciclo del ejecutor de despachos por la interfaz de '
                                       'bucle local',
    'daemon.help.command.orchestrate': 'despachar trabajo a este nodo y consultar su ejecución sin interfaz '
                                     'gráfica',
    'daemon.help.command.run': 'ejecutar el demonio supervisor del espacio de trabajo',
    'daemon.help.command.session': 'conducir una conversación de varios turnos bajo una ejecución del '
                                 'registro por la interfaz de bucle local',
    'daemon.help.command.status': 'consultar el demonio local por la interfaz de bucle local',
    'daemon.help.command.steer': 'orientar una ejecución o sesión activa por la interfaz de bucle local',
    'daemon.help.session.capabilities': 'listar las capacidades de cada motor en caché; la opción de '
                                      'actualización vuelve a consultar el catálogo',
    'daemon.help.session.close': 'cerrar una conversación inactiva y registrar su única finalización exitosa',
    'daemon.help.session.events': 'reproducir los eventos registrados de una ejecución de conversación '
                                'mediante consulta prolongada',
    'daemon.help.session.interrupt': 'interrumpir una ejecución dirigida al comienzo del siguiente ciclo',
    'daemon.help.session.kill': 'detener una ejecución dirigida de forma permanente',
    'daemon.help.session.list': 'listar las conversaciones con sus ejecuciones vinculadas en orden',
    'daemon.help.session.start': 'iniciar una sesión dirigida con un modelo local y su primer turno',
    'daemon.help.session.steer': 'inyectar una instrucción de orientación en un turno activo',
    'daemon.help.session.turn': 'enviar la siguiente consigna a una conversación inactiva',
    'daemon.options': 'opciones',
    'daemon.supervisor.already_running': 'un supervisor ya administra este espacio de trabajo; use {command}',
    'daemon.supervisor.token_authority': 'no se pudo verificar la ruta del token de control',
    'daemon.supervisor.workspace_absolute': '{flag} debe indicar un único directorio existente con una ruta '
                                          'absoluta canónica',
    'daemon.supervisor.workspace_canonical': '{flag} debe indicar un único directorio existente con una ruta '
                                           'absoluta canónica sin redirecciones',
    'daemon.usage': 'uso:',
}
