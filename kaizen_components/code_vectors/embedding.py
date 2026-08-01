"""Exact local Qwen3 embedding runtime and DEVROOT-confined source/model resolution."""

from __future__ import annotations

import gc
from pathlib import Path

from .model_runtime import (
    ATTENTION_IMPLEMENTATION,
    EMBEDDING_DIMENSIONS,
    MODEL_CONTEXT_LIMIT,
    checkpoint_native_config,
    register_q12_attention_backend,
    validate_native_cuda_model,
)
from .profiles import DEFAULT_EMBEDDING_MODEL
from ..denials import KaizenDenied


QUERY_PROMPT = (
    "Instruct: Given a natural-language or source-code query, retrieve source lines "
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
            raise KaizenDenied(
                "DENIED_Q12_EMBEDDING_RUNTIME_UNAVAILABLE",
                {
                    "reason": str(error),
                    "required_action": "install the approved PyTorch/Transformers extra in the DEVROOT Kaizen venv",
                },
                exit_code=2,
            ) from error
        if not torch.cuda.is_available():
            raise KaizenDenied(
                "DENIED_Q12_EMBEDDING_RESOURCE",
                {
                    "required_action": "select a configured local embedding profile supported by this "
                    "installation; Qwen3-Embedding-8B requires the approved CUDA baseline"
                },
                exit_code=2,
            )
        try:
            register_q12_attention_backend(torch)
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
                raise ValueError("sentence-transformer did not expose its native model")
            checkpoint_dtype = checkpoint_native_config(
                native_model.config,
                torch,
                denial_code="DENIED_Q12_EMBEDDING_RESOURCE",
                model=DEFAULT_EMBEDDING_MODEL,
            )
            validate_native_cuda_model(
                native_model,
                expected_dtype=checkpoint_dtype,
                expected_attention=ATTENTION_IMPLEMENTATION,
                denial_code="DENIED_Q12_EMBEDDING_RESOURCE",
                model=DEFAULT_EMBEDDING_MODEL,
            )
        except KaizenDenied:
            raise
        except Exception as error:
            raise KaizenDenied(
                "DENIED_Q12_EMBEDDING_RESOURCE",
                {
                    "model": DEFAULT_EMBEDDING_MODEL,
                    "reason": str(error),
                    "required_action": "restore the exact unquantized snapshot and verify the selected installation VRAM profile",
                },
                exit_code=2,
            ) from error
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
        options: dict[str, object] = {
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
            values = self.model.encode(texts, **options).float()
            values = self.torch.nn.functional.normalize(values, p=2, dim=-1)
        except Exception as error:
            raise KaizenDenied(
                "DENIED_Q12_EMBEDDING_RESOURCE",
                {
                    "model": DEFAULT_EMBEDDING_MODEL,
                    "reason": str(error),
                    "required_action": "reduce the explicit batch size or repair the selected model/runtime resources",
                },
                exit_code=2,
            ) from error
        valid_shape = values.ndim == 2 and values.shape == (len(texts), EMBEDDING_DIMENSIONS)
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
                "DENIED_Q12_VECTOR_SHAPE",
                {
                    "expected_dimensions": EMBEDDING_DIMENSIONS,
                    "expected_precision": "float32",
                    "required_action": "restore the exact approved embedding profile",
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


def resolve_embedding_model_path(devroot: Path, revision: str, explicit: str | None) -> Path:
    default = (
        devroot / "models" / "hub" / "models--Qwen--Qwen3-Embedding-8B" / "snapshots" / revision
    )
    candidate = Path(explicit).expanduser() if explicit else default
    try:
        resolved = candidate.resolve(strict=True)
        managed = (devroot / "models").resolve(strict=True)
        resolved.relative_to(managed)
    except (OSError, ValueError) as error:
        raise KaizenDenied(
            "DENIED_Q12_MODEL_LOCATION",
            {
                "model": DEFAULT_EMBEDDING_MODEL,
                "revision": revision,
                "required_action": "restore the exact snapshot beneath DEVROOT/models or pass its managed path",
            },
            exit_code=2,
        ) from error
    if not resolved.is_dir():
        raise KaizenDenied(
            "DENIED_Q12_MODEL_LOCATION",
            {"required_action": "pass the exact local model snapshot directory"},
            exit_code=2,
        )
    if resolved.name != revision:
        raise KaizenDenied(
            "DENIED_Q12_MODEL_LOCATION",
            {"required_action": "select the snapshot directory named by the exact approved revision"},
            exit_code=2,
        )
    return resolved


def source_path(devroot: Path, relative: str) -> Path:
    try:
        path = (devroot / Path(*relative.split("/"))).resolve(strict=True)
        path.relative_to(devroot.resolve(strict=True))
    except (OSError, ValueError) as error:
        raise KaizenDenied(
            "DENIED_Q12_SOURCE_UNAVAILABLE",
            {"path": relative, "required_action": "rerun Q11 audit before vector generation"},
            exit_code=2,
        ) from error
    return path
