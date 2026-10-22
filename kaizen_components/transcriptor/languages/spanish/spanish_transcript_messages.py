# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish transcript diagnostics and recovery messages for kaizen_components/transcriptor."""

PACK = {'runtime.scope.transcript_messages.artifact.kind': 'Tipo de archivo de transcripción desconocido: '
                                                    '{artifact}',
 'runtime.scope.transcript_messages.artifact.regular': 'El archivo de transcripción no es un archivo '
                                                       'regular sin enlaces: {path}',
 'runtime.scope.transcript_messages.captions.english': 'No se encontró una transcripción en inglés para '
                                                       'este video. Verifique que haya subtítulos en '
                                                       'inglés y vuelva a ejecutar `kaizen.py {family} '
                                                       '{area} {verb} {flag} <video_id>`.',
 'runtime.scope.transcript_messages.captions.timing': 'Valor de tiempo de transcripción no válido: {error}',
 'runtime.scope.transcript_messages.captions.token': 'Esta transcripción requiere un PoToken y no se puede '
                                                     'obtener sin él.',
 'runtime.scope.transcript_messages.captions.unavailable': 'Este video no tiene transcripciones ni '
                                                           'subtítulos disponibles (o están '
                                                           'deshabilitados).',
 'runtime.scope.transcript_messages.captions.url': 'La pista de subtítulos seleccionada no tiene una URL '
                                                   'de timedtext.',
 'runtime.scope.transcript_messages.captions.xml': 'No se pudo interpretar el XML de la transcripción: '
                                                   '{error}',
 'runtime.scope.transcript_messages.commit.failed': 'No se pudieron guardar los archivos de transcripción: '
                                                    '{error}{detail}',
 'runtime.scope.transcript_messages.commit.kind': 'Tipos de archivo preparado desconocidos: {kinds}',
 'runtime.scope.transcript_messages.commit.reconcile': 'falló la conciliación del archivo canónico de '
                                                       '{label}',
 'runtime.scope.transcript_messages.consent.cookie': 'Se llegó a la página de consentimiento de YouTube y '
                                                     'no se pudo crear una cookie de consentimiento.',
 'runtime.scope.transcript_messages.consent.page': 'No se pudo pasar de la página de consentimiento de '
                                                   'YouTube.',
 'runtime.scope.transcript_messages.input.video_id': 'No se pudo leer un ID de video de 11 caracteres de: '
                                                     '{value}',
 'runtime.scope.transcript_messages.label.artifact': 'archivo de transcripción',
 'runtime.scope.transcript_messages.label.channel': 'directorio del canal',
 'runtime.scope.transcript_messages.label.root': 'raíz de transcripciones',
 'runtime.scope.transcript_messages.label.staged': 'archivo preparado',
 'runtime.scope.transcript_messages.label.video': 'directorio del video',
 'runtime.scope.transcript_messages.layout.video_id': 'La estructura de salida requiere un ID de video de '
                                                      'YouTube de 11 caracteres.',
 'runtime.scope.transcript_messages.network.blocked': 'Socket bloqueado (WinError 10013 / EACCES): este '
                                                      'equipo denegó el acceso de red saliente a este '
                                                      'intérprete ({interpreter}). Causas probables: una '
                                                      'terminal aislada que bloquea la red de los procesos '
                                                      'secundarios, o una política de Windows Firewall que '
                                                      'bloquea las salidas de forma predeterminada y cuya '
                                                      'regla de permiso no coincide con este ejecutable '
                                                      '(las reglas quedan desactualizadas tras migrar un '
                                                      'disco o volumen; vuelva a guardar la regla). '
                                                      'Diagnóstico: si PowerShell `Test-NetConnection '
                                                      'www.youtube.com -Port 443` funciona y este script '
                                                      'falla, se confirma un bloqueo por ejecutable.',
 'runtime.scope.transcript_messages.network.http': 'La solicitud a YouTube falló (HTTP {status}).',
 'runtime.scope.transcript_messages.network.rate_limit': 'YouTube está limitando las solicitudes o '
                                                         'bloqueando esta IP (HTTP 429). Inténtelo más '
                                                         'tarde o desde otra red.',
 'runtime.scope.transcript_messages.network.socket': 'Error de red: {error}',
 'runtime.scope.transcript_messages.network.url': 'Error de red: {error}',
 'runtime.scope.transcript_messages.path.changed': 'El directorio canónico del video cambió durante la '
                                                   'preparación.',
 'runtime.scope.transcript_messages.path.containment': '{label} queda fuera de la raíz de transcripciones: '
                                                       '{path}',
 'runtime.scope.transcript_messages.path.directory': '{label} no es un directorio: {path}',
 'runtime.scope.transcript_messages.path.inspect': 'No se pudo inspeccionar la ruta de salida {path}: '
                                                   '{error}',
 'runtime.scope.transcript_messages.path.link': '{label} no debe ser un enlace simbólico ni una unión: '
                                                '{path}',
 'runtime.scope.transcript_messages.path.prepare': 'No se pudo preparar {label} {path}: {error}',
 'runtime.scope.transcript_messages.player.age': 'El video tiene restricción de edad: {reason}',
 'runtime.scope.transcript_messages.player.api_key': 'No se encontró la clave de API de InnerTube (el '
                                                     'marcado de YouTube puede haber cambiado).',
 'runtime.scope.transcript_messages.player.json': 'YouTube devolvió una respuesta del reproductor que no '
                                                  'se pudo interpretar: {error}',
 'runtime.scope.transcript_messages.player.recaptcha': 'YouTube mostró un reCAPTCHA: esta IP está '
                                                       'bloqueada.',
 'runtime.scope.transcript_messages.player.sign_in': 'YouTube requiere iniciar sesión (detección de bots) '
                                                     'para este video.',
 'runtime.scope.transcript_messages.player.unavailable': 'El video no se puede reproducir: {reason}',
 'runtime.scope.transcript_messages.rollback.incomplete': '; restauración incompleta: {errors}',
 'runtime.scope.transcript_messages.rollback.item': '{label}: {error}',
 'runtime.scope.transcript_messages.rollback.join': '{left}, {right}',
 'runtime.scope.transcript_messages.rollback.stage': 'No se pudieron preparar las copias de restauración '
                                                     'de las transcripciones: {error}',
 'runtime.scope.transcript_messages.stage.failed': 'No se pudieron preparar los archivos de transcripción: '
                                                   '{error}',
 'runtime.scope.transcript_messages.stage.kind': 'Tipos de archivo renderizado desconocidos: {kinds}',
 'runtime.scope.transcript_messages.stage.regular': 'El archivo preparado no es un archivo regular sin '
                                                    'enlaces: {path}'}
