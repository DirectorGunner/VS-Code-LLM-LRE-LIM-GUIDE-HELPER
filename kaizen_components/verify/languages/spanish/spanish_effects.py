# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish catalogue text for verify: effects."""

from __future__ import annotations

PACK: dict[str, str] = {'effect.audit.lint': 'comprueba los archivos de código contra los límites declarados; sin una ruta, registra la ejecución, cada hallazgo y el inventario de código medido; si se supera el umbral de hallazgos o se utiliza `--informe`, también escribe la respuesta en un archivo de informe dentro de su propio directorio de trabajo asignado bajo work/',
 'effect.audit.contract_lint': 'comprueba si la prosa contiene relleno, expresiones evasivas y oraciones casi duplicadas; si se supera el umbral de hallazgos o se utiliza `--informe`, escribe la respuesta en un archivo de informe dentro de su propio directorio de trabajo asignado bajo work/; en los demás casos no escribe nada',
 'effect.audit.pii_scan': 'examina el texto en busca de secretos y datos personales y registra el análisis, conservando hashes de los fragmentos y nunca el texto; el análisis es orientativo y el control de ocultación de datos sensibles mediante expresiones regulares sigue siendo la única comprobación de datos personales que rechaza una escritura; si se supera el umbral de hallazgos o se utiliza `--informe`, también escribe la respuesta en un '
                          'archivo de informe dentro de su propio directorio de trabajo asignado bajo work/',
 'effect.evidence.receipt': 'agrega un comprobante de evidencia específico del dominio'}
