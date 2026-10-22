# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English help, diagnostic and recovery sentences for kaizen_components/backends."""

PACK = {
'core.manage.backend_messages.transformers.extra': 'install the opt-in extra: pip install -r '
                                                    'requirements-pytorch.txt (see setup/PYTORCH.md)',
 'core.manage.backend_messages.transformers.input': 'tokenizer output omitted input_ids',
 'core.manage.backend_messages.transformers.model': 'check the model name and VRAM budget; first use '
                                                    'downloads weights (set DEVMODELS1, see '
                                                    'setup/PYTORCH.md)',
'core.manage.provider.endpoint_absolute': 'configure one absolute http:// or https:// endpoint',
 'core.manage.provider.endpoint_secure': 'use https:// for non-loopback endpoints, keep the backend on '
                                         '127.0.0.1, or set KAIZEN_ALLOW_INSECURE_HTTP=1 for a trusted '
                                         'private network',
 'core.manage.provider.pii_dependency': 'install the opt-in extra: pip install -r requirements-pytorch.txt '
                                        '(see setup/PYTORCH.md)',
 'core.manage.provider.pii_model': 'check the model name; first use downloads weights (set DEVMODELS1, '
                                   'see setup/PYTORCH.md)'
}
