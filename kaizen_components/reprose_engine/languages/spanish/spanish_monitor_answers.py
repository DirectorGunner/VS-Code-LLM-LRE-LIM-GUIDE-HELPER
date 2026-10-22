# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Textos de respuesta en español propios de kaizen_components/reprose_engine/monitor."""

PACK = {
    'runtime.reprose_engine.monitor.answer.completion_snapshot_supplied_controller': 'No se proporcionó ninguna '
                                                                                     'instantánea de finalizaciones a '
                                                                                     'este controlador.',
    'runtime.reprose_engine.monitor.answer.marker': 'marcador {kind}',
    'runtime.reprose_engine.monitor.answer.runner_executable': 'El ejecutable del ejecutor no es un archivo: {path}',
    'runtime.reprose_engine.monitor.answer.runner_published_span_progress': 'Progreso de tramos publicado por el '
                                                                            'ejecutor, no finalizaciones de página '
                                                                            'aceptadas. Las respuestas en modo archivo '
                                                                            'pueden avanzar varios tramos a la vez. '
                                                                            'Solo el trabajo en curso muestra progreso '
                                                                            'de tramos.',
    'runtime.reprose_engine.monitor.answer.work_span_progress': 'Progreso de tramos de trabajo',
}
