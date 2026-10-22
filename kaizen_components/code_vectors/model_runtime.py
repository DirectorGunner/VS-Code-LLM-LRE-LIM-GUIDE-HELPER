"""Shared precision, context, and placement guards for local code-vector model runtimes."""

from __future__ import annotations

from kaizen_components import message_display as display
from ..denial_display import attach_denial
from ..language_text import word

import re
from pathlib import Path
from typing import Any

from ..configuration_settings import integer, text
from ..denials import KaizenDenied
from ..model_roots import resolve_model_asset


MODEL_CONTEXT_LIMIT = 32_768
DEFAULT_RERANKER_BATCH_SIZE = 16
RERANKER_BATCH_TOKEN_BUDGET = MODEL_CONTEXT_LIMIT
ATTENTION_IMPLEMENTATION = "cudnn_sdpa_gqa_v1"
MODEL_REVISION_PATTERN = r"(?:[0-9a-f]{40}|[0-9a-f]{64})"
# The lane names configuration.toml uses to key one model's settings.
MODEL_LANES = ("embedding", "reranker")


def embedding_dimensions() -> int:
    """The vector width the selected embedding model emits, as configuration.toml declares it.

    Resolved per call rather than bound at import: the configuration reader caches by file state,
    so an edited declaration reaches the next call without a restart, and no second copy of the
    value exists to disagree with the file.
    """

    return integer("code_vectors.vector_dimensions", leaf="manage vector")


def model_directory(lane: str) -> str:
    """The root-relative directory holding one lane's selected model, in portable form."""

    return text(f"code_vectors.{lane}_model", leaf="manage vector").replace("\\", "/").strip("/")


def model_root(lane: str) -> Path:
    """The absolute directory whose ``snapshots`` hold one lane's selected model.

    The directory is named relative to a model root, so which declared root holds it decides where
    it is. A lane's model can therefore sit on a different drive from the other lane's.
    """

    return resolve_model_asset(model_directory(lane)).path


def _joined_reasons(reasons: list[display.Message]) -> display.Message:
    message = reasons[0]
    for reason in reasons[1:]:
        message = display.text('runtime.manage.vector_runtime.native.join', left=display.capture(message), right=display.capture(reason))
    return message


def model_revision(lane: str) -> str:
    """The immutable snapshot revision configuration.toml pins for one lane's model."""

    revision = text(f"code_vectors.{lane}_revision", leaf="manage vector").strip()
    if not re.fullmatch(MODEL_REVISION_PATTERN, revision):
        raise KaizenDenied(
            "DENIED_CODE_VECTOR_MODEL_REVISION",
            {
                "lane": lane,
                "selected": revision,
                "required_action": (
                    display.render(display.text('runtime.manage.vector_runtime.model.revision', lane=display.capture(lane)))
                ),
            },
            exit_code=2,
        )
    return revision


def model_id(lane: str) -> str:
    """The publisher/name identity carried by one lane's selected model directory.

    A Hugging Face cache names a repository ``models--<publisher>--<name>``, so the selected
    directory already states the identity and no second declaration can disagree with it. A
    directory outside that convention is reported under its own name rather than refused, because
    the snapshot layout beneath it, not the naming, is what the runtime requires.
    """

    name = model_directory(lane).rsplit("/", 1)[-1]
    if name.startswith("models--"):
        return name[len("models--"):].replace("--", "/")
    return name


def model_slug(lane: str) -> str:
    """One lane's model name alone, lowercased, for use inside a stored profile identifier."""

    return model_id(lane).rsplit("/", 1)[-1].lower()


def _repeat_key_value_heads(hidden_states: Any, query_head_count: int) -> Any:
    """Expand grouped key/value heads for cuDNN SDPA without changing their values."""

    batch, key_value_head_count, length, head_dimensions = hidden_states.shape
    if query_head_count % key_value_head_count:
        raise display.exception(ValueError, 'runtime.manage.vector_runtime.attention.heads')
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


