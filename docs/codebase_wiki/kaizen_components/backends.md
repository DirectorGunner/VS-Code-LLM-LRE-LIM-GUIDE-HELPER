# `kaizen_components/backends`

[Up: `kaizen_components`](../kaizen_components.md) · [Codebase wiki](../CODEBASE_WIKI.md)

Pluggable model-backend layer (embeddings + advisory text).

## Folders

- [`kaizen_components/backends/languages`](backends/languages.md): Language text owned by kaizen_components/backends.
- [`kaizen_components/backends/openai_compatibility`](backends/openai_compatibility.md): Static OpenAI-compatible client mixins.

## Files

- `__init__.py`: Pluggable model-backend layer (embeddings + advisory text).
- `cross_encoder_backend.py`: In-process sentence-transformers CrossEncoder reranker (opt-in, no server).
- `gliner_pii_backend.py`: In-process GLiNER2 PII scanner (opt-in, no server).
- `http_retry.py`: Bounded retry for backend HTTP calls (Ollama, OpenAI-compatible, ComfyUI).
- `ollama.py`: Ollama-backed embedding + advisory-text backends (local default, OpenAI-compatible).
- `openai_compat.py`: Stdlib OpenAI-compatible HTTP client with embeddings and chat support.
- `openai_compat_shared.py`: The members the OpenAICompatClient parts share, declared once so a type checker can follow them from part to part.
- `openai_compat_support.py`: Shared transport declarations for the stdlib OpenAI-compatible client.
- `sentence_transformers_backend.py`: In-process sentence-transformers embedding backend (opt-in, no server).
- `transformers_backend.py`: In-process transformers text backend (opt-in, no server).

## Command areas whose handler reaches this folder

- [`kaizen.py improve lab`](../../CLI/IMPROVE/lab/CLI_IMPROVE_lab.md)
- [`kaizen.py manage model`](../../CLI/MANAGE/model/CLI_MANAGE_model.md)
- [`kaizen.py manage workflow`](../../CLI/MANAGE/workflow/CLI_MANAGE_workflow.md)
- [`kaizen.py verify audit`](../../CLI/VERIFY/audit/CLI_VERIFY_audit.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../kaizen_components.md): 54

## Calls from other folders, as caller and callee pairs

- [`tests/records`](../tests/records.md): 13
- [`kaizen_components`](../kaizen_components.md): 9
- [`kaizen_components/comfyui_workflows`](comfyui_workflows.md): 2
- [`kaizen_components/orchestration/adapters`](orchestration/adapters.md): 2
- [`kaizen_components/verify`](verify.md): 2
- [`kaizen_components/improve`](improve.md): 1
- [`kaizen_components/orchestration/supervision`](orchestration/supervision.md): 1
