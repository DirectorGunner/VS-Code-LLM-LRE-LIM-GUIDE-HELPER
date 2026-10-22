# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English required actions owned by kaizen_components/backends."""

PACK = {
    'runtime.backends.required_action.batch_size_positive_integer': 'batch_size must be a positive integer',
    'runtime.backends.required_action.check_model_name_first': 'check the model name; first use downloads it '
                                                               'from HuggingFace (set DEVMODELS1, see '
                                                               'setup/PYTORCH.md)',
    'runtime.backends.required_action.check_model_name_sentence': 'check the model name and that '
                                                                  'sentence-transformers supports '
                                                                  'ModernBERT; first use downloads weights '
                                                                  '(set DEVMODELS1, see setup/PYTORCH.md)',
    'runtime.backends.required_action.check_ollama_endpoint_model': 'check the Ollama endpoint and model',
    'runtime.backends.required_action.configure_exact_local_platform': 'configure one exact local platform '
                                                                       'endpoint',
    'runtime.backends.required_action.configure_http_endpoint_ending': 'configure an http(s) endpoint ending '
                                                                       'in /v1 without userinfo, query, or '
                                                                       'fragment',
    'runtime.backends.required_action.configure_valid_endpoint_port': 'configure a valid endpoint port',
    'runtime.backends.required_action.embedding_backend_returned_mismatched': 'embedding backend returned a '
                                                                              'mismatched vector count',
    'runtime.backends.required_action.endpoint_answered_but_openai': 'the endpoint answered but not with the '
                                                                     'OpenAI-compatible model list; check '
                                                                     'the URL',
    'runtime.backends.required_action.install_opt_extra_pip': 'install the opt-in extra: pip install -r '
                                                              'requirements-pytorch.txt (see setup/PYTORCH.md)',
    'runtime.backends.required_action.max_tokens_positive_integer': 'max_tokens must be a positive integer',
    'runtime.backends.required_action.reconcile_select_exact_physical': 'reconcile and select one exact '
                                                                        'physical local model snapshot',
    'runtime.backends.required_action.reduce_batch_check_configured': 'reduce the batch or check the '
                                                                      'configured device and model',
    'runtime.backends.required_action.restore_daemon_owned_local': 'restore the daemon-owned local endpoint '
                                                                   'configuration',
    'runtime.backends.required_action.restore_exact_persisted_local': 'restore the exact persisted local '
                                                                      'snapshot and check the VRAM budget',
    'runtime.backends.required_action.restore_relink_exact_physical': 'restore or relink the exact physical '
                                                                      'local model snapshot',
    'runtime.backends.required_action.select_exact_non_empty': 'select one exact non-empty model id',
    'runtime.backends.required_action.start_ollama_setup_run': 'start Ollama (see setup/OLLAMA.md) and run '
                                                               '`ollama pull {model}`',
}
