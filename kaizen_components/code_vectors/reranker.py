"""Exact local Qwen3 reranker runtime and separately governed Q12 profile activation."""

from __future__ import annotations

import gc
import hashlib
import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .model_runtime import (
    ATTENTION_IMPLEMENTATION,
    DEFAULT_RERANKER_BATCH_SIZE,
    MODEL_CONTEXT_LIMIT,
    RERANKER_BATCH_TOKEN_BUDGET,
    checkpoint_native_config,
    register_q12_attention_backend,
    reranker_batches,
    validate_native_cuda_model,
)
from .profiles import DEFAULT_RERANKER_MODEL, validate_model_revision
from .reranker_benchmark import BENCHMARK_ID, run_reranker_hardware_benchmark
from ..db import write_tx
from ..denials import KaizenDenied


RERANK_INSTRUCTION = (
    "Given a natural-language or source-code query, determine whether the source candidate "
    "has equivalent behavior or intent."
)


class QwenRerankerRuntime:
    """Exact local unquantized Qwen reranker producing ephemeral yes-probability scores."""

    def __init__(self, model_path: Path) -> None:
        from ..quiet import quiet_stderr

        try:
            with quiet_stderr("transformers"):
                import torch
                from transformers import AutoConfig, AutoModelForCausalLM, AutoTokenizer
            register_q12_attention_backend(torch)
        except Exception as error:
            raise KaizenDenied(
                "DENIED_Q12_RERANKER_RUNTIME_UNAVAILABLE",
                {"reason": str(error), "required_action": "install the approved PyTorch/Transformers extra"},
                exit_code=2,
            ) from error
        if not torch.cuda.is_available():
            raise KaizenDenied(
                "DENIED_Q12_RERANKER_RESOURCE",
                {"required_action": "run semantic search or use a machine matching the selected reranker installation profile"},
                exit_code=2,
            )
        try:
            with quiet_stderr("transformers"):
                config = AutoConfig.from_pretrained(
                    str(model_path), local_files_only=True, trust_remote_code=False,
                )
                checkpoint_dtype = checkpoint_native_config(
                    config,
                    torch,
                    denial_code="DENIED_Q12_RERANKER_RESOURCE",
                    model=DEFAULT_RERANKER_MODEL,
                )
                self.tokenizer = AutoTokenizer.from_pretrained(
                    str(model_path), local_files_only=True, trust_remote_code=False,
                )
                self.model = AutoModelForCausalLM.from_pretrained(
                    str(model_path),
                    config=config,
                    local_files_only=True,
                    trust_remote_code=False,
                    dtype="auto",
                    device_map="cuda",
                    attn_implementation=ATTENTION_IMPLEMENTATION,
                ).eval()
            validate_native_cuda_model(
                self.model,
                expected_dtype=checkpoint_dtype,
                expected_attention=ATTENTION_IMPLEMENTATION,
                denial_code="DENIED_Q12_RERANKER_RESOURCE",
                model=DEFAULT_RERANKER_MODEL,
            )
            if self.tokenizer.pad_token_id is None:
                self.tokenizer.pad_token_id = self.tokenizer.eos_token_id
            self.tokenizer.padding_side = "left"
            self.false_id = int(self.tokenizer.convert_tokens_to_ids("no"))
            self.true_id = int(self.tokenizer.convert_tokens_to_ids("yes"))
            if self.false_id < 0 or self.true_id < 0 or self.false_id == self.true_id:
                raise ValueError("yes/no score tokens are unavailable")
        except KaizenDenied:
            raise
        except Exception as error:
            raise KaizenDenied(
                "DENIED_Q12_RERANKER_RESOURCE",
                {
                    "model": DEFAULT_RERANKER_MODEL,
                    "reason": str(error),
                    "required_action": "restore the exact unquantized reranker snapshot and installation resources",
                },
                exit_code=2,
            ) from error
        self.torch = torch
        self.checkpoint_dtype = str(checkpoint_dtype).removeprefix("torch.")

    @staticmethod
    def _prompt(query: str, document: str) -> str:
        return (
            "<|im_start|>system\nJudge whether the Document meets the requirements based on the "
            "Query and the Instruct provided. Answer only yes or no.<|im_end|>\n"
            "<|im_start|>user\n"
            f"<Instruct>: {RERANK_INSTRUCTION}\n<Query>: {query}\n<Document>: {document}"
            "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
        )

    def token_count(self, query: str, document: str = "") -> int:
        return len(self.tokenizer(
            self._prompt(query, document),
            add_special_tokens=False,
            return_attention_mask=False,
            truncation=False,
        )["input_ids"])

    def query_token_count(self, query: str) -> int:
        return len(self.tokenizer(
            query,
            add_special_tokens=False,
            return_attention_mask=False,
            truncation=False,
        )["input_ids"])

    def score(
        self,
        query: str,
        documents: list[str],
        *,
        maximum_batch_size: int = DEFAULT_RERANKER_BATCH_SIZE,
        padded_token_budget: int = RERANKER_BATCH_TOKEN_BUDGET,
        context_limit: int = MODEL_CONTEXT_LIMIT,
    ) -> list[float]:
        prompts = [self._prompt(query, document) for document in documents]
        lengths = [
            len(self.tokenizer(
                prompt,
                add_special_tokens=False,
                return_attention_mask=False,
                truncation=False,
            )["input_ids"])
            for prompt in prompts
        ]
        batches = reranker_batches(
            lengths,
            maximum_batch_size=maximum_batch_size,
            padded_token_budget=padded_token_budget,
            context_limit=context_limit,
        )
        scores = [0.0] * len(documents)
        try:
            for indexes in batches:
                encoded = self.tokenizer(
                    [prompts[index] for index in indexes],
                    add_special_tokens=False,
                    padding=True,
                    truncation=False,
                    return_tensors="pt",
                )
                encoded = {key: value.to(self.model.device) for key, value in encoded.items()}
                with self.torch.no_grad():
                    logits = self.model(
                        **encoded,
                        logits_to_keep=1,
                        use_cache=False,
                    ).logits[:, -1, [self.false_id, self.true_id]].float()
                    batch_scores = self.torch.softmax(logits, dim=-1)[:, 1].cpu().tolist()
                for index, value in zip(indexes, batch_scores):
                    scores[index] = float(value)
        except Exception as error:
            raise KaizenDenied(
                "DENIED_Q12_RERANKER_RESOURCE",
                {"reason": str(error), "required_action": "reduce the candidate count or repair reranker resources"},
                exit_code=2,
            ) from error
        if any(not math.isfinite(score) for score in scores):
            raise KaizenDenied(
                "DENIED_Q12_RERANKER_SHAPE",
                {"required_action": "restore the exact approved reranker profile"},
                exit_code=2,
            )
        return scores

    def close(self) -> None:
        model, self.model = self.model, None
        del model
        gc.collect()
        try:
            self.torch.cuda.empty_cache()
            self.torch.cuda.synchronize()
        except Exception:
            pass


