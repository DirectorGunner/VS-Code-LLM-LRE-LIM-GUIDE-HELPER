# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish report headings, status labels and rendered output for kaizen_components."""

PACK = {
'core.manage.monitor_messages.config.none': 'Configuración de motores de este proyecto: ninguna '
                                             '(embed/text/rerank/pii sin configurar)',
 'core.manage.monitor_messages.config.summary': 'Configuración de motores de este proyecto:  {summary}',
 'core.manage.monitor_messages.gpu.device': 'GPU{index} {name}  {temperature}  ventilador {fan}  uso '
                                            '{util}  VRAM {used}/{total} MB  {power}/{limit}',
 'core.manage.monitor_messages.gpu.exit': 'nvidia-smi terminó con un código distinto de cero',
 'core.manage.monitor_messages.gpu.missing': 'no encontrado',
 'core.manage.monitor_messages.gpu.unavailable': 'GPU:  nvidia-smi no disponible ({reason})',
 'core.manage.monitor_messages.heading': 'Agent Kaizen: monitor de motores   {now}   [{mode}]',
 'core.manage.monitor_messages.mode.once': 'una consulta',
 'core.manage.monitor_messages.ollama.expires': 'vence en {remaining}',
 'core.manage.monitor_messages.ollama.heading': 'Modelos residentes en Ollama (todo el sistema):',
 'core.manage.monitor_messages.ollama.keepalive': 'permanencia ?',
 'core.manage.monitor_messages.ollama.none': 'Modelos residentes en Ollama (todo el sistema):  ninguno',
 'core.manage.monitor_messages.ollama.unreachable': 'Modelos residentes en Ollama (todo el sistema):  '
                                                    'inaccesible en {endpoint}',
 'core.manage.monitor_messages.process.heading': 'Procesos de modelos activos en la GPU (todo el sistema):',
 'core.manage.monitor_messages.process.memory': 'mem n/d',
 'core.manage.monitor_messages.process.none': '  ninguno (sin procesos de python/ollama/comfyui en la GPU)',
 'core.manage.monitor_messages.process.row': '  [{kind}] pid {pid} {name} {memory}  uso {util}',
 'core.manage.monitor_messages.process.unavailable': '  nvidia-smi no disponible',
 'core.manage.monitor_messages.recent.heading': 'Llamadas recientes a modelos de Kaizen:',
 'core.manage.monitor_messages.recent.none': 'Llamadas recientes a modelos de Kaizen:  ninguna registrada',
 'core.manage.monitor_messages.state.armed': 'preparado',
 'core.manage.monitor_messages.state.idle': 'inactivo',
 'core.manage.monitor_messages.state.loaded': 'cargado',
 'core.manage.monitor_messages.state.off': 'desactivado',
 'core.manage.monitor_messages.state.ready': 'listo',
 'core.manage.monitor_messages.state.unreachable': 'inaccesible'
}
