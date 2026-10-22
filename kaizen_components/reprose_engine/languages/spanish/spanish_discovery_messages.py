# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish discovery diagnostics and recovery messages for kaizen_components/reprose_engine."""

PACK = {'discovery.entry.depth': '{location}.depth debe ser un entero entre 1 y {maximum}',
 'discovery.entry.duplicate': '{location}.path está declarado dos veces: {declared}',
 'discovery.entry.keys': '{location} contiene claves desconocidas: {fields}',
 'discovery.entry.object': '{location} debe ser un objeto',
 'discovery.entry.path': '{location}.path debe ser una cadena',
 'discovery.marker.entries_positive': 'el límite de entradas de marcadores debe ser positivo',
 'discovery.marker.files_positive': 'el límite de archivos de marcadores debe ser positivo',
 'discovery.marker.inventory': 'el inventario de marcadores supera {maximum} archivos: {declared}',
 'discovery.marker.name': 'el nombre del marcador debe ser un solo componente de ruta seguro',
 'discovery.marker.redirected': 'el marcador está redirigido: {path}',
 'discovery.marker.scan': 'la búsqueda de marcadores supera {maximum} entradas: {declared}',
 'discovery.path.blank': 'la ruta declarada no puede estar vacía ni tener espacios al inicio o al final: '
                         '{value}',
 'discovery.path.escape': 'la ruta declarada sale de su raíz: {value}',
 'discovery.path.relative': 'la ruta declarada debe ser relativa a su raíz y usar barras diagonales: '
                            '{value}',
 'discovery.path.resolve': 'no se puede resolver la ruta declarada de forma segura: {value}',
 'discovery.path.segments': 'la ruta declarada no puede contener segmentos . ni ..: {value}',
 'discovery.registry.bytes': 'el archivo de raíces de búsqueda supera su límite de bytes',
 'discovery.registry.escape': 'el archivo de raíces de búsqueda sale de la raíz de la herramienta: '
                              '{target}',
 'discovery.registry.keys': 'las raíces de búsqueda contienen claves desconocidas: {fields}',
 'discovery.registry.kind': 'las raíces de búsqueda declaran kind {actual}, se esperaba {expected}',
 'discovery.registry.load': 'no se pueden cargar las raíces de búsqueda desde {source}: {error}',
 'discovery.registry.object': 'las raíces de búsqueda deben ser un objeto JSON: {source}',
 'discovery.registry.read': 'no se puede leer el archivo de raíces de búsqueda: {error}',
 'discovery.registry.regular': 'el archivo de raíces de búsqueda está redirigido o no es un archivo '
                               'regular',
 'discovery.registry.schema': 'las raíces de búsqueda declaran schema_version {actual}, se esperaba '
                              '{expected}',
 'discovery.root.directory': 'la raíz de búsqueda está redirigida o no es un directorio: {declared}',
 'discovery.root.inspect': 'no se puede inspeccionar la raíz de búsqueda {declared}: {error}',
 'discovery.root.scan': 'no se puede recorrer la raíz de búsqueda {declared}: {error}',
 'discovery.roots.bound': '{field} supera su límite de {maximum} raíces',
 'discovery.roots.list': '{field} debe ser una lista'}
