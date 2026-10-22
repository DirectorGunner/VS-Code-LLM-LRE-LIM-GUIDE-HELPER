"""Exact local Qwen3 embedding runtime, workspace-confined source resolution and model-root-confined snapshot resolution."""

from __future__ import annotations

from kaizen_components import message_display as display
from ..denial_display import attach_denial
from ..language_text import word, command

import gc
from pathlib import Path
from typing import Any

from .model_runtime import (
    ATTENTION_IMPLEMENTATION,
    MODEL_CONTEXT_LIMIT,
    checkpoint_native_config,
    embedding_dimensions,
    model_directory,
    model_id,
    model_root,
    register_cudnn_attention_backend,
    validate_native_cuda_model,
)
from ..denials import KaizenDenied
from ..paths import shown_error


QUERY_PROMPT = (
    "Instruct: Given a natural-language or source-code query, retrieve source units "
    "with equivalent behavior or intent\nQuery:"
)
FILE_CONTEXT_LIMIT = MODEL_CONTEXT_LIMIT


class QwenEmbeddingRuntime:
    """Exact local unquantized Qwen embedding runtime; CUDA-only and explicitly unloadable."""

    def __init__(self, model_path: Path) -> None:
        from ..quiet import quiet_stderr

        try:
            with quiet_stderr("sentence_transformers", "transformers"):
                import torch
                from sentence_transformers import SentenceTransformer
        except Exception as error:
            raise attach_denial(KaizenDenied(
                "DENIED_CODE_VECTOR_EMBEDDING_RUNTIME_UNAVAILABLE",
                {
                    "reason": shown_error(error),
                    "required_action": word('runtime.manage.vector_runtime.embedding.install'),
                },
                exit_code=2,
            ), reason=getattr(error, '_kaizen_message', None)) from error
        if not torch.cuda.is_available():
            raise KaizenDenied(
                "DENIED_CODE_VECTOR_EMBEDDING_RESOURCE",
                {
                    "required_action": (
                        display.render(display.text('runtime.manage.vector_runtime.embedding.cuda', model=display.capture(model_id('embedding'))))
                    )
                },
                exit_code=2,
            )
        try:
            register_cudnn_attention_backend(torch)
            with quiet_stderr("sentence_transformers", "transformers"):
                self.model = SentenceTransformer(
                    str(model_path),
                    device="cuda",
                    trust_remote_code=False,
                    local_files_only=True,
                    model_kwargs={
                        "dtype": "auto",
                        "attn_implementation": ATTENTION_IMPLEMENTATION,
                    },
                    config_kwargs={"use_cache": False},
                )
            self.model.max_seq_length = FILE_CONTEXT_LIMIT
            native_model = getattr(self.model[0], "auto_model", None)
            if native_model is None:
                raise display.exception(ValueError, 'runtime.manage.vector_runtime.embedding.native_model')
            checkpoint_dtype = checkpoint_native_config(
                native_model.config,
                torch,
                denial_code="DENIED_CODE_VECTOR_EMBEDDING_RESOURCE",
                model=model_id("embedding"),
            )
            validate_native_cuda_model(
                native_model,
                expected_dtype=checkpoint_dtype,
                expected_attention=ATTENTION_IMPLEMENTATION,
                denial_code="DENIED_CODE_VECTOR_EMBEDDING_RESOURCE",
                model=model_id("embedding"),
            )
        except KaizenDenied:
            raise
        except Exception as error:
            raise attach_denial(KaizenDenied(
                "DENIED_CODE_VECTOR_EMBEDDING_RESOURCE",
                {
                    "model": model_id("embedding"),
                    "reason": shown_error(error),
                    "required_action": word('runtime.manage.vector_runtime.embedding.restore_resources'),
                },
                exit_code=2,
            ), reason=getattr(error, '_kaizen_message', None)) from error
        self.torch = torch
        self.tokenizer = self.model.tokenizer
        self.checkpoint_dtype = str(checkpoint_dtype).removeprefix("torch.")

    def token_count(self, text: str) -> int:
        encoded = self.tokenizer(
            text,
            add_special_tokens=True,
            return_attention_mask=False,
            return_token_type_ids=False,
            truncation=False,
        )
        return len(encoded["input_ids"])

    def embed(self, texts: list[str], *, query: bool = False, batch_size: int = 16) -> list[list[float]]:
        if not texts:
            return []
        for index, text in enumerate(texts):
            tokens = self.token_count(f"{QUERY_PROMPT}{text}" if query else text)
            if tokens > FILE_CONTEXT_LIMIT:
                raise KaizenDenied(
                    "DENIED_CODE_VECTOR_INPUT_CONTEXT",
                    {"input_index": index, "token_count": tokens,
                     "context_limit": FILE_CONTEXT_LIMIT,
                     "required_action": word('runtime.manage.vector_runtime.embedding.context')},
                    exit_code=2,
                )
        options: dict[str, Any] = {
            "batch_size": batch_size,
            "show_progress_bar": False,
            "precision": "float32",
            "normalize_embeddings": False,
            "convert_to_numpy": False,
            "convert_to_tensor": True,
        }
        if query:
            options["prompt"] = QUERY_PROMPT
        try:
            model = self.model
            assert model is not None
            values = model.encode(texts, **options).float()
            values = self.torch.nn.functional.normalize(values, p=2, dim=-1)
        except Exception as error:
            raise attach_denial(KaizenDenied(
                "DENIED_CODE_VECTOR_EMBEDDING_RESOURCE",
                {
                    "model": model_id("embedding"),
                    "reason": shown_error(error),
                    "required_action": word('runtime.manage.vector_runtime.embedding.batch'),
                },
                exit_code=2,
            ), reason=getattr(error, '_kaizen_message', None)) from error
        dimensions = embedding_dimensions()
        valid_shape = values.ndim == 2 and values.shape == (len(texts), dimensions)
        finite = bool(self.torch.isfinite(values).all().item()) if valid_shape else False
        norms = self.torch.linalg.vector_norm(values, dim=-1) if valid_shape else None
        normalized = bool(
            norms is not None
            and self.torch.allclose(
                norms,
                self.torch.ones_like(norms),
                atol=1e-5,
                rtol=1e-5,
            )
        )
        if values.dtype != self.torch.float32 or not valid_shape or not finite or not normalized:
            raise KaizenDenied(
                "DENIED_CODE_VECTOR_SHAPE",
                {
                    "expected_dimensions": dimensions,
                    "expected_precision": "float32",
                    "required_action": word('runtime.manage.vector_runtime.embedding.profile'),
                },
                exit_code=2,
            )
        vectors = values.detach().cpu().tolist()
        return vectors

    def close(self) -> None:
        model, self.model = self.model, None
        del model
        gc.collect()
        try:
            self.torch.cuda.empty_cache()
            self.torch.cuda.synchronize()
        except Exception:
            pass


