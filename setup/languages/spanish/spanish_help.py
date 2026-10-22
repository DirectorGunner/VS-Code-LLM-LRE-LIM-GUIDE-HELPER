# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish help, validation and result messages for setup."""

PACK = {'runtime.manage.setup.alias_collision': 'las opciones de instalación {first} y {second} tienen alias en '
                                         'conflicto; asígnales nombres distintos en el paquete de idioma '
                                         'antes de ejecutar la instalación',
 'runtime.manage.setup.alias_invalid': 'nombre de opción de instalación inválido: {flag}; corrige su '
                                       'declaración en el paquete de idioma antes de ejecutar la '
                                       'instalación',
 'runtime.manage.setup.arguments': 'argumentos posicionales',
 'runtime.manage.setup.cleared': '  se eliminó {name}',
 'runtime.manage.setup.current': 'declaración actual:',
 'runtime.manage.setup.current_invalid': 'la declaración actual no se puede utilizar:',
 'runtime.manage.setup.declaration': 'declaración:',
 'runtime.manage.setup.fixture_description': 'Prepara el archivo centinela externo reutilizable y el '
                                             'enlace de directorio de esta copia de trabajo.',
 'runtime.manage.setup.help': 'muestra esta ayuda y sale',
 'runtime.manage.setup.language_duplicate': 'indica el selector de idioma una sola vez; elimina la opción '
                                            '{flag} repetida',
 'runtime.manage.setup.language_invalid': 'no se puede seleccionar el paquete de idioma {value}; utiliza '
                                          '{flag} con un nombre instalado válido, como english o spanish',
 'runtime.manage.setup.language_missing': '{flag} requiere el nombre de un paquete de idioma instalado, '
                                          'como english o spanish',
 'runtime.manage.setup.options': 'opciones',
 'runtime.manage.setup.posix_instructions': '\n'
                                            'esta plataforma no tiene un almacén de variables de entorno '
                                            'del usuario; agrega lo siguiente al perfil de tu shell:',
 'runtime.manage.setup.refused': 'solicitud rechazada: {code}',
 'runtime.manage.setup.restart': '\n'
                                 'esto se conserva para las terminales nuevas; debes reiniciar las que ya '
                                 'estén abiertas.',
 'runtime.manage.setup.roots_description': 'Declara dónde se encuentran los archivos de modelos locales '
                                           'mediante las variables DEVMODELS<n> en orden ascendente.\n'
                                           '\n'
                                           'Kaizen encuentra un modelo buscando en las raíces declaradas '
                                           'en orden numérico ascendente. Las declaraciones son variables '
                                           'de entorno comunes, en lugar de opciones de '
                                           'configuration.toml, porque una ruta que debe cambiar cuando un '
                                           'disco se llena pertenece a la máquina y no a un archivo que se '
                                           'distribuye con el repositorio.\n'
                                           '\n'
                                           'Si no se indican directorios, se informa la declaración actual '
                                           'y no se escribe nada. Si se indican directorios, la asignación '
                                           'se comprueba con la misma enumeración que utiliza Kaizen y '
                                           'solo se guarda cuando se proporciona ``{apply}``.\n'
                                           '\n'
                                           'Solo escribe variables del usuario, y únicamente con '
                                           '``{apply}``. Nunca modifica el entorno del sistema ni PATH.\n',
 'runtime.manage.setup.set': '  se estableció {name} = {value}',
 'runtime.manage.setup.unwritten': '\n'
                                   'no se escribió nada. Usa {apply} para guardar estas variables en el '
                                   'entorno del usuario.',
 'runtime.manage.setup.usage': 'uso:',
 'runtime.manage.setup.usage_error': '{command}: argumentos inválidos: {detail}; ejecuta {help} para '
                                     'consultar las opciones y los valores admitidos.',
 'runtime.manage.setup.writing': '\nguardando en el entorno del usuario:'}
