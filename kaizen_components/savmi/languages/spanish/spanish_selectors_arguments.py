# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish catalogue text for savmi: selectors_arguments."""

from __future__ import annotations

PACK: dict[str, str] = {'flag.batch': '--lote',
 'flag.batch.help': (
    'archivo JSON Lines estricto en UTF-8 con solicitudes, una por línea, cada una con los datos que admite una '
    'llamada y el campo de id del registro; todas las líneas se comprueban antes de aplicar ninguna, cada línea es '
    'su propia escritura y el lote se detiene en la primera línea rechazada; se rechaza junto con --id, '
    '--entrada_json y --asignar'),
 'flag.id': '--id',
 'flag.id.help': 'ID del registro que se leerá o modificará',
 'flag.id.annotation.search.help': 'un id de objetivo, plan o tarea; se devuelven las notas más cercanas a esa posición al ascender por la jerarquía de trabajo',
 'flag.help': '--ayuda',
 'flag.input_json': '--entrada_json',
 'flag.input_json.help': 'archivo JSON estricto en UTF-8 para entrada estructurada (sin JSON público en línea)',
 'flag.limit': '--límite',
 'flag.limit.help': 'máximo de filas devueltas; al omitirlo se utiliza el valor predeterminado de cada comando',
 'flag.match': '--coincidencia',
 'flag.match.help': 'una posición de código como ruta o ruta:línea; se devuelven las notas más cercanas a esa posición',
 'flag.output_json': '--salida_json',
 'flag.output_json.help': 'emite exactamente un documento JSON legible por máquina en stdout',
 'flag.plan': '--plan',
 'flag.plan.help': 'id exacto del plan o registro de investigación al que pertenece; limita la búsqueda a sus elementos',
 'flag.query': '--consulta',
 'flag.query.help': 'texto de búsqueda; sin él, la búsqueda enumera todos los registros admisibles en orden determinista',
 'flag.status': '--estatus',
 'flag.status.help': 'conserva únicamente las filas cuyo estado coincide exactamente con este valor',
 'flag.permids': (
    '--ids_permanentes'),
 'flag.permids.help': (
    'usa identificadores permanentes de doctrina en lugar de identificadores visibles: los indicados al '
    'crear y revisar, y los mostrados al devolver')}
