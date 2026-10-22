# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Textos de respuesta en español propios de kaizen_components/verify/code_audit."""

PACK = {
    'runtime.verify.code_audit.answer.checked_js_fallback': 'alternativa de JS comprobado',
    'runtime.verify.code_audit.answer.code_line_count': 'recuento de líneas de código',
    'runtime.verify.code_audit.answer.comment_docstring_line_count': 'recuento de líneas solo de comentario o '
                                                                     'docstring',
    'runtime.verify.code_audit.answer.directory_name_length': 'longitud del nombre de directorio',
    'runtime.verify.code_audit.answer.family_import': (
        'un módulo de la familia {family} importa {module} de la familia {other}, así que mueva lo que ambas '
        'necesitan al nivel superior de kaizen_components'
    ),
    'runtime.verify.code_audit.answer.file_name_length': 'longitud del nombre de archivo',
    'runtime.verify.code_audit.answer.line_character_count': 'recuento de caracteres de la línea',
    'runtime.verify.code_audit.answer.repository_path_depth': 'profundidad de la ruta en el repositorio',
    'runtime.verify.code_audit.answer.repository_path_length': 'longitud de la ruta en el repositorio',
}