def resolve_reranker_model_path(devroot: Path, revision: str, explicit: str | None) -> Path:
    default = devroot / "models" / "hub" / "models--Qwen--Qwen3-Reranker-8B" / "snapshots" / revision
    candidate = Path(explicit).expanduser() if explicit else default
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to((devroot / "models").resolve(strict=True))
    except (OSError, ValueError) as error:
        raise KaizenDenied(
            "DENIED_Q12_MODEL_LOCATION",
            {
                "model": DEFAULT_RERANKER_MODEL,
                "revision": revision,
                "required_action": "restore the exact reranker snapshot beneath DEVROOT/models",
            },
            exit_code=2,
        ) from error
    if not resolved.is_dir():
        raise KaizenDenied(
            "DENIED_Q12_MODEL_LOCATION",
            {"required_action": "pass a local reranker snapshot directory"},
            exit_code=2,
        )
    if resolved.name != revision:
        raise KaizenDenied(
            "DENIED_Q12_MODEL_LOCATION",
            {"required_action": "select the reranker snapshot directory named by the exact revision"},
            exit_code=2,
        )
    return resolved


def _profile_identity(revision: str) -> tuple[str, str, str]:
    config = {
        "attention_implementation": ATTENTION_IMPLEMENTATION,
        "activation_benchmark": BENCHMARK_ID,
        "batch_policy": "length-descending-padded-token-budget-v1",
        "batch_token_budget": RERANKER_BATCH_TOKEN_BUDGET,
        "candidate_count": 128,
        "checkpoint_precision": "native-model-config",
        "context_mode": "full-selected-profile",
        "logits_to_keep": 1,
        "maximum_candidate_count": 256,
        "maximum_batch_size": DEFAULT_RERANKER_BATCH_SIZE,
        "offload": "none",
        "pair_token_limit": MODEL_CONTEXT_LIMIT,
        "quantization": "none",
        "query_token_limit": MODEL_CONTEXT_LIMIT,
        "result_count": 20,
        "score_precision": "float32",
        "trust_remote_code": False,
        "use_cache": False,
    }
    identity = {
        "generator_id": DEFAULT_RERANKER_MODEL,
        "generator_revision": revision,
        "context_policy": "line-neighbors-8-v1",
        "generator_config": config,
    }
    canonical = json.dumps(identity, sort_keys=True, separators=(",", ":"))
    profile_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return f"qwen3-reranker-8b-cudnn-native-f32-32k-{revision}-v1", profile_hash, json.dumps(
        config, sort_keys=True, separators=(",", ":"),
    )


