# kaizen-language-pack {"kind":"language_pack","language":"spanish","schema_version":1,"role":"messages"}
"""Spanish help, diagnostic and recovery sentences for kaizen_components/backends."""

PACK = {
'core.manage.backend_messages.transformers.extra': 'instale el complemento opcional: pip install -r '
                                                    'requirements-pytorch.txt (consulte setup/PYTORCH.md)',
 'core.manage.backend_messages.transformers.input': 'la salida del tokenizador omitió input_ids',
 'core.manage.backend_messages.transformers.model': 'revise el nombre del modelo y la memoria VRAM '
                                                    'disponible; el primer uso descarga los pesos '
                                                    '(configure DEVMODELS1; consulte setup/PYTORCH.md)',
'core.manage.provider.endpoint_absolute': 'configura un único punto de conexión absoluto http:// o '
                                           'https://',
 'core.manage.provider.endpoint_secure': 'usa https:// para puntos de conexión que no sean de bucle local, '
                                         'mantén el proveedor en 127.0.0.1 o establece '
                                         'KAIZEN_ALLOW_INSECURE_HTTP=1 para una red privada de confianza',
 'core.manage.provider.pii_dependency': 'instala el componente opcional: pip install -r '
                                        'requirements-pytorch.txt (consulta setup/PYTORCH.md)',
 'core.manage.provider.pii_model': 'verifica el nombre del modelo; el primer uso descarga los pesos '
                                   '(establece DEVMODELS1; consulta setup/PYTORCH.md)'
}
