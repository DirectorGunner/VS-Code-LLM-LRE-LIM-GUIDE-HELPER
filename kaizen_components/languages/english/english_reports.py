# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English report headings, status labels and rendered output for kaizen_components."""

PACK = {
'core.manage.monitor_messages.config.none': "This project's backend config: none set "
                                             '(embed/text/rerank/pii unconfigured)',
 'core.manage.monitor_messages.config.summary': "This project's backend config:  {summary}",
 'core.manage.monitor_messages.gpu.device': 'GPU{index} {name}  {temperature}  fan {fan}  util {util}  '
                                            'VRAM {used}/{total} MB  {power}/{limit}',
 'core.manage.monitor_messages.gpu.exit': 'nvidia-smi non-zero exit',
 'core.manage.monitor_messages.gpu.missing': 'not found',
 'core.manage.monitor_messages.gpu.unavailable': 'GPU:  nvidia-smi unavailable ({reason})',
 'core.manage.monitor_messages.heading': 'Agent Kaizen: backend monitor   {now}   [{mode}]',
 'core.manage.monitor_messages.mode.once': 'one-shot',
 'core.manage.monitor_messages.ollama.expires': 'expires in {remaining}',
 'core.manage.monitor_messages.ollama.heading': 'Ollama-resident models (system-wide):',
 'core.manage.monitor_messages.ollama.keepalive': 'keep-alive ?',
 'core.manage.monitor_messages.ollama.none': 'Ollama-resident models (system-wide):  none resident',
 'core.manage.monitor_messages.ollama.unreachable': 'Ollama-resident models (system-wide):  unreachable at '
                                                    '{endpoint}',
 'core.manage.monitor_messages.process.heading': 'Live GPU model processes (system-wide):',
 'core.manage.monitor_messages.process.memory': 'mem n/a',
 'core.manage.monitor_messages.process.none': '  none (no python/ollama/comfyui process on the GPU)',
 'core.manage.monitor_messages.process.row': '  [{kind}] pid {pid} {name} {memory}  util {util}',
 'core.manage.monitor_messages.process.unavailable': '  nvidia-smi unavailable',
 'core.manage.monitor_messages.recent.heading': 'Recent Kaizen model calls:',
 'core.manage.monitor_messages.recent.none': 'Recent Kaizen model calls:  none recorded',
 'core.manage.monitor_messages.state.armed': 'armed',
 'core.manage.monitor_messages.state.idle': 'idle',
 'core.manage.monitor_messages.state.loaded': 'loaded',
 'core.manage.monitor_messages.state.off': 'off',
 'core.manage.monitor_messages.state.ready': 'ready',
 'core.manage.monitor_messages.state.unreachable': 'unreachable'
}
