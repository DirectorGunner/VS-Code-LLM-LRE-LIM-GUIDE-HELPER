"""ComfyUI workflow backend (generative runs, Layer: assets/proof).

Drives a local ComfyUI server over its stdlib-HTTP API to produce reproducible,
recorded assets. The agent authors the workflow JSON; durable runs go through
``run_workflow`` (Y1), which captures a replayable record (graph hash + stored
workflow artifact + seed + checkpoints + output hashes) in ``generative_runs``,
registers each output in ``artifacts``, and writes a gateway + trace event.

ComfyUI is an OPTIONAL, capability-activated backend: the external server is the
dependency (this client is stdlib ``urllib`` only), so an unreachable server fails
gracefully with ``DENIED_BACKEND_UNAVAILABLE``. ``--dry-run`` records a ``queued``
run from the workflow alone, with no network call (testing without a GPU/server).
"""

from __future__ import annotations

import json
import ipaddress
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from .backends.http_retry import http_request
from .db import fetch_all, fetch_one, get_setting, new_id, now, write_tx
from .denials import KaizenDenied
from .hashing import file_sha256, utc_text_hash, validate_text_fields
from .paths import GENERATED_ROOT, REPO_ROOT, repo_relative, resolve_user_path
from .redaction import assert_redacted
from .schemas import validate_record
from .task_records import _text_arg

_DEFAULT_URL = "http://127.0.0.1:8188"
_PROBE_TIMEOUT = 5.0
_POLL_TIMEOUT = 15.0
_SUBMIT_TIMEOUT = 30.0
_FETCH_TIMEOUT = 120.0

_ASSET_INPUT_KEYS = ("ckpt_name", "unet_name", "vae_name", "lora_name", "model_name")

_PROMPT_TOKEN = "{{PROMPT}}"
