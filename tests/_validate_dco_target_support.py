"""Deterministic offline tests for the repository-bound DCO validator."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests._fixture_isolation import inherited_test_root

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "security" / "validate_dco.py"
WORK_DIR = inherited_test_root()

SPEC = importlib.util.spec_from_file_location("validate_dco_under_test", SCRIPT)
assert SPEC and SPEC.loader
DCO = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = DCO
SPEC.loader.exec_module(DCO)

REPOSITORY = "LevyBytes/agent-kaizen"
REPOSITORY_ID = 987654
BASE_SHA = "a" * 40
SIGNED = "Fix a bug\n\nSigned-off-by: Ada Lovelace <ada@example.com>"

def json_bytes_at_size(size: int) -> bytes:
    prefix = b'{"padding":"'
    suffix = b'"}'
    if size < len(prefix) + len(suffix):
        raise ValueError("size is too small for the JSON envelope")
    return prefix + (b"x" * (size - len(prefix) - len(suffix))) + suffix

def sha(index: int) -> str:
    return f"{index:040x}"

def commit(
    index: int,
    message: str = SIGNED,
    *,
    login: str | None = None,
    author_type: str = "User",
    parents: list[str] | None = None,
) -> dict:
    """Builds a GitHub compare commit; default parents form a linear chain from BASE_SHA, while explicit parents model merges."""
    commit_sha = sha(index)
    if parents is None:
        parents = [BASE_SHA if index == 1 else sha(index - 1)]
    author = None if login is None else {"login": login, "type": author_type}
    return {
        "sha": commit_sha,
        "commit": {"message": message},
        "author": author,
        "parents": [{"sha": parent} for parent in parents],
    }

def pull_payload(
    commits: int,
    head_sha: str,
    *,
    base_sha: str = BASE_SHA,
    login: str = "octocat",
    user_type: str = "User",
    head_repository: str = REPOSITORY,
) -> dict:
    return {
        "number": 17,
        "commits": commits,
        "base": {
            "sha": base_sha,
            "repo": {"id": REPOSITORY_ID, "full_name": REPOSITORY},
        },
        "head": {
            "sha": head_sha,
            "repo": {"id": REPOSITORY_ID, "full_name": head_repository},
        },
        "user": {"login": login, "type": user_type},
    }

def event_payload(pull: dict) -> dict:
    """Deep-copies API pull metadata and removes the API-only commit count to model the workflow event shape."""
    event_pull = json.loads(json.dumps(pull))
    event_pull.pop("commits", None)
    return {
        "number": 17,
        "repository": {"id": REPOSITORY_ID, "full_name": REPOSITORY},
        "pull_request": event_pull,
    }

class FakeResponse:
    def __init__(
        self,
        value=None,
        *,
        url: str,
        link: str | None = None,
        raw: bytes | None = None,
        status: int = 200,
    ) -> None:
        self.status = status
        self.url = url
        self.headers = {} if link is None else {"Link": link}
        self.raw = json.dumps(value).encode("utf-8") if raw is None else raw

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def getcode(self) -> int:
        return self.status

    def geturl(self) -> str:
        return self.url

    def read(self, limit: int) -> bytes:
        return self.raw[:limit]

class FakeOpener:
    def __init__(self, routes: dict[str, list[FakeResponse]]) -> None:
        self.routes = routes
        self.calls: list[tuple[object, float]] = []

    def __call__(self, request, timeout: float):
        self.calls.append((request, timeout))
        queue = self.routes.get(request.full_url)
        if not queue:
            raise AssertionError(f"unexpected API request: {request.full_url}")
        return queue.pop(0)

def pull_url() -> str:
    return f"{DCO.API_ROOT}/repos/{REPOSITORY}/pulls/17"

def compare_url(head_sha: str, page: int = 1, base_sha: str = BASE_SHA) -> str:
    base = f"{DCO.API_ROOT}/repos/{REPOSITORY}/compare/{base_sha}...{head_sha}?per_page=100"
    return base if page == 1 else f"{base}&page={page}"

def add_compare_pages(
    routes: dict[str, list[FakeResponse]],
    entries: list[dict],
    url_factory,
    *,
    total: int,
    base_sha: str,
) -> None:
    chunks = [entries[index:index + 100] for index in range(0, len(entries), 100)]
    for index, chunk in enumerate(chunks, start=1):
        url = url_factory(index)
        next_url = url_factory(index + 1) if index < len(chunks) else None
        link = None if next_url is None else f'<{next_url}>; rel="next"'
        value = {
            "total_commits": total,
            "ahead_by": total,
            "base_commit": {"sha": base_sha},
            "merge_base_commit": {"sha": base_sha},
            "commits": chunk,
        }
        routes[url] = [FakeResponse(value, url=url, link=link)]

def api_fixture(
    entries: list[dict],
    *,
    compared: list[dict] | None = None,
    compare_total: int | None = None,
    payload: dict | None = None,
    final_payload: dict | None = None,
) -> tuple[dict, FakeOpener]:
    """Queues initial/final pull metadata plus repository-bound paginated compare responses for one validation run."""
    payload = payload or pull_payload(len(entries), entries[-1]["sha"])
    final_payload = final_payload or payload
    routes: dict[str, list[FakeResponse]] = {
        pull_url(): [
            FakeResponse(payload, url=pull_url()),
            FakeResponse(final_payload, url=pull_url()),
        ]
    }
    compared = entries if compared is None else compared
    total = len(entries) if compare_total is None else compare_total
    add_compare_pages(
        routes,
        compared,
        lambda page: compare_url(payload["head"]["sha"], page, payload["base"]["sha"]),
        total=total,
        base_sha=payload["base"]["sha"],
    )
    return event_payload(payload), FakeOpener(routes)

def parsed_commit(raw: dict):
    return DCO._parse_commit(raw)

__all__ = tuple(name for name in globals() if not name.startswith('__'))
