# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English texts of the codebase wiki pages owned by kaizen_components/graph/knowledge."""

PACK = {
    'runtime.manage.graph.wiki.title': 'Codebase wiki',
    'runtime.manage.graph.wiki.introduction': 'One page per folder that holds code, generated from the knowledge graph by '
                                              '`{command}`, so a hand edit is overwritten. Each page says what its folder '
                                              'is for, routes to its subfolders and lists its files with the first sentence '
                                              'of each docstring, then names the command areas whose handler reaches the '
                                              "folder and the folders it calls and that call it, all from the graph's "
                                              'newest revision.',
    'runtime.manage.graph.wiki.up': 'Up: {folder}',
    'runtime.manage.graph.wiki.no_purpose': 'No package docstring says what this folder is for.',
    'runtime.manage.graph.wiki.folders': 'Folders',
    'runtime.manage.graph.wiki.files': 'Files',
    'runtime.manage.graph.wiki.areas': 'Command areas whose handler reaches this folder',
    'runtime.manage.graph.wiki.calls': 'Calls into other folders, as caller and callee pairs',
    'runtime.manage.graph.wiki.callers': 'Calls from other folders, as caller and callee pairs',
}
