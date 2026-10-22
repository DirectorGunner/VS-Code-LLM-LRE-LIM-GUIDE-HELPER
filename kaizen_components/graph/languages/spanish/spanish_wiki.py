# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Textos en español de las páginas de la wiki del código propios de kaizen_components/graph/knowledge."""

PACK = {
    'runtime.manage.graph.wiki.title': 'Wiki del código',
    'runtime.manage.graph.wiki.introduction': 'Una página por cada carpeta que contiene código, generada a partir del grafo '
                                              'de conocimiento con `{command}`, de modo que una edición manual se '
                                              'sobrescribe. Cada página dice para qué sirve su carpeta, lleva a sus '
                                              'subcarpetas y lista sus archivos con la primera oración de cada docstring, y '
                                              'después nombra las áreas de comandos cuyo manejador alcanza la carpeta y las '
                                              'carpetas a las que llama y que la llaman, todo según la revisión más '
                                              'reciente del grafo.',
    'runtime.manage.graph.wiki.up': 'Subir: {folder}',
    'runtime.manage.graph.wiki.no_purpose': 'Ningún docstring de paquete dice para qué sirve esta carpeta.',
    'runtime.manage.graph.wiki.folders': 'Carpetas',
    'runtime.manage.graph.wiki.files': 'Archivos',
    'runtime.manage.graph.wiki.areas': 'Áreas de comandos cuyo manejador alcanza esta carpeta',
    'runtime.manage.graph.wiki.calls': 'Llamadas a otras carpetas, como pares de llamador y llamado',
    'runtime.manage.graph.wiki.callers': 'Llamadas desde otras carpetas, como pares de llamador y llamado',
}
