# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish catalogue text for verify: selectors_arguments."""

from __future__ import annotations

PACK: dict[str, str] = {'flag.report': '--informe',
 'flag.report.help': 'escribe la respuesta completa en un archivo de informe bajo work/, cualquiera sea su longitud, y devuelve las cantidades y su ruta',
 'flag.tokens': '--tokens',
 'flag.tokens.help': 'con una ruta que comprobar, también comprueba el límite de tokens del archivo completo. Requiere el tokenizador de auditoría fijado; sin esta opción se omite ese límite y el resultado lo indica',
 'flag.limit.test.run.help': 'máximo de caracteres de la salida del ejecutor conservados en output_tail; 4000 si se omite'}
