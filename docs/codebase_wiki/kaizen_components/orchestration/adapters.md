# `kaizen_components/orchestration/adapters`

[Up: `kaizen_components/orchestration`](../orchestration.md) · [Codebase wiki](../../CODEBASE_WIKI.md)

Explicit engine-adapter registry and the frozen turn contract.

## Folders

- [`kaizen_components/orchestration/adapters/claude_cli_runtime`](adapters/claude_cli_runtime.md): Static ClaudeCliAdapter mixins.
- [`kaizen_components/orchestration/adapters/codex_runtime`](adapters/codex_runtime.md): Static mixins for CodexAdapter.
- [`kaizen_components/orchestration/adapters/local_llm_runtime`](adapters/local_llm_runtime.md): Static LocalLLMAdapter mixins.

## Files

- `__init__.py`: Explicit engine-adapter registry and the frozen turn contract.
- `claude_adapter_errors.py`: Fail-closed denial contract for the Claude CLI adapter and its composed helpers.
- `claude_cli.py`: Public ClaudeCliAdapter facade with ordinary static mixins.
- `claude_cli_shared.py`: The members the ClaudeCliAdapter parts share, declared once so a type checker can follow them from part to part.
- `claude_cli_support.py`: Owned Claude CLI stream-json adapter.
- `codex.py`: Public CodexAdapter facade backed by static implementation mixins.
- `codex_lease_support.py`: Codex response and cross-process lease support.
- `codex_protocol_support.py`: Codex ``app-server`` adapter.
- `codex_rpc_support.py`: Bounded JSON-RPC transport support for Codex app-server.
- `codex_schema_probe.py`: Bounded installed-schema probes for the Codex adapter.
- `codex_shared.py`: The members the CodexAdapter parts share, declared once so a type checker can follow them from part to part.
- `codex_support.py`: Compatibility namespace for bounded Codex adapter support modules.
- `local_llm.py`: Public LocalLLMAdapter facade with ordinary static mixins.
- `local_llm_final_delta.py`: Decode the final text a local model streams, suppressing the tool protocol around it.
- `local_llm_shared.py`: The members the LocalLLMAdapter parts share, declared once so a type checker can follow them from part to part.
- `local_llm_support.py`: Local-LLM adapter.
- `local_model_io.py`: DB-first model-I/O binding for the in-process local-LLM adapter.

## Calls into other folders, as caller and callee pairs

- [`kaizen_components`](../../kaizen_components.md): 76
- [`kaizen_components/orchestration`](../orchestration.md): 36
- [`kaizen_components/backends`](../backends.md): 2

## Calls from other folders, as caller and callee pairs

- [`kaizen_components/orchestration/supervision`](supervision.md): 10
- [`kaizen_components/orchestration/tool_gateway_operations`](tool_gateway_operations.md): 3
- [`tests/records`](../../tests/records.md): 3
- [`kaizen_components/orchestration/session_turn_execution`](session_turn_execution.md): 2
- [`tests`](../../tests.md): 1