def resolve_embedding_model_path(revision: str, explicit: str | None) -> Path:
    """The snapshot directory for the configured embedding model, or an operator-supplied one.

    Confinement is to the configured model directory rather than to a fixed managed root, so an
    explicit path can only name a snapshot of the model configuration.toml selects.
    """

    root = model_root("embedding")
    candidate = Path(explicit).expanduser() if explicit else root / "snapshots" / revision
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(root.resolve(strict=True))
    except (OSError, ValueError) as error:
        raise KaizenDenied(
            "DENIED_CODE_VECTOR_MODEL_LOCATION",
            {
                "model": model_id("embedding"),
                "revision": revision,
                "required_action": display.render(display.text('runtime.manage.vector_runtime.embedding.snapshot', model=display.capture(model_directory('embedding')))),
            },
            exit_code=2,
        ) from error
    if not resolved.is_dir():
        raise KaizenDenied(
            "DENIED_CODE_VECTOR_MODEL_LOCATION",
            {"required_action": word('runtime.manage.vector_runtime.embedding.directory')},
            exit_code=2,
        )
    if resolved.name != revision:
        raise KaizenDenied(
            "DENIED_CODE_VECTOR_MODEL_LOCATION",
            {"required_action": word('runtime.manage.vector_runtime.embedding.revision_directory')},
            exit_code=2,
        )
    return resolved


def source_path(workspace: Path, relative: str) -> Path:
    try:
        path = (workspace / Path(*relative.split("/"))).resolve(strict=True)
        path.relative_to(workspace.resolve(strict=True))
    except (OSError, ValueError) as error:
        raise KaizenDenied(
            "DENIED_CODE_VECTOR_SOURCE_UNAVAILABLE",
            {"path": relative, "required_action": display.render(display.text('runtime.manage.vector_runtime.embedding.source', audit=command('verify', 'audit', 'lint')))},
            exit_code=2,
        ) from error
    return path
