# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish daemon argument tokens and their help for orchestration."""

PACK = {
    'daemon.flag.answers-json-file': '--archivo-json-de-respuestas',
    'daemon.flag.approval-id': '--id-de-aprobación',
    'daemon.flag.approval-timeout': '--espera-de-aprobación',
    'daemon.flag.auth-mode': '--modo-de-autenticación',
    'daemon.flag.controller': '--controlador',
    'daemon.flag.correlation-id': '--id-de-correlación',
    'daemon.flag.decision': '--decisión',
    'daemon.flag.engine': '--motor',
    'daemon.flag.expected-epoch': '--época-esperada',
    'daemon.flag.expected-node': '--nodo-esperado',
    'daemon.flag.full-opt-in': '--confirmar-acceso-total',
    'daemon.flag.instruction': '--instrucción',
    'daemon.flag.limit': '--límite',
    'daemon.flag.max-turns': '--máximo-de-turnos',
    'daemon.flag.model': '--modelo',
    'daemon.flag.permission-mode': '--modo-de-permisos',
    'daemon.flag.prompt': '--consigna',
    'daemon.flag.reasoning-effort': '--esfuerzo-de-razonamiento',
    'daemon.flag.refresh': '--actualizar',
    'daemon.flag.run': '--ejecución',
    'daemon.flag.scope': '--alcance',
    'daemon.flag.session': '--sesión',
    'daemon.flag.since': '--desde',
    'daemon.flag.task': '--tarea',
    'daemon.flag.wait': '--espera',
    'daemon.flag.workspace-root': '--raíz-del-espacio',
    'daemon.help.flag.answers-json-file': 'solo para requestUserInput: objeto JSON UTF-8 acotado que asigna '
                                        'una respuesta al id de cada pregunta de texto libre',
    'daemon.help.flag.approval-id': 'id de la solicitud de aprobación; usarlo solo, en lugar del par de '
                                  'correlación y sesión',
    'daemon.help.flag.approval-timeout': 'espera de aprobación en segundos; valor predeterminado del '
                                       'servidor: 300',
    'daemon.help.flag.auth-mode': 'modo de facturación y autenticación; local_llm no usa autenticación',
    'daemon.help.flag.controller': 'filtrar según si Kaizen o un arnés externo controla el ciclo de '
                                 'conversación',
    'daemon.help.flag.correlation-id': 'correlation_id del flujo approval/open; acompañarlo con el id de '
                                     'sesión para evitar una condición de carrera',
    'daemon.help.flag.decision': 'aprobar o denegar la solicitud',
    'daemon.help.flag.engine': 'canal del motor de modelos locales indicado por las capacidades de sesión',
    'daemon.help.flag.expected-epoch': 'época actual del nodo de la sesión',
    'daemon.help.flag.expected-node': 'nodo propietario actual de la sesión',
    'daemon.help.flag.full-opt-in': 'confirmación nueva, que nunca se guarda, requerida por el modo de '
                                  'permisos totales',
    'daemon.help.flag.instruction': 'texto de la instrucción de orientación',
    'daemon.help.flag.limit': 'cantidad máxima de resultados; la lista de sesiones admite 1..1000 y usa 100 '
                            'de forma predeterminada',
    'daemon.help.flag.max-turns': 'establecer un límite de turnos diferente',
    'daemon.help.flag.model': 'id del modelo; al omitirlo se usa el valor predeterminado del adaptador',
    'daemon.help.flag.permission-mode': 'modo de permisos de la interfaz; el servidor usa planificación de '
                                      'forma predeterminada',
    'daemon.help.flag.prompt': 'consigna de este turno',
    'daemon.help.flag.reasoning-effort': 'esfuerzo de razonamiento; solo para canales de proveedores',
    'daemon.help.flag.refresh': 'reconstruir la caché de capacidades mediante una consulta al catálogo de '
                              'modelos',
    'daemon.help.flag.run': 'id de la ejecución del agente',
    'daemon.help.flag.scope': 'alcance del arrendamiento que este nodo debe poseer',
    'daemon.help.flag.session': 'id de la sesión; la aprobación por correlación requiere ambos '
                              'identificadores',
    'daemon.help.flag.since': 'devolver eventos posteriores a este cursor sequence_no; 0 devuelve el '
                            'historial completo',
    'daemon.help.flag.task': 'token de la tarea que se despachará a este nodo',
    'daemon.help.flag.wait': 'segundos de consulta prolongada para esperar eventos nuevos; máximo del '
                           'servidor: 25',
    'daemon.help.flag.workspace-root': 'raíz canónica del espacio de trabajo gobernado; el inicio de sesión '
                                     'requiere la raíz exacta certificada por las capacidades',
    'daemon.help.output_json': 'emitir JSON legible por programas',
}
