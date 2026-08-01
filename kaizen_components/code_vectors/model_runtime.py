"""Shared precision, context, and placement guards for local Q12 model runtimes."""

from __future__ import annotations

from typing import Any

from ..denials import KaizenDenied


MODEL_CONTEXT_LIMIT = 32_768
EMBEDDING_DIMENSIONS = 4_096
DEFAULT_RERANKER_BATCH_SIZE = 16
RERANKER_BATCH_TOKEN_BUDGET = MODEL_CONTEXT_LIMIT
ATTENTION_IMPLEMENTATION = "q12_cudnn_sdpa_gqa_v1"


def _repeat_key_value_heads(hidden_states: Any, query_head_count: int) -> Any:
    """Expand grouped key/value heads for cuDNN SDPA without changing their values."""

    batch, key_value_head_count, length, head_dimensions = hidden_states.shape
    if query_head_count % key_value_head_count:
        raise ValueError("query heads must be divisible by key/value heads")
    repetitions = query_head_count // key_value_head_count
    if repetitions == 1:
        return hidden_states
    expanded = hidden_states[:, :, None, :, :].expand(
        batch,
        key_value_head_count,
        repetitions,
        length,
        head_dimensions,
    )
    return expanded.reshape(batch, query_head_count, length, head_dimensions)


def _q12_cudnn_attention_forward(
    module: Any,
    query: Any,
    key: Any,
    value: Any,
    attention_mask: Any,
    dropout: float = 0.0,
    scaling: float | None = None,
    is_causal: bool | None = None,
    **kwargs: Any,
) -> tuple[Any, None]:
    """Run exact SDPA semantics through cuDNN after explicit Qwen GQA head expansion."""

    if kwargs.get("output_attentions", False):
        raise ValueError(f"{ATTENTION_IMPLEMENTATION} does not return attention weights")
    key = _repeat_key_value_heads(key, query.shape[1])
    value = _repeat_key_value_heads(value, query.shape[1])
    is_causal = is_causal if is_causal is not None else getattr(module, "is_causal", True)
    is_causal = bool(query.shape[2] > 1 and attention_mask is None and is_causal)

    import torch
    from torch.nn.attention import SDPBackend, sdpa_kernel

    with sdpa_kernel(SDPBackend.CUDNN_ATTENTION):
        output = torch.nn.functional.scaled_dot_product_attention(
            query,
            key,
            value,
            attn_mask=attention_mask,
            dropout_p=dropout,
            scale=scaling,
            is_causal=is_causal,
        )
    return output.transpose(1, 2).contiguous(), None


def register_q12_attention_backend(torch: Any) -> str:
    """Register the cuDNN mask/attention pair required for bounded-memory 32K inference."""

    try:
        from torch.nn.attention import SDPBackend
        from transformers.masking_utils import ALL_MASK_ATTENTION_FUNCTIONS, sdpa_mask
        from transformers.modeling_utils import ALL_ATTENTION_FUNCTIONS
    except (ImportError, AttributeError) as error:
        raise RuntimeError("the installed PyTorch/Transformers build lacks cuDNN SDPA") from error
    if (
        not torch.cuda.is_available()
        or not torch.backends.cudnn.is_available()
        or not torch.backends.cuda.cudnn_sdp_enabled()
        or not hasattr(SDPBackend, "CUDNN_ATTENTION")
    ):
        raise RuntimeError("cuDNN SDPA is unavailable on the selected CUDA installation")
    ALL_ATTENTION_FUNCTIONS.register(ATTENTION_IMPLEMENTATION, _q12_cudnn_attention_forward)
    ALL_MASK_ATTENTION_FUNCTIONS.register(ATTENTION_IMPLEMENTATION, sdpa_mask)
    return ATTENTION_IMPLEMENTATION