def activate_reranker(
    *,
    devroot: Path,
    revision: str,
    model_path: str | None = None,
) -> dict[str, object]:
    """Probe and activate one exact Qwen reranker profile without persisting result scores."""

    revision = validate_model_revision(revision)
    profile_id, profile_hash, config_json = _profile_identity(revision)
    checked_at = datetime.now(timezone.utc).isoformat()

    def stage(conn: Any, _attempt: int) -> int:
        existing = conn.execute(
            "SELECT reranker_profile_key,profile_sha256,state FROM code_vector_reranker_profiles "
            "WHERE profile_id=?",
            (profile_id,),
        ).fetchone()
        if existing and existing[1] != profile_hash:
            raise KaizenDenied(
                "DENIED_Q12_PROFILE_IDENTITY_DRIFT",
                {"profile_id": profile_id, "required_action": "use a new profile id for changed configuration"},
                exit_code=2,
            )
        key = int(existing[0]) if existing else int(conn.execute(
            "SELECT COALESCE(MAX(reranker_profile_key),0)+1 FROM code_vector_reranker_profiles"
        ).fetchone()[0])
        if not existing:
            conn.execute(
                "INSERT INTO code_vector_reranker_profiles "
                "(reranker_profile_key,profile_id,generator_id,generator_revision,context_policy,"
                "generator_config_json,profile_sha256,default_candidate_count,maximum_candidate_count,"
                "default_result_count,preceding_line_count,following_line_count,query_token_limit,"
                "pair_token_limit,state,created_at,updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,'building',?,?)",
                (
                    key, profile_id, DEFAULT_RERANKER_MODEL, revision, "line-neighbors-8-v1",
                    config_json, profile_hash, 128, 256, 20, 8, 8,
                    MODEL_CONTEXT_LIMIT, MODEL_CONTEXT_LIMIT, checked_at, checked_at,
                ),
            )
        elif existing[2] != "active":
            conn.execute(
                "UPDATE code_vector_reranker_profiles SET state='building',failure_code=NULL,"
                "updated_at=? WHERE reranker_profile_key=?",
                (checked_at, key),
            )
        return key

    key = int(write_tx(stage))
    runtime: QwenRerankerRuntime | None = None
    benchmark: dict[str, object] | None = None
    try:
        load_started = time.perf_counter()
        runtime = QwenRerankerRuntime(resolve_reranker_model_path(devroot, revision, model_path))
        load_seconds = time.perf_counter() - load_started
        benchmark = run_reranker_hardware_benchmark(runtime)
        benchmark["model_load_seconds"] = round(load_seconds, 6)
    except Exception as error:
        failure = error.code if isinstance(error, KaizenDenied) else "RERANKER_ACTIVATION_FAILED"
        write_tx(lambda conn, _attempt: conn.execute(
            "UPDATE code_vector_reranker_profiles SET state='failed',failure_code=?,updated_at=? "
            "WHERE reranker_profile_key=?",
            (str(failure)[:128], datetime.now(timezone.utc).isoformat(), key),
        ))
        if isinstance(error, KaizenDenied):
            raise
        raise KaizenDenied(
            "DENIED_Q12_RERANKER_ACTIVATION_FAILED",
            {"reason": str(error), "required_action": "inspect the exact local reranker snapshot and runtime"},
            exit_code=2,
        ) from error
    finally:
        if runtime is not None:
            runtime.close()

    activated_at = datetime.now(timezone.utc).isoformat()

    def activate(conn: Any, _attempt: int) -> dict[str, object]:
        conn.execute(
            "UPDATE code_vector_reranker_profiles SET state='retired',retired_at=?,updated_at=? "
            "WHERE state='active' AND reranker_profile_key<>?",
            (activated_at, activated_at, key),
        )
        conn.execute(
            "UPDATE code_vector_reranker_profiles SET state='active',failure_code=NULL,"
            "validated_at=?,activated_at=?,retired_at=NULL,updated_at=? WHERE reranker_profile_key=?",
            (activated_at, activated_at, activated_at, key),
        )
        return {
            "status": "OK",
            "profile_key": key,
            "profile_id": profile_id,
            "profile_sha256": profile_hash,
            "hardware_benchmark": benchmark,
        }

    return write_tx(activate)
