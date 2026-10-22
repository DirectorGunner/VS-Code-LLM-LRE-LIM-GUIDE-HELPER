# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish skill core for kaizen_components/skill_management."""

PACK = {'core.manage.skills.core.confirm_required': 'para aplicar, indica {field} {hash} del plan actual en el '
                                             'contenido de {flag}',
 'core.manage.skills.core.confirmation': 'la confirmación del plan no coincide: el plan actual es '
                                         '{expected}; revísalo y vuelve a confirmarlo',
 'core.manage.skills.core.escape': 'la ruta sale de la raíz administrada {root}: {path}',
 'core.manage.skills.core.no_hosts': 'se requiere al menos un host de habilidades',
 'core.manage.skills.core.plan_errors': 'el plan no se puede aplicar: {errors}',
 'core.manage.skills.core.unknown_hosts': 'hosts de habilidades desconocidos: {hosts}',
 'core.manage.skills.index.apply': 'falló la aplicación del índice de autoría: {error}{suffix}',
 'core.manage.skills.index.escape': 'la ruta prevista del índice sale de la raíz del almacén: {path}',
 'core.manage.skills.index.input': 'la entrada del índice de autoría cambió después de planificar: {path}',
 'core.manage.skills.index.package': 'el destino del paquete del índice de autoría cambió después de '
                                     'planificar: {path}',
 'core.manage.skills.index.parent': 'el directorio padre del INDEX.md administrado cambió después de '
                                    'planificar: {path}',
 'core.manage.skills.index.rollback': '{path}: {error}',
 'core.manage.skills.index.root': 'el INDEX.md previsto tiene una raíz administrada desconocida: {root}',
 'core.manage.skills.index.target': 'el INDEX.md previsto no es el destino de la raíz administrada: {path}',
 'core.manage.skills.index.target_file': 'el INDEX.md generado debe ser un archivo regular: {path}',
 'core.manage.skills.index.target_link': 'el INDEX.md generado no debe ser un enlace: {path}',
 'core.manage.skills.index.verification': 'falló la verificación del índice de autoría: {path}',
 'core.manage.skills.links.appeared': 'el destino del enlace apareció después de planificar: {path}',
 'core.manage.skills.links.apply': 'falló la aplicación de enlaces: {error}{suffix}',
 'core.manage.skills.links.create': 'no se pudo crear la unión de directorios {path}: {detail}',
 'core.manage.skills.links.metacharacters': 'las rutas de la unión de directorios de Windows contienen '
                                            'metacaracteres de cmd.exe',
 'core.manage.skills.links.remove': 'se rechaza eliminar una ruta que cambió o no es un enlace: {path}',
 'core.manage.skills.links.rollback_remove': 'eliminar {path}: {error}',
 'core.manage.skills.links.rollback_restore': 'restaurar {path}: {error}',
 'core.manage.skills.links.target': 'el destino del enlace no es un directorio: {target}',
 'core.manage.skills.links.verify': 'el enlace creado no se resolvió al destino esperado: {path}',
 'core.manage.skills.rollback.join': '{left}; {right}',
 'core.manage.skills.rollback.suffix': '; fallas al revertir: {errors}'}