def checkpoint_native_config(
    config: Any,
    torch: Any,
    *,
    denial_code: str,
    model: str,
) -> Any:
    """Return the checkpoint dtype after rejecting quantization and disabling inference cache."""

    quantization = getattr(config, "quantization_config", None)
    if quantization is not None:
        raise KaizenDenied(
            denial_code,
            {
                "model": model,
                "reason": "the selected checkpoint declares quantization",
                "required_action": "restore the exact unquantized model snapshot",
            },
            exit_code=2,
        )
    dtype = getattr(config, "dtype", None)
    if dtype is None:
        dtype = getattr(config, "torch_dtype", None)
    if dtype not in {torch.float16, torch.bfloat16, torch.float32}:
        raise KaizenDenied(
            denial_code,
            {
                "model": model,
                "reason": f"unsupported or missing checkpoint dtype: {dtype}",
                "required_action": "restore a checkpoint with an explicit native floating-point dtype",
            },
            exit_code=2,
        )
    config.use_cache = False
    return dtype


def validate_native_cuda_model(
    model_runtime: Any,
    *,
    expected_dtype: Any,
    expected_attention: str | None = None,
    denial_code: str,
    model: str,
) -> None:
    """Reject quantized, offloaded, cache-enabled, or silently recast model parameters."""

    config = getattr(model_runtime, "config", None)
    reasons: list[str] = []
    if bool(getattr(model_runtime, "is_quantized", False)) or getattr(
        model_runtime, "hf_quantizer", None
    ) is not None:
        reasons.append("quantized runtime")
    if config is None or bool(getattr(config, "use_cache", True)):
        reasons.append("inference cache enabled")
    if expected_attention is not None and getattr(
        config, "_attn_implementation", None
    ) != expected_attention:
        reasons.append("attention implementation differs from the selected profile")
    floating = [
        parameter
        for parameter in model_runtime.parameters()
        if bool(getattr(parameter, "is_floating_point", lambda: False)())
    ]
    if not floating:
        reasons.append("no floating-point parameters")
    elif any(parameter.dtype != expected_dtype for parameter in floating):
        reasons.append("parameter dtype differs from checkpoint dtype")
    if floating and any(getattr(parameter.device, "type", None) != "cuda" for parameter in floating):
        reasons.append("CPU, disk, or meta-device offload detected")
    if reasons:
        raise KaizenDenied(
            denial_code,
            {
                "model": model,
                "reason": "; ".join(reasons),
                "required_action": "restore the exact unquantized checkpoint and selected CUDA installation profile",
            },
            exit_code=2,
        )


def reranker_batches(
    token_lengths: list[int],
    *,
    maximum_batch_size: int = DEFAULT_RERANKER_BATCH_SIZE,
    padded_token_budget: int = RERANKER_BATCH_TOKEN_BUDGET,
    context_limit: int = MODEL_CONTEXT_LIMIT,
) -> list[list[int]]:
    """Group candidate indexes by descending length under a padded-token compute budget."""

    if maximum_batch_size < 1 or padded_token_budget < 1 or context_limit < 1:
        raise ValueError("reranker batch controls must be positive")
    oversized = next(
        (index for index, length in enumerate(token_lengths) if length > context_limit),
        None,
    )
    if oversized is not None:
        raise KaizenDenied(
            "DENIED_Q12_RERANKER_PAIR_LIMIT",
            {
                "candidate_index": oversized,
                "token_count": token_lengths[oversized],
                "limit": context_limit,
                "required_action": "shorten the query or refactor the oversized target line",
            },
            exit_code=2,
        )
    ordered = sorted(range(len(token_lengths)), key=lambda index: (-token_lengths[index], index))
    batches: list[list[int]] = []
    current: list[int] = []
    current_max = 0
    for index in ordered:
        length = token_lengths[index]
        next_max = max(current_max, length)
        exceeds = (
            len(current) >= maximum_batch_size
            or bool(current and next_max * (len(current) + 1) > padded_token_budget)
        )
        if exceeds:
            batches.append(current)
            current = []
            current_max = 0
        current.append(index)
        current_max = max(current_max, length)
    if current:
        batches.append(current)
    return batches