def _cudnn_attention_forward(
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
        raise display.exception(ValueError, 'runtime.manage.vector_runtime.attention.weights', implementation=display.capture(ATTENTION_IMPLEMENTATION))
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


def register_cudnn_attention_backend(torch: Any) -> str:
    """Register the cuDNN mask/attention pair required for bounded-memory 32K inference."""

    try:
        from torch.nn.attention import SDPBackend
        from transformers.masking_utils import ALL_MASK_ATTENTION_FUNCTIONS, sdpa_mask
        from transformers.modeling_utils import ALL_ATTENTION_FUNCTIONS
    except (ImportError, AttributeError) as error:
        raise display.exception(RuntimeError, 'runtime.manage.vector_runtime.attention.build') from error
    if (
        not torch.cuda.is_available()
        or not torch.backends.cudnn.is_available()
        or not torch.backends.cuda.cudnn_sdp_enabled()
        or not hasattr(SDPBackend, "CUDNN_ATTENTION")
    ):
        raise display.exception(RuntimeError, 'runtime.manage.vector_runtime.attention.cuda')
    ALL_ATTENTION_FUNCTIONS.register(ATTENTION_IMPLEMENTATION, _cudnn_attention_forward)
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
        message = display.text('runtime.manage.vector_runtime.checkpoint.quantized')
        raise attach_denial(KaizenDenied(
            denial_code,
            {
                "model": model,
                "reason": message.canonical,
                "required_action": word('runtime.manage.vector_runtime.checkpoint.restore'),
            },
            exit_code=2,
        ), reason=message)
    dtype = getattr(config, "dtype", None)
    if dtype is None:
        dtype = getattr(config, "torch_dtype", None)
    if dtype not in {torch.float16, torch.bfloat16, torch.float32}:
        message = display.text('runtime.manage.vector_runtime.checkpoint.dtype', dtype=display.capture(dtype))
        raise attach_denial(KaizenDenied(
            denial_code,
            {
                "model": model,
                "reason": message.canonical,
                "required_action": word('runtime.manage.vector_runtime.checkpoint.restore_dtype'),
            },
            exit_code=2,
        ), reason=message)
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
    reasons: list[display.Message] = []
    if bool(getattr(model_runtime, "is_quantized", False)) or getattr(
        model_runtime, "hf_quantizer", None
    ) is not None:
        reasons.append(display.text('runtime.manage.vector_runtime.native.quantized'))
    if config is None or bool(getattr(config, "use_cache", True)):
        reasons.append(display.text('runtime.manage.vector_runtime.native.cache'))
    if expected_attention is not None and getattr(
        config, "_attn_implementation", None
    ) != expected_attention:
        reasons.append(display.text('runtime.manage.vector_runtime.native.attention'))
    floating = [
        parameter
        for parameter in model_runtime.parameters()
        if bool(getattr(parameter, "is_floating_point", lambda: False)())
    ]
    if not floating:
        reasons.append(display.text('runtime.manage.vector_runtime.native.no_parameters'))
    elif any(parameter.dtype != expected_dtype for parameter in floating):
        reasons.append(display.text('runtime.manage.vector_runtime.native.dtype'))
    if floating and any(getattr(parameter.device, "type", None) != "cuda" for parameter in floating):
        reasons.append(display.text('runtime.manage.vector_runtime.native.offload'))
    if reasons:
        message = _joined_reasons(reasons)
        raise attach_denial(KaizenDenied(
            denial_code,
            {
                "model": model,
                "reason": message.canonical,
                "required_action": word('runtime.manage.vector_runtime.native.restore'),
            },
            exit_code=2,
        ), reason=message)


def reranker_batches(
    token_lengths: list[int],
    *,
    maximum_batch_size: int = DEFAULT_RERANKER_BATCH_SIZE,
    padded_token_budget: int = RERANKER_BATCH_TOKEN_BUDGET,
    context_limit: int = MODEL_CONTEXT_LIMIT,
) -> list[list[int]]:
    """Group candidate indexes by descending length under a padded-token compute budget."""

    if maximum_batch_size < 1 or padded_token_budget < 1 or context_limit < 1:
        raise display.exception(ValueError, 'runtime.manage.vector_runtime.batch.positive')
    oversized = next(
        (index for index, length in enumerate(token_lengths) if length > context_limit),
        None,
    )
    if oversized is not None:
        raise KaizenDenied(
            "DENIED_CODE_VECTOR_RERANKER_PAIR_LIMIT",
            {
                "candidate_index": oversized,
                "token_count": token_lengths[oversized],
                "limit": context_limit,
                "required_action": word('runtime.manage.vector_runtime.batch.context'),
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
