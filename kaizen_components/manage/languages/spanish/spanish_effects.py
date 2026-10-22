# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish catalogue text for manage: effects."""

from __future__ import annotations

PACK: dict[str, str] = {'effect.reference': 'Comprueba la referencia sin escribir o regenera únicamente su archivo; sin acción muestra la ayuda',
 'effect.graph.select': 'carga el grafo registrado de la copia de trabajo seleccionada o lo construye, registra y genera cuando no existe, y reescribe la página de selección bajo graph/knowledge en la raíz de datos del proyecto; no se reconstruye un grafo registrado, y una página faltante o que no coincide se genera nuevamente desde el almacén verificado y se registra',
 'effect.graph.rebuild': 'deriva el grafo de archivos actuales de la carpeta seleccionada, actualiza el historial de Git disponible o conserva el historial almacenado cuando no está disponible, y publica el almacén verificado, el registro, la página y el selector; un paso activo fallido restaura los artefactos anteriores o identifica las copias de recuperación restantes',
 'effect.graph.reconcile': 'vuelve a extraer los archivos actuales; vuelve a extraer los commits conservados y los recién disponibles cuando Git está disponible; en caso contrario conserva el historial almacenado; reemplaza el almacén, el registro y la página de la carpeta seleccionada mediante la ruta de publicación verificada',
 'effect.graph.wiki': 'comprueba la wiki del código contra el grafo registrado de la copia de trabajo seleccionada sin escribir, o regenera sus páginas bajo docs/codebase_wiki/ en la raíz de datos del proyecto y elimina cualquier otro archivo allí; sin acción muestra la ayuda',
 'effect.rules.hash': 'Comprueba hashes exactos; --aplicar ejecuta una selección aprobada o reanuda o restaura una publicación',
 'effect.rules.create': 'Guarda un borrador de elemento; --aplicar publica selecciones existentes y aprobadas de elementos y documentos',
 'effect.rules.edit': 'Guarda revisiones de elementos o ubicaciones; --aplicar publica selecciones existentes y aprobadas',
 'effect.rules.sync': 'Conserva los originales proporcionados y crea borradores individuales de elementos; --aplicar publica selecciones aprobadas',
 'effect.gui.monitor': 'abre la ventana del monitor; no escribe ningún registro',
 'effect.gui.explorer': 'abre la ventana del explorador de bases de datos sobre la base de datos de control; no escribe ningún registro',
 'effect.model.register': 'con cualquier campo de punto de conexión, agrega una fila de punto de conexión remoto al registro correspondiente; de lo contrario comprueba, vuelve a vincular o elimina un modelo local de la instantánea persistida de destinos de proveedor del espacio de trabajo',
 'effect.model.probe': 'con `--id`, sondea ese punto de conexión; de lo contrario carga cada backend local configurado, incluidos los pesos, e informa su sondeo; luego sondea cada punto de conexión habilitado; la fila de cada punto de conexión sondeado guarda su estado de salud, la hora del sondeo, los ids de modelos que enumera en <base_url>/models, null cuando no responde al listado y si el modelo registrado figura entre ellos; su respuesta '
                       'contiene los mismos datos',
 'effect.model.purge': 'elimina la fila del punto de conexión seleccionado del registro de puntos de conexión; no escribe nada más',
 'effect.skill.reconcile': 'la acción plan calcula el plan de instantánea del contexto de habilidades a partir del almacén de habilidades y no escribe nada; la acción apply, con el hash del plan confirmado, escribe una nueva instantánea vigente y sus eventos de cambio en la base de datos de control, conserva la instantánea anterior como no vigente y no escribe nada cuando la instantánea vigente ya coincide',
 'effect.vector.rebuild': 'genera representaciones vectoriales de los archivos completos y fragmentos de fuentes admisibles en el contenido consultable de los fragmentos del almacén; los límites opcionales de selección de archivos acotan una pasada, mientras los lotes siguen limitados por recursos; la cobertura parcial puede reanudarse y no puede autorizar la activación; la cobertura completa del candidato requiere activación confirmada por el '
                          'propietario',
 'effect.engine.reprose': 'crea, renombra, elimina, enumera, busca, incorpora controladores, apaga o detiene campañas de Reprose; las escrituras permanecen dentro de las carpetas de la campaña indicada generation/reprose/campaigns/<campaign ID>/ y work/<campaign ID>/, el registro de campañas y el archivo de presupuesto de carriles de la máquina',
 'effect.bootstrap.sync': 'planifica la sincronización de docs/BOOTSTRAP.md e informa sus secciones, salidas y confirm_plan; --aplicar con --confirmar_plan, o con --entrada_json que identifique una respuesta del propietario en Alcance, registra la generación y luego actualiza las salidas',
 'effect.provider_session.group': 'previsualiza un grupo de campaña; apply=true registra la pertenencia y reubica toda su evidencia de forma atómica',
 'effect.provider_session.separate': 'previsualiza la reubicación de evidencia de campañas registradas; apply=true y el preview_digest actual la trasladan de forma atómica a tablas exclusivas de campañas',
    'effect.language_map': 'Genera el mapa solamente con la opción de generación; sin ella muestra ayuda.',
}
